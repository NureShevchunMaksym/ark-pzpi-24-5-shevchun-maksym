#pragma once
// Калібрування ваги, прогноз температури та накопичене перегрівання.

#include <array>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <optional>

namespace fridge {

// Лінійне калібрування: вага = (код АЦП - нуль) / (кодів на грам).
struct WeightCalibration {
    float zero = 0;
    float unitsPerGram = 0.42f;  // тензодатчик 5 кг у симуляторі Wokwi

    float toGrams(float raw) const { return (raw - zero) / unitsPerGram; }

    // Обчислює масштаб за еталонною вагою; nullopt, якщо код майже не змінився.
    std::optional<float> scaleFor(float raw, float knownGrams) const {
        const float change = raw - zero;
        if (knownGrams <= 0 || std::fabs(change) < 10) return std::nullopt;
        return change / knownGrams;
    }
};

// Прогноз методом найменших квадратів за останніми N точками.
class TemperatureTrend {
public:
    void add(uint32_t seconds, float temperature) {
        points_[next_] = {seconds, temperature};
        next_ = (next_ + 1) % kPoints;
        if (size_ < kPoints) ++size_;
    }

    // Швидкість зміни, °C/хв.
    std::optional<float> slope() const {
        if (size_ < kMinimum) return std::nullopt;
        // Відлік від однієї з точок зберігає точність для великого часу роботи.
        const uint32_t origin = points_[0].seconds;
        double sumX = 0, sumY = 0, sumXY = 0, sumXX = 0;
        for (size_t i = 0; i < size_; ++i) {
            const double x = int32_t(points_[i].seconds - origin) / 60.0;
            const double y = points_[i].temperature;
            sumX += x;
            sumY += y;
            sumXY += x * y;
            sumXX += x * x;
        }
        const double divisor = size_ * sumXX - sumX * sumX;
        if (divisor <= 0) return std::nullopt;
        return float((size_ * sumXY - sumX * sumY) / divisor);
    }

    // Через скільки хвилин температура досягне межі, якщо зростатиме так само.
    std::optional<float> minutesTo(float limit, float current) const {
        const auto speed = slope();
        if (!speed || *speed < kNoise || current >= limit) return std::nullopt;
        return (limit - current) / *speed;
    }

private:
    struct Point {
        uint32_t seconds;
        float temperature;
    };
    static constexpr size_t kPoints = 10;
    static constexpr size_t kMinimum = 5;
    static constexpr float kNoise = 0.02f;  // повільніша зміна - це шум
    std::array<Point, kPoints> points_{};
    size_t next_ = 0;
    size_t size_ = 0;
};

// Інтеграл перевищення температури за часом (метод трапецій), °C·год.
class HeatExposure {
public:
    void add(uint32_t seconds, float temperature, float limit, uint32_t maxGap) {
        const float excess = std::fmax(0.0f, temperature - limit);
        if (started_ && seconds - lastSeconds_ <= maxGap) {
            total_ += (excess + lastExcess_) / 2 * (seconds - lastSeconds_) / 3600;
        }
        started_ = true;
        lastSeconds_ = seconds;
        lastExcess_ = excess;
    }

    float total() const { return total_; }

private:
    bool started_ = false;
    uint32_t lastSeconds_ = 0;
    float lastExcess_ = 0;
    float total_ = 0;
};

}  // namespace fridge
