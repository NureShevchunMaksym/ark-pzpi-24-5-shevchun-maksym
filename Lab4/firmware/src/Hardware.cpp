#include "Hardware.h"

#include "Log.h"

void Sensors::begin() {
    climate_.setup(pins::kClimate, DHTesp::DHT22);
    pinMode(pins::kDoor, INPUT_PULLUP);
    scale_.begin(pins::kScaleData, pins::kScaleClock);
}

std::optional<fridge::Climate> Sensors::readClimate() {
    const TempAndHumidity value = climate_.getTempAndHumidity();
    if (climate_.getStatus() != DHTesp::ERROR_NONE) return std::nullopt;
    return fridge::Climate{value.temperature, value.humidity};
}

// Геркон зачинених дверей з'єднує контакт із землею.
bool Sensors::isDoorOpen() {
    return door_.update(digitalRead(pins::kDoor) == HIGH, millis());
}

std::optional<float> Sensors::readScale() {
    if (!scale_.is_ready()) {
        // Датчик, що довго мовчить, перезапускається через вимкнення живлення.
        if (++scaleMisses_ >= kMaxScaleMisses) {
            scaleMisses_ = 0;
            scale_.power_down();
            delayMicroseconds(100);
            scale_.power_up();
        }
        return std::nullopt;
    }
    scaleMisses_ = 0;
    return float(scale_.read());
}

std::optional<float> Sensors::averageScale() {
    constexpr int kSamples = 10;
    float sum = 0;
    for (int i = 0; i < kSamples; ++i) {
        // Коротка пауза між перевірками дає змогу працювати іншим задачам.
        if (!scale_.wait_ready_timeout(1000, 5)) return std::nullopt;
        sum += scale_.read();
    }
    return sum / kSamples;
}

void Panel::begin() {
    pinMode(pins::kAlarmLed, OUTPUT);
    pinMode(pins::kNetworkLed, OUTPUT);
    hasScreen_ = screen_.begin(SSD1306_SWITCHCAPVCC, 0x3C);
    if (!hasScreen_) logLine("Екран не знайдено, робота триває без нього");
}

void Panel::show(const fridge::State& state, bool alarm, bool online, size_t queued) {
    digitalWrite(pins::kAlarmLed, alarm ? HIGH : LOW);
    digitalWrite(pins::kNetworkLed, online ? LOW : HIGH);
    if (!hasScreen_) return;

    screen_.clearDisplay();
    screen_.setTextColor(SSD1306_WHITE);
    screen_.setCursor(0, 0);
    screen_.setTextSize(2);
    if (state.climateKnown && state.sensorOk) {
        screen_.printf("%.1f C\n", state.temperature);
    } else {
        screen_.println("--.- C");
    }
    screen_.setTextSize(1);
    screen_.printf("\nDoor:   %s\n", state.doorOpen ? "OPEN" : "closed");
    if (state.weight) {
        screen_.printf("Weight: %.0f g\n", *state.weight);
    } else {
        screen_.println("Weight: ...");
    }
    screen_.printf("Server: %s %u\n", online ? "ok" : "offline", unsigned(queued));
    if (alarm) screen_.print("\nALARM");
    screen_.display();
}
