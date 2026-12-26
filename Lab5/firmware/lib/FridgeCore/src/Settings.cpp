#include "Settings.h"

#include <cmath>
#include <cstdio>
#include <cstdlib>

namespace fridge {

const std::array<SettingInfo, 13> kSettings = {{
    {"wifi_ssid", "назва мережі Wi-Fi", false},
    {"wifi_password", "пароль Wi-Fi", true},
    {"server_url", "адреса сервера", false},
    {"device_key", "ключ пристрою", true},
    {"shelf_id", "номер полиці на сервері", false},
    {"report_seconds", "період передавання, с", false},
    {"temp_limit", "R-01: межа температури, °C", false},
    {"temp_minutes", "R-01: тривалість, хв", false},
    {"door_minutes", "R-02: тривалість, хв", false},
    {"weight_change", "R-03: зміна ваги, г", false},
    {"temp_offset", "поправка температури, °C", false},
    {"weight_zero", "код АЦП порожньої полиці", false},
    {"weight_scale", "кодів АЦП на грам", false},
}};

namespace {

std::string format(float value) {
    char text[32];
    std::snprintf(text, sizeof text, "%g", value);
    return text;
}

std::string setNumber(float& target, const std::string& value, float low, float high) {
    char* end = nullptr;
    const float number = std::strtof(value.c_str(), &end);
    if (value.empty() || *end != '\0' || !std::isfinite(number)) {
        return "потрібне число";
    }
    if (number < low || number > high) {
        return "допустимо від " + format(low) + " до " + format(high);
    }
    target = number;
    return "";
}

std::string setInteger(uint32_t& target, const std::string& value, float low,
                       float high) {
    float number = 0;
    const std::string error = setNumber(number, value, low, high);
    if (!error.empty()) return error;
    if (number != std::floor(number)) return "потрібне ціле число";
    target = uint32_t(number);
    return "";
}

std::string setText(std::string& target, const std::string& value, size_t limit) {
    if (value.size() > limit) {
        return "довжина не більше " + std::to_string(limit) + " символів";
    }
    target = value;
    return "";
}

std::string setUrl(std::string& target, std::string value) {
    while (!value.empty() && value.back() == '/') value.pop_back();
    const std::string scheme = "https://";
    if (value.rfind(scheme, 0) != 0 || value.size() == scheme.size()) {
        return "адреса має починатися з " + scheme;
    }
    return setText(target, value, 127);
}

std::string setScale(float& target, const std::string& value) {
    float number = 0;
    const std::string error = setNumber(number, value, -100000, 100000);
    if (!error.empty()) return error;
    if (std::fabs(number) < 0.001f) return "масштаб не може бути нульовим";
    target = number;
    return "";
}

}  // namespace

std::string applySetting(Settings& s, const std::string& key, const std::string& value) {
    if (key == "wifi_ssid") {
        return value.empty() ? "назва не може бути порожньою"
                             : setText(s.network.ssid, value, 32);
    }
    if (key == "wifi_password") return setText(s.network.password, value, 63);
    if (key == "server_url") return setUrl(s.network.serverUrl, value);
    if (key == "device_key") return setText(s.network.deviceKey, value, 100);
    if (key == "shelf_id") return setInteger(s.network.shelfId, value, 0, 1000000);
    // Довша перерва завершила б порушення на сервері (kMaxGapSeconds).
    if (key == "report_seconds") return setInteger(s.reportSeconds, value, 5, 600);
    if (key == "temp_limit") {
        return setNumber(s.thresholds.temperatureLimit, value, -30, 50);
    }
    if (key == "temp_minutes") {
        return setNumber(s.thresholds.temperatureMinutes, value, 0.1f, 1440);
    }
    if (key == "door_minutes") {
        return setNumber(s.thresholds.doorMinutes, value, 0.1f, 1440);
    }
    if (key == "weight_change") {
        return setNumber(s.thresholds.weightChangeG, value, 1, 10000);
    }
    if (key == "temp_offset") return setNumber(s.temperatureOffset, value, -5, 5);
    if (key == "weight_zero") return setNumber(s.weight.zero, value, -8388608, 8388607);
    if (key == "weight_scale") return setScale(s.weight.unitsPerGram, value);
    return "невідомий параметр";
}

std::string readSetting(const Settings& s, const std::string& key) {
    if (key == "wifi_ssid") return s.network.ssid;
    if (key == "wifi_password") return s.network.password;
    if (key == "server_url") return s.network.serverUrl;
    if (key == "device_key") return s.network.deviceKey;
    if (key == "shelf_id") return std::to_string(s.network.shelfId);
    if (key == "report_seconds") return std::to_string(s.reportSeconds);
    if (key == "temp_limit") return format(s.thresholds.temperatureLimit);
    if (key == "temp_minutes") return format(s.thresholds.temperatureMinutes);
    if (key == "door_minutes") return format(s.thresholds.doorMinutes);
    if (key == "weight_change") return format(s.thresholds.weightChangeG);
    if (key == "temp_offset") return format(s.temperatureOffset);
    if (key == "weight_zero") return format(s.weight.zero);
    if (key == "weight_scale") return format(s.weight.unitsPerGram);
    return "";
}

}  // namespace fridge
