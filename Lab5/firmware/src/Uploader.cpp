#include "Uploader.h"

#include "Log.h"

#include <ArduinoJson.h>
#include <WiFi.h>
#include <esp_random.h>
#include <esp_timer.h>

#include "Storage.h"

using fridge::Outcome;
using fridge::Record;

namespace {

constexpr size_t kBatchSize = 20;
constexpr uint32_t kTimeoutMs = 5000;
constexpr uint32_t kHandshakeTimeoutS = 60;
constexpr uint32_t kTaskStack = 16384;  // шифрування потребує великого стека
constexpr uint32_t kWifiTimeoutMs = 15000;
constexpr time_t kValidTime = 1700000000;  // раніше годинник ще не синхронізовано

// Сертифікат центру сертифікації, вбудований із certs/ca.pem.
extern const char kCaCertificate[] asm("_binary_certs_ca_pem_start");

uint32_t uptimeSeconds() { return esp_timer_get_time() / 1000000; }

}  // namespace

void Uploader::begin(const fridge::Network& network) {
    network_ = network;
    // Випадковий номер запуску не повторюється навіть після очищення пам'яті.
    bootId_ = esp_random();
    restoreQueue();
    // З'єднання можливе лише із сервером, сертифікат якого видав цей центр.
    client_.setCACert(kCaCertificate);
    client_.setHandshakeTimeout(kHandshakeTimeoutS);
    http_.setReuse(true);
    http_.setConnectTimeout(kTimeoutMs);
    http_.setTimeout(kTimeoutMs);
    WiFi.persistent(false);
    WiFi.mode(WIFI_STA);
    configTime(0, 0, "pool.ntp.org", "time.google.com");
    // Обчислення ключів займає ядро 0 довше, ніж дозволяє сторожовий таймер.
    // Вимірювання працюють на ядрі 1, тому затримка їм не заважає.
    disableCore0WDT();
    xTaskCreatePinnedToCore(run, "uploader", kTaskStack, this, 1, nullptr, 0);
}

void Uploader::restoreQueue() {
    for (const auto& record : storage::loadRecords()) queue_.push(record);
    const size_t untimed = queue_.dropUntimed();
    journaled_ = !queue_.empty();
    if (journaled_) logLine("Відновлено з пам'яті записів: %u", queue_.size());
    if (untimed) logLine("Втрачено записів без часу: %u", untimed);
}

void Uploader::configure(const fridge::Network& network) {
    std::lock_guard<std::mutex> lock(mutex_);
    if (network.ssid != network_.ssid || network.password != network_.password) {
        reconnect_ = true;
    }
    network_ = network;
    nextTryMs_ = millis();
    backoff_.reset();
}

void Uploader::enqueue(Record record) {
    std::lock_guard<std::mutex> lock(mutex_);
    record.bootId = bootId_;
    record.number = nextNumber_++;
    record.clockOffset = clockOffset_;
    record.shelfId = network_.shelfId;
    if (!queue_.push(record)) logLine("Черга заповнена, старий запис втрачено");
    if (online_) return;
    const bool saved = journaled_ && queue_.removed() == 0
                           ? storage::appendRecord(record)
                           : storage::saveRecords(queue_);
    journaled_ = saved;
    if (!saved) logLine("Не вдалося зберегти запис у пам'яті");
}

size_t Uploader::queued() {
    std::lock_guard<std::mutex> lock(mutex_);
    return queue_.size();
}

size_t Uploader::lost() {
    std::lock_guard<std::mutex> lock(mutex_);
    return queue_.removed();
}

void Uploader::run(void* self) {
    while (true) {
        static_cast<Uploader*>(self)->step();
        delay(200);
    }
}

void Uploader::step() {
    fridge::Network network;
    {
        std::lock_guard<std::mutex> lock(mutex_);
        network = network_;
    }
    if (!enabled_) {
        if (WiFi.status() == WL_CONNECTED) WiFi.disconnect();
        setOnline(false);
        return;
    }
    if (!ensureWifi(network)) {
        setOnline(false);
        return;
    }
    updateClock();
    if (clockOffset_ != 0 && int32_t(millis() - nextTryMs_) >= 0) sendNext(network);
}

