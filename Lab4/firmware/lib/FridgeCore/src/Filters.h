#pragma once
// Цифрова обробка сигналів датчиків.

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <optional>

namespace fridge {

// Останні N значень.
template <size_t N>
class Window {
public:
    void add(float value) {
        values_[next_] = value;
        next_ = (next_ + 1) % N;
        size_ = std::min(size_ + 1, N);
    }

    void clear() { next_ = size_ = 0; }
    bool full() const { return size_ == N; }

    float median() const {
        auto sorted = values_;
        std::sort(sorted.begin(), sorted.begin() + size_);
        const size_t middle = size_ / 2;
        return size_ % 2 ? sorted[middle]
                         : (sorted[middle - 1] + sorted[middle]) / 2;
    }

    float mean() const {
        float sum = 0;
        for (size_t i = 0; i < size_; ++i) sum += values_[i];
        return sum / size_;
    }

    float spread() const {
        const auto [low, high] =
            std::minmax_element(values_.begin(), values_.begin() + size_);
        return *high - *low;
    }

private:
    std::array<float, N> values_{};
    size_t next_ = 0;
    size_t size_ = 0;
};

// Медіана прибирає поодинокі викиди, експоненційне згладжування - шум:
// y = y + a * (x - y).
class TemperatureFilter {
public:
    float add(float value) {
        window_.add(value);
        const float median = window_.median();
        // Без цієї умови значення наближалося б до межі нескінченно довго.
        const bool isClose = smooth_ && std::fabs(median - *smooth_) < kResolution;
        smooth_ = !smooth_ || isClose ? median : *smooth_ + kAlpha * (median - *smooth_);
        return *smooth_;
    }

private:
    static constexpr float kAlpha = 0.4f;
    static constexpr float kResolution = 0.05f;  // половина кроку DHT22
    Window<3> window_;
    std::optional<float> smooth_;
};

// Вага відома лише тоді, коли покази заспокоїлися. Поки продукт кладуть або
// беруть, розкид значень великий, і вимірювання не використовується.
class WeightFilter {
public:
    std::optional<float> add(float grams) {
        window_.add(grams);
        if (!window_.full() || window_.spread() > kToleranceG) return std::nullopt;
        return window_.mean();
    }

    void clear() { window_.clear(); }

private:
    static constexpr float kToleranceG = 10;
    Window<5> window_;
};

// Стан контакту змінюється, лише якщо новий рівень тримається kHoldMs.
class Debouncer {
public:
    bool update(bool level, uint32_t nowMs) {
        if (level == state_) {
            changing_ = false;
        } else if (!changing_) {
            changing_ = true;
            since_ = nowMs;
        } else if (nowMs - since_ >= kHoldMs) {
            state_ = level;
            changing_ = false;
        }
        return state_;
    }

private:
    static constexpr uint32_t kHoldMs = 50;
    bool state_ = false;
    bool changing_ = false;
    uint32_t since_ = 0;
};

}  // namespace fridge
