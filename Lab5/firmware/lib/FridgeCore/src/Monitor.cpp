#include "Monitor.h"

#include <cmath>

namespace fridge {

namespace {

constexpr uint32_t kScaleTimeoutSeconds = 30;

// Межі збігаються з перевіркою на сервері; решта значень - збій датчика.
bool isPossible(const Climate& climate) {
    return climate.temperature >= -30 && climate.temperature <= 50 &&
           climate.humidity >= 0 && climate.humidity <= 100;
}

void append(Monitor::Violations& list, const std::optional<Violation>& item) {
    if (item) list.push_back(*item);
}

}  // namespace

void Monitor::configure(const Settings& settings) {
    const bool recalibrated = settings.weight.zero != calibration_.zero ||
                              settings.weight.unitsPerGram != calibration_.unitsPerGram;
    thresholds_ = settings.thresholds;
    calibration_ = settings.weight;
    temperatureOffset_ = settings.temperatureOffset;
    if (recalibrated) {  // зміна калібрування - це не зміна ваги продукту
        weightFilter_.clear();
        weightRule_.forget();
        state_.weight.reset();
    }
}

Monitor::Violations Monitor::addClimate(std::optional<Climate> climate, uint32_t now) {
    Violations found;
    if (climate) climate->temperature += temperatureOffset_;
    state_.sensorOk = climate && isPossible(*climate);
    if (!state_.sensorOk) return found;

    state_.climateKnown = true;
    state_.temperature = temperatureFilter_.add(climate->temperature);
    state_.humidity = climate->humidity;
    const float limit = thresholds_.temperatureLimit;
    append(found, temperatureRule_.update(state_.temperature > limit, now,
                                          state_.temperature,
                                          thresholds_.temperatureMinutes));
    exposure_.add(now, state_.temperature, limit, kMaxGapSeconds);
    state_.heatExposure = exposure_.total();
    return found;
}

Monitor::Violations Monitor::addWeight(std::optional<float> raw,
                                        uint32_t now) {
    Violations found;
    if (!raw) {  // застаріле значення не можна видавати за поточне
        if (now - scaleSeenAt_ > kScaleTimeoutSeconds) state_.weight.reset();
        return found;
    }
    scaleSeenAt_ = now;
    state_.scaleCode = *raw;
    const auto weight = weightFilter_.add(calibration_.toGrams(*raw));
    if (!weight) return found;
    state_.weight = std::fmax(0.0f, *weight);
    if (!state_.doorOpen) {
        append(found, weightRule_.update(*state_.weight, now, thresholds_.weightChangeG));
    }
    return found;
}

Monitor::Violations Monitor::setDoor(bool open, uint32_t now) {
    Violations found;
    if (open != state_.doorOpen) {
        state_.doorOpen = open;
        state_.weight.reset();
        weightFilter_.clear();
        weightRule_.forget();
    }
    append(found, doorRule_.update(open, now, 0, thresholds_.doorMinutes));
    return found;
}

void Monitor::addTrendPoint(uint32_t now) {
    if (!state_.sensorOk) return;
    trend_.add(now, state_.temperature);
    state_.minutesToLimit =
        trend_.minutesTo(thresholds_.temperatureLimit, state_.temperature);
}

bool Monitor::alarm(Rule rule) const {
    if (rule == Rule::Temperature) return temperatureRule_.active();
    if (rule == Rule::Door) return doorRule_.active();
    return false;
}

}  // namespace fridge
