// IoT клієнт системи моніторингу свіжості продуктів у холодильнику.

#include <Arduino.h>
#include <esp_timer.h>

#include "Console.h"
#include "Hardware.h"
#include "Log.h"
#include "Monitor.h"
#include "Storage.h"
#include "Uploader.h"

using fridge::Record;
using fridge::Rule;

namespace {

constexpr uint32_t kSensorPeriodMs = 2000;  // DHT22 оновлюється раз на 2 секунди

fridge::Settings settings;
fridge::Monitor monitor{settings};
Sensors sensors;
Panel panel;
Uploader uploader;
Console console{settings, monitor, sensors, uploader};

uint32_t lastSensorsMs = 0;
uint32_t lastReport = 0;
bool temperatureAlarm = false;
bool doorAlarm = false;

uint32_t uptimeSeconds() { return esp_timer_get_time() / 1000000; }

String weightText(const std::optional<float>& weight) {
    return weight ? String(lroundf(*weight)) + " г" : String("невідома");
}

void report(uint32_t now) {
    const fridge::State& state = monitor.state();
    lastReport = now;
    if (!state.climateKnown) return;  // датчик ще жодного разу не відповів
    Record record;
    record.startedAt = now;
    record.temperature = state.temperature;
    record.humidity = state.humidity;
    record.doorOpen = state.doorOpen;
    record.sensorOk = state.sensorOk;
    record.weight = state.weight.value_or(-1);
    uploader.enqueue(record);
    logLine("%.1f °C, %.0f %%, двері %s, вага %s, у черзі %u",
                  state.temperature, state.humidity,
                  state.doorOpen ? "відчинені" : "зачинені",
                  weightText(state.weight).c_str(),
                  uploader.queued());
}

void handle(const fridge::Monitor::Violations& violations) {
    for (const auto& item : violations) {
        Record record;
        record.kind = Record::Kind::Event;
        record.rule = item.rule;
        record.startedAt = item.startedAt;
        record.endedAt = item.endedAt;
        record.value = item.value;
        uploader.enqueue(record);
        const char* unit = item.rule == Rule::Temperature ? "°C"
                           : item.rule == Rule::Door      ? "хв"
                                                          : "г";
        logLine("ПОДІЯ R-0%d: %.1f %s", int(item.rule), item.value, unit);
    }
}

// Тривога вмикається одразу, не чекаючи завершення порушення чи мережі.
void announce(Rule rule, bool& previous, const char* text) {
    const bool current = monitor.alarm(rule);
    if (current && !previous) logLine("ТРИВОГА: %s", text);
    previous = current;
}

void readSensors(uint32_t now) {
    handle(monitor.addClimate(sensors.readClimate(), now));
    handle(monitor.addWeight(sensors.readScale(), now));
}

}  // namespace

void setup() {
    Serial.begin(115200);
    logLine("Пристрій моніторингу холодильника. Список команд: help");
    if (!storage::begin()) logLine("Пам'ять для журналу недоступна");
    settings = storage::loadSettings();
    monitor.configure(settings);
    sensors.begin();
    panel.begin();
    uploader.begin(settings.network);
}

void loop() {
    const uint32_t now = uptimeSeconds();
    console.poll();

    const bool wasOpen = monitor.state().doorOpen;
    handle(monitor.setDoor(sensors.isDoorOpen(), now));
    if (monitor.state().doorOpen != wasOpen) report(now);

    if (millis() - lastSensorsMs >= kSensorPeriodMs) {
        lastSensorsMs = millis();
        readSensors(now);
        panel.show(monitor.state(), monitor.alarm(), uploader.online(),
                   uploader.queued());
    }
    announce(Rule::Temperature, temperatureAlarm, "температура вища за норму");
    announce(Rule::Door, doorAlarm, "двері відчинені надто довго");

    if (now - lastReport >= settings.reportSeconds) {
        monitor.addTrendPoint(now);
        report(now);
    }
    delay(10);
}
