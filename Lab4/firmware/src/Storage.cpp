#include "Storage.h"

#include <Arduino.h>
#include <LittleFS.h>
#include <Preferences.h>
#include <esp_log.h>

#include <type_traits>

using fridge::Record;

namespace storage {

namespace {

constexpr char kNamespace[] = "fridge";
constexpr char kJournal[] = "/records.bin";
constexpr char kNewJournal[] = "/records.new";
// Змінюється разом зі структурою Record: старий файл стає непридатним.
constexpr uint32_t kFormat = 0x46520000 + sizeof(Record);

static_assert(std::is_trivially_copyable_v<Record>);

bool writeRecord(File& file, const Record& record) {
    return file.write(reinterpret_cast<const uint8_t*>(&record), sizeof record) ==
           sizeof record;
}

bool writeFormat(File& file) {
    return file.write(reinterpret_cast<const uint8_t*>(&kFormat), sizeof kFormat) ==
           sizeof kFormat;
}

}  // namespace

bool begin() {
    // Під час першого запуску пам'ять ще не розмічено, це не помилка.
    esp_log_level_set("esp_littlefs", ESP_LOG_NONE);
    return LittleFS.begin(true);
}

fridge::Settings loadSettings() {
    fridge::Settings settings;
    Preferences memory;
    if (!memory.begin(kNamespace, true)) return settings;
    for (const auto& item : fridge::kSettings) {
        if (!memory.isKey(item.key)) continue;
        // Значення перевіряється знову, тому пошкоджене не зіпсує роботу.
        fridge::applySetting(settings, item.key, memory.getString(item.key).c_str());
    }
    memory.end();
    return settings;
}

bool saveSettings(const fridge::Settings& settings) {
    Preferences memory;
    if (!memory.begin(kNamespace, false)) return false;
    bool saved = true;
    for (const auto& item : fridge::kSettings) {
        const std::string value = fridge::readSetting(settings, item.key);
        if (memory.isKey(item.key) && memory.getString(item.key) == value.c_str()) {
            continue;
        }
        saved &= memory.putString(item.key, value.c_str()) == value.size();
    }
    memory.end();
    return saved;
}

void eraseSettings() {
    Preferences memory;
    if (memory.begin(kNamespace, false)) memory.clear();
    memory.end();
}

bool appendRecord(const Record& record) {
    File file = LittleFS.open(kJournal, FILE_APPEND, true);
    if (!file) return false;
    if (file.size() == 0 && !writeFormat(file)) return false;
    return writeRecord(file, record);
}

// Спочатку повністю пишеться новий файл: вимкнення живлення не знищить старий.
bool saveRecords(const fridge::RecordQueue& queue) {
    File file = LittleFS.open(kNewJournal, FILE_WRITE, true);
    if (!file || !writeFormat(file)) return false;
    for (const auto& record : queue.all()) {
        if (!writeRecord(file, record)) return false;
    }
    file.close();
    return LittleFS.rename(kNewJournal, kJournal);
}

std::vector<Record> loadRecords() {
    std::vector<Record> records;
    File file = LittleFS.open(kJournal, FILE_READ);
    uint32_t format = 0;
    if (!file || file.read(reinterpret_cast<uint8_t*>(&format), sizeof format) !=
                     sizeof format || format != kFormat) {
        return records;
    }
    Record record;
    while (file.read(reinterpret_cast<uint8_t*>(&record), sizeof record) ==
           sizeof record) {
        records.push_back(record);
    }
    return records;
}

void clearRecords() {
    if (LittleFS.exists(kJournal)) LittleFS.remove(kJournal);
}

}  // namespace storage
