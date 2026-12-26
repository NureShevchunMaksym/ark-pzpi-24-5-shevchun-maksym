#pragma once
// Правила виявлення порушень R-01, R-02 і R-03. Час - секунди від запуску.

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <optional>

namespace fridge {

constexpr uint32_t kMaxGapSeconds = 15 * 60;  // так само, як на сервері

enum class Rule : uint8_t { Temperature = 1, Door = 2, Weight = 3 };

struct Violation {
    Rule rule;
    uint32_t startedAt;
    uint32_t endedAt;
    float value;
};

// Порушення, яке має тривати певний час: R-01 і R-02.
class DurationRule {
public:
    // inclusive: подія виникає, коли тривалість дорівнює порогу (R-01).
    DurationRule(Rule rule, bool inclusive) : rule_(rule), inclusive_(inclusive) {}

    // Повертає завершене порушення. value - значення, найбільше з яких зберігається.
    std::optional<Violation> update(bool violated, uint32_t now, float value,
                                    float minMinutes) {
        std::optional<Violation> finished;
        // Стан протягом довгої перерви невідомий і не вважається порушенням.
        if (running_ && now - lastSeen_ > kMaxGapSeconds) finished = finish(lastSeen_);
        if (violated) {
            if (!running_) start(now, value);
            peak_ = std::max(peak_, value);
            active_ = active_ || lasts(now - startedAt_, minMinutes);
        } else if (running_) {
            active_ = active_ || lasts(now - startedAt_, minMinutes);
            finished = finish(now);
        }
        lastSeen_ = now;
        return finished;
    }

    bool active() const { return active_; }

private:
    bool lasts(uint32_t seconds, float minMinutes) const {
        const float limit = minMinutes * 60;
        return inclusive_ ? seconds >= limit : seconds > limit;
    }

    void start(uint32_t now, float value) {
        running_ = true;
        active_ = false;
        startedAt_ = now;
        peak_ = value;
    }

    std::optional<Violation> finish(uint32_t now) {
        const bool wasActive = active_;
        running_ = active_ = false;
        if (!wasActive) return std::nullopt;
        const float minutes = (now - startedAt_) / 60.0f;
        return Violation{rule_, startedAt_, now, rule_ == Rule::Door ? minutes : peak_};
    }

    Rule rule_;
    bool inclusive_;
    bool running_ = false;
    bool active_ = false;
    uint32_t startedAt_ = 0;
    uint32_t lastSeen_ = 0;
    float peak_ = 0;
};

// R-03: стала вага змінилася, хоча двері не відчиняли.
class WeightRule {
public:
    std::optional<Violation> update(float grams, uint32_t now, float limitG) {
        std::optional<Violation> found;
        if (known_ && now - seenAt_ <= kMaxGapSeconds) {
            const float change = grams - weight_;
            if (std::fabs(change) > limitG) {
                found = Violation{Rule::Weight, seenAt_, now, change};
            }
        }
        known_ = true;
        weight_ = grams;
        seenAt_ = now;
        return found;
    }

    // Після відкриття дверей зміна ваги дозволена.
    void forget() { known_ = false; }

private:
    bool known_ = false;
    float weight_ = 0;
    uint32_t seenAt_ = 0;
};

}  // namespace fridge
