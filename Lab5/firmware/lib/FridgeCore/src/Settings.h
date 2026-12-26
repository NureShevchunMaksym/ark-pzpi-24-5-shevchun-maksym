#pragma once
// Налаштування пристрою. Усі зміни проходять через applySetting().

#include <array>
#include <cstdint>
#include <string>

#include "Analysis.h"

namespace fridge {

struct Thresholds {
    float temperatureLimit = 5;     // R-01, °C
    float temperatureMinutes = 30;  // R-01
    float doorMinutes = 2;          // R-02
    float weightChangeG = 50;       // R-03
};

struct Network {
    std::string ssid = "Wokwi-GUEST";
    std::string password;
    std::string serverUrl = "https://host.wokwi.internal:8443";
    std::string deviceKey;
    uint32_t shelfId = 0;  // 0 - вага не передається
};

struct Settings {
    Thresholds thresholds;
    Network network;
    WeightCalibration weight;
    float temperatureOffset = 0;  // поправка датчика, °C
    uint32_t reportSeconds = 60;
};

struct SettingInfo {
    const char* key;
    const char* description;
    bool secret;
};

extern const std::array<SettingInfo, 13> kSettings;

// Змінює один параметр. Повертає порожній рядок або пояснення помилки;
// у разі помилки налаштування не змінюються.
std::string applySetting(Settings& settings, const std::string& key,
                         const std::string& value);

std::string readSetting(const Settings& settings, const std::string& key);

}  // namespace fridge
