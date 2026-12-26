#pragma once
// Бізнес-логіка пристрою: перетворює покази датчиків на стан і порушення.

#include <optional>
#include <vector>

#include "Analysis.h"
#include "Filters.h"
#include "Rules.h"
#include "Settings.h"

namespace fridge {

struct Climate {
    float temperature;
    float humidity;
};

struct State {
    float temperature = 0;
    float humidity = 0;
    bool climateKnown = false;  // датчик хоча б раз дав правильне значення
    bool sensorOk = false;      // останнє вимірювання правильне
    bool doorOpen = false;
    std::optional<float> weight;
    std::optional<float> minutesToLimit;  // прогноз
    float heatExposure = 0;               // °C·год
    float scaleCode = 0;                  // останній код АЦП
};

class Monitor {
public:
    using Violations = std::vector<Violation>;

    explicit Monitor(const Settings& settings) { configure(settings); }

    void configure(const Settings& settings);

    // climate порожній, якщо датчик не відповів.
    Violations addClimate(std::optional<Climate> climate, uint32_t now);
    // raw порожній, якщо датчик ваги не відповів.
    Violations addWeight(std::optional<float> raw, uint32_t now);
    Violations setDoor(bool open, uint32_t now);
    void addTrendPoint(uint32_t now);

    const State& state() const { return state_; }
    bool alarm(Rule rule) const;
    bool alarm() const { return alarm(Rule::Temperature) || alarm(Rule::Door); }

private:
    Thresholds thresholds_;
    WeightCalibration calibration_;
    float temperatureOffset_ = 0;
    State state_;
    TemperatureFilter temperatureFilter_;
    WeightFilter weightFilter_;
    TemperatureTrend trend_;
    HeatExposure exposure_;
    DurationRule temperatureRule_{Rule::Temperature, true};
    DurationRule doorRule_{Rule::Door, false};
    WeightRule weightRule_;
    uint32_t scaleSeenAt_ = 0;
};

}  // namespace fridge
