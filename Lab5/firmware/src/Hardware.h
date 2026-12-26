#pragma once
// Датчики, екран і світлодіоди. Контакти відповідають diagram.json.

#include <Adafruit_SSD1306.h>
#include <DHTesp.h>
#include <HX711.h>

#include <optional>

#include "Monitor.h"

namespace pins {
constexpr uint8_t kClimate = 15;
constexpr uint8_t kDoor = 4;
constexpr uint8_t kScaleData = 16;
constexpr uint8_t kScaleClock = 17;
constexpr uint8_t kAlarmLed = 25;
constexpr uint8_t kNetworkLed = 26;
}  // namespace pins

class Sensors {
public:
    void begin();
    std::optional<fridge::Climate> readClimate();
    bool isDoorOpen();
    std::optional<float> readScale();
    // Середнє кількох вимірювань для калібрування.
    std::optional<float> averageScale();

private:
    DHTesp climate_;
    HX711 scale_;
    static constexpr int kMaxScaleMisses = 3;
    int scaleMisses_ = 0;
    fridge::Debouncer door_;
};

class Panel {
public:
    void begin();
    void show(const fridge::State& state, bool alarm, bool online, size_t queued);

private:
    Adafruit_SSD1306 screen_{128, 64, &Wire, -1};
    bool hasScreen_ = false;
};