bool Uploader::ensureWifi(const fridge::Network& network) {
    if (reconnect_.exchange(false)) WiFi.disconnect();
    if (WiFi.status() == WL_CONNECTED) return true;
    logLine("Wi-Fi: підключення до %s", network.ssid.c_str());
    WiFi.begin(network.ssid.c_str(), network.password.c_str());
    const uint32_t started = millis();
    while (WiFi.status() != WL_CONNECTED) {
        if (millis() - started > kWifiTimeoutMs || reconnect_ || !enabled_) return false;
        delay(100);
    }
    logLine("Wi-Fi: підключено, адреса %s", WiFi.localIP().toString().c_str());
    nextTryMs_ = millis();
    backoff_.reset();
    return true;
}

void Uploader::updateClock() {
    const time_t now = time(nullptr);
    if (now < kValidTime) return;
    std::lock_guard<std::mutex> lock(mutex_);
    if (clockOffset_ == 0) {
        logLine("Час синхронізовано: %s", fridge::isoTime(now).c_str());
    }
    clockOffset_ = now - uptimeSeconds();
    queue_.setClock(bootId_, clockOffset_);
}

void Uploader::sendNext(const fridge::Network& network) {
    std::vector<Record> batch;
    {
        std::lock_guard<std::mutex> lock(mutex_);
        batch = queue_.nextBatch(kBatchSize);
    }
    if (batch.empty() || network.deviceKey.empty()) return;
    String answer;
    const bool isEvent = batch[0].kind == Record::Kind::Event;
    const int status =
        isEvent ? post(network, "/device/events", fridge::eventJson(batch[0]), answer)
                : post(network, "/device/readings", fridge::readingsJson(batch), answer);
    handle(status, batch, answer);
}

int Uploader::post(const fridge::Network& network, const char* path,
                   const std::string& body, String& answer) {
    if (network.serverUrl != connectedUrl_) client_.stop();
    connectedUrl_ = network.serverUrl;
    const bool isNew = !client_.connected();
    const uint32_t started = millis();
    if (!http_.begin(client_, String(network.serverUrl.c_str()) + "/api/v1" + path)) {
        return 0;
    }
    http_.addHeader("Content-Type", "application/json");
    http_.addHeader("X-Device-Key", network.deviceKey.c_str());
    const int status = http_.POST(String(body.c_str()));
    if (status <= 0) {
        char problem[80];
        if (client_.lastError(problem, sizeof problem) != 0) {
            logLine("Захищене з'єднання: %s", problem);
        }
        http_.end();
        client_.stop();
        return status;
    }
    if (isNew) logLine("Захищене з'єднання: %.1f с", (millis() - started) / 1000.0f);
    // Відповідь 204 не має тіла, і getString() чекала б його до кінця тайм-ауту.
    if (status != HTTP_CODE_NO_CONTENT) answer = http_.getString();
    http_.end();
    return status;
}

void Uploader::handle(int status, const std::vector<Record>& batch,
                      const String& answer) {
    const Outcome outcome = fridge::classify(status);
    if (outcome == Outcome::Retry || outcome == Outcome::BadKey) {
        const uint32_t pause = backoff_.next();
        nextTryMs_ = millis() + pause * 1000;
        logLine(outcome == Outcome::BadKey
                          ? "Сервер відхилив ключ пристрою (код %d), повтор через %u с"
                          : "Немає відповіді сервера (код %d), повтор через %u с",
                      status, pause);
        setOnline(false);
        return;
    }
    if (outcome == Outcome::Refused) {
        logLine("Сервер відхилив записи (код %d): %s", status, answer.c_str());
    } else if (batch[0].kind == Record::Kind::Event) {
        logLine("Подію передано на сервер");
    } else {
        JsonDocument document;
        deserializeJson(document, answer);
        logLine("Передано: прийнято %d, повторних %d",
                      document["accepted"].as<int>(), document["duplicates"].as<int>());
        for (JsonObject item : document["rejected"].as<JsonArray>()) {
            logLine("  відхилено: %s", item["reason"].as<const char*>());
        }
    }
    backoff_.reset();
    std::lock_guard<std::mutex> lock(mutex_);
    queue_.confirm(batch);
    online_ = true;
    if (journaled_ && queue_.empty()) {
        storage::clearRecords();
        journaled_ = false;
    }
}

void Uploader::setOnline(bool online) {
    std::lock_guard<std::mutex> lock(mutex_);
    if (online_ && !online && !queue_.empty()) {
        journaled_ = storage::saveRecords(queue_);
    }
    online_ = online;
}
