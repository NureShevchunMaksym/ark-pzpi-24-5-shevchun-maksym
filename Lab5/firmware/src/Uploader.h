#pragma once
// Передавання даних на сервер в окремій задачі: повільна мережа не затримує
// вимірювання. Дані лишаються в черзі, доки сервер не підтвердить їх.

#include <Arduino.h>
#include <HTTPClient.h>
#include <WiFiClientSecure.h>

#include <atomic>
#include <mutex>
#include <string>

#include "Protocol.h"
#include "Settings.h"

class Uploader {
public:
    void begin(const fridge::Network& network);
    void configure(const fridge::Network& network);
    void enqueue(fridge::Record record);

    // Вимкнення мережі для перевірки роботи без зв'язку.
    void setEnabled(bool enabled) { enabled_ = enabled; }
    bool enabled() const { return enabled_; }
    bool online() const { return online_; }
    size_t queued();
    size_t lost();

private:
    static void run(void* self);
    void restoreQueue();
    void step();
    bool ensureWifi(const fridge::Network& network);
    void updateClock();
    void sendNext(const fridge::Network& network);
    void handle(int status, const std::vector<fridge::Record>& batch,
                const String& answer);
    void setOnline(bool online);
    int post(const fridge::Network& network, const char* path, const std::string& body,
             String& answer);

    std::mutex mutex_;  // захищає network_, queue_ і файл журналу
    fridge::Network network_;
    fridge::RecordQueue queue_{1000};  // понад 16 годин щохвилинних вимірювань
    std::atomic<bool> enabled_{true};
    std::atomic<bool> online_{false};
    std::atomic<bool> reconnect_{false};
    bool journaled_ = false;
    int64_t clockOffset_ = 0;
    uint32_t bootId_ = 0;
    uint32_t nextNumber_ = 1;
    uint32_t nextTryMs_ = 0;
    fridge::Backoff backoff_;
    // Встановлення захищеного з'єднання триває секунди, тому воно зберігається
    // між запитами. client_ оголошено першим: http_ звертається до нього під час
    // знищення.
    WiFiClientSecure client_;
    HTTPClient http_;
    std::string connectedUrl_;
};
