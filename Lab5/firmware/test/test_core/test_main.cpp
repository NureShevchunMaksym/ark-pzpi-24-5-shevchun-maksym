// Тести бізнес-логіки пристрою. Запуск: pio test -e native
#include <ArduinoJson.h>
#include <unity.h>

#include <vector>

#include "Monitor.h"
#include "Protocol.h"

using namespace fridge;

void setUp() {}
void tearDown() {}

namespace {

Settings defaults() {
    Settings settings;
    settings.weight = {100, 0.5f};
    return settings;
}

float rawFor(const Settings& s, float grams) {
    return s.weight.zero + grams * s.weight.unitsPerGram;
}

// Подає однакову температуру кожні 60 секунд; повертає знайдені порушення.
Monitor::Violations hold(Monitor& monitor, float temperature, uint32_t from,
                         uint32_t to) {
    Monitor::Violations all;
    for (uint32_t now = from; now <= to; now += 60) {
        for (auto& item : monitor.addClimate(Climate{temperature, 60}, now)) {
            all.push_back(item);
        }
    }
    return all;
}

Monitor::Violations weigh(Monitor& monitor, float raw, uint32_t from, int count = 5) {
    Monitor::Violations all;
    for (int i = 0; i < count; ++i) {
        for (auto& item : monitor.addWeight(raw, from + i)) all.push_back(item);
    }
    return all;
}

Record reading(uint32_t number, int64_t offset = 1000) {
    Record record;
    record.bootId = 0xAB;
    record.number = number;
    record.clockOffset = offset;
    return record;
}

Record event(uint32_t number) {
    Record record = reading(number);
    record.kind = Record::Kind::Event;
    return record;
}

}  // namespace

// ------------------------------------------------------- обробка сигналів

void test_temperature_filter_ignores_single_spike() {
    TemperatureFilter filter;
    for (int i = 0; i < 5; ++i) filter.add(4);
    TEST_ASSERT_FLOAT_WITHIN(0.01, 4, filter.add(45));
    TEST_ASSERT_FLOAT_WITHIN(0.01, 4, filter.add(4));
}

void test_temperature_filter_follows_real_change() {
    TemperatureFilter filter;
    filter.add(4);
    float value = 0;
    for (int i = 0; i < 12; ++i) value = filter.add(10);
    TEST_ASSERT_FLOAT_WITHIN(0.1, 10, value);
}

void test_weight_is_known_only_when_stable() {
    WeightFilter filter;
    for (float value : {500, 502, 499, 501}) TEST_ASSERT_FALSE(filter.add(value));
    TEST_ASSERT_FLOAT_WITHIN(0.01, 500.4, *filter.add(500));
    TEST_ASSERT_FALSE(filter.add(900));
}

void test_debouncer_ignores_bounce() {
    Debouncer contact;
    TEST_ASSERT_FALSE(contact.update(true, 0));
    TEST_ASSERT_FALSE(contact.update(false, 20));
    TEST_ASSERT_FALSE(contact.update(true, 40));
    TEST_ASSERT_FALSE(contact.update(true, 80));
    TEST_ASSERT_TRUE(contact.update(true, 90));
}

void test_weight_calibration() {
    WeightCalibration calibration{100, 1};
    calibration.unitsPerGram = *calibration.scaleFor(520, 1000);
    TEST_ASSERT_FLOAT_WITHIN(0.001, 0.42, calibration.unitsPerGram);
    TEST_ASSERT_FLOAT_WITHIN(0.1, 500, calibration.toGrams(310));
    TEST_ASSERT_FALSE(calibration.scaleFor(101, 1000));
    TEST_ASSERT_FALSE(calibration.scaleFor(520, 0));
}

void test_trend_predicts_time_to_limit() {
    TemperatureTrend trend;
    const uint32_t start = 4000000;
    for (int i = 0; i < 25; ++i) trend.add(start + i * 60, 2 + 0.1f * i);
    TEST_ASSERT_FLOAT_WITHIN(0.001, 0.1, *trend.slope());
    TEST_ASSERT_FLOAT_WITHIN(0.1, 6, *trend.minutesTo(5, 4.4));
    TEST_ASSERT_FALSE(trend.minutesTo(5, 6));
}

void test_trend_ignores_flat_line_and_few_points() {
    TemperatureTrend trend;
    for (int i = 0; i < 4; ++i) trend.add(i * 60, i);
    TEST_ASSERT_FALSE(trend.slope());
    TemperatureTrend flat;
    for (int i = 0; i < 10; ++i) flat.add(i * 60, 4);
    TEST_ASSERT_FALSE(flat.minutesTo(5, 4));
}

void test_heat_exposure_is_integral() {
    HeatExposure exposure;
    for (int minute = 0; minute <= 120; minute += 10) {
        exposure.add(minute * 60, 10, 5, kMaxGapSeconds);
    }
    TEST_ASSERT_FLOAT_WITHIN(0.01, 10, exposure.total());
    exposure.add(200 * 60, 10, 5, kMaxGapSeconds);  // перерва не враховується
    TEST_ASSERT_FLOAT_WITHIN(0.01, 10, exposure.total());
}

// ---------------------------------------------------------------- правила

void test_overheat_starts_exactly_at_limit_duration() {
    Monitor monitor(defaults());
    hold(monitor, 8, 0, 29 * 60);
    TEST_ASSERT_FALSE(monitor.alarm(Rule::Temperature));
    hold(monitor, 8, 30 * 60, 30 * 60);
    TEST_ASSERT_TRUE(monitor.alarm(Rule::Temperature));
}

void test_overheat_is_reported_when_finished() {
    Monitor monitor(defaults());
    TEST_ASSERT_EQUAL(0, hold(monitor, 8, 0, 40 * 60).size());
    const auto found = hold(monitor, 3, 41 * 60, 60 * 60);
    TEST_ASSERT_EQUAL(1, found.size());
    TEST_ASSERT_EQUAL(0, found[0].startedAt);
    TEST_ASSERT_FLOAT_WITHIN(0.01, 8, found[0].value);
    TEST_ASSERT_FALSE(monitor.alarm());
}

void test_short_overheat_and_exact_limit_are_normal() {
    Monitor monitor(defaults());
    TEST_ASSERT_EQUAL(0, hold(monitor, 8, 0, 10 * 60).size());
    TEST_ASSERT_EQUAL(0, hold(monitor, 5, 11 * 60, 90 * 60).size());
    TEST_ASSERT_FALSE(monitor.alarm());
}

void test_long_gap_interrupts_overheat() {
    Monitor monitor(defaults());
    hold(monitor, 8, 0, 20 * 60);
    hold(monitor, 8, 40 * 60, 50 * 60);
    TEST_ASSERT_FALSE(monitor.alarm());
}

void test_door_must_be_open_longer_than_limit() {
    Monitor monitor(defaults());
    monitor.setDoor(true, 100);
    monitor.setDoor(true, 220);
    TEST_ASSERT_FALSE(monitor.alarm(Rule::Door));
    monitor.setDoor(true, 221);
    TEST_ASSERT_TRUE(monitor.alarm(Rule::Door));
    const auto found = monitor.setDoor(false, 340);
    TEST_ASSERT_EQUAL(1, found.size());
    TEST_ASSERT_FLOAT_WITHIN(0.01, 4, found[0].value);
}

void test_weight_change_with_closed_door() {
    const Settings settings = defaults();
    Monitor monitor(settings);
    TEST_ASSERT_EQUAL(0, weigh(monitor, rawFor(settings, 1800), 0).size());
    TEST_ASSERT_EQUAL(0, weigh(monitor, rawFor(settings, 1760), 10).size());
    const auto found = weigh(monitor, rawFor(settings, 1450), 20);
    TEST_ASSERT_EQUAL(1, found.size());
    TEST_ASSERT_FLOAT_WITHIN(0.5, -310, found[0].value);
}

void test_weight_change_with_open_door_is_allowed() {
    const Settings settings = defaults();
    Monitor monitor(settings);
    weigh(monitor, rawFor(settings, 1800), 0);
    monitor.setDoor(true, 10);
    TEST_ASSERT_FALSE(monitor.state().weight);
    TEST_ASSERT_EQUAL(0, weigh(monitor, rawFor(settings, 1000), 11).size());
    monitor.setDoor(false, 20);
    TEST_ASSERT_EQUAL(0, weigh(monitor, rawFor(settings, 1000), 21).size());
    TEST_ASSERT_FLOAT_WITHIN(0.5, 1000, *monitor.state().weight);
}

void test_calibration_change_is_not_a_violation() {
    Settings settings = defaults();
    Monitor monitor(settings);
    weigh(monitor, 600, 0);
    settings.weight.unitsPerGram = 0.25f;
    monitor.configure(settings);
    TEST_ASSERT_EQUAL(0, weigh(monitor, 600, 10).size());
    TEST_ASSERT_FLOAT_WITHIN(0.5, 2000, *monitor.state().weight);
}

void test_silent_scale_makes_weight_unknown() {
    const Settings settings = defaults();
    Monitor monitor(settings);
    weigh(monitor, rawFor(settings, 1000), 0);
    monitor.addWeight(std::nullopt, 20);
    TEST_ASSERT_TRUE(monitor.state().weight.has_value());
    monitor.addWeight(std::nullopt, 40);
    TEST_ASSERT_FALSE(monitor.state().weight.has_value());
}

void test_faulty_sensor_keeps_last_value() {
    Monitor monitor(defaults());
    monitor.addClimate(Climate{4, 60}, 0);
    monitor.addClimate(Climate{85, 60}, 2);
    TEST_ASSERT_FALSE(monitor.state().sensorOk);
    TEST_ASSERT_FLOAT_WITHIN(0.01, 4, monitor.state().temperature);
    monitor.addClimate(std::nullopt, 4);
    TEST_ASSERT_FALSE(monitor.state().sensorOk);
    TEST_ASSERT_TRUE(monitor.state().climateKnown);
}

void test_temperature_offset_is_applied() {
    Settings settings = defaults();
    settings.temperatureOffset = -0.5;
    Monitor monitor(settings);
    monitor.addClimate(Climate{5, 60}, 0);
    TEST_ASSERT_FLOAT_WITHIN(0.01, 4.5, monitor.state().temperature);
}

// ----------------------------------------------------------- налаштування

void test_settings_accept_valid_values() {
    Settings settings;
    TEST_ASSERT_EQUAL_STRING("", applySetting(settings, "temp_limit", "6.5").c_str());
    TEST_ASSERT_EQUAL_STRING("", applySetting(settings, "shelf_id", "3").c_str());
    applySetting(settings, "server_url", "https://10.0.0.5:8443/");
    TEST_ASSERT_EQUAL_FLOAT(6.5, settings.thresholds.temperatureLimit);
    TEST_ASSERT_EQUAL(3, settings.network.shelfId);
    TEST_ASSERT_EQUAL_STRING("https://10.0.0.5:8443", settings.network.serverUrl.c_str());
}

void test_settings_reject_invalid_values() {
    const std::vector<std::pair<const char*, const char*>> wrong = {
        {"temp_limit", "abc"},   {"temp_limit", ""},       {"temp_limit", "nan"},
        {"temp_limit", "90"},    {"door_minutes", "0"},    {"report_seconds", "3600"},
        {"shelf_id", "1.5"},     {"server_url", "http://x"}, {"server_url", "https://"},
        {"weight_scale", "0"},   {"wifi_ssid", ""},        {"color", "red"},
    };
    for (const auto& [key, value] : wrong) {
        Settings settings;
        const std::string before = readSetting(settings, key);
        TEST_ASSERT_FALSE_MESSAGE(applySetting(settings, key, value).empty(), key);
        TEST_ASSERT_EQUAL_STRING(before.c_str(), readSetting(settings, key).c_str());
    }
}

void test_every_setting_survives_save_and_load() {
    Settings original;
    const char* values[] = {"Home",  "secret", "https://a:1", "k1", "7",   "30",  "6",
                            "20",    "3",      "80",         "0.5", "120", "0.41"};
    for (size_t i = 0; i < kSettings.size(); ++i) {
        const auto error = applySetting(original, kSettings[i].key, values[i]);
        TEST_ASSERT_EQUAL_STRING_MESSAGE("", error.c_str(), kSettings[i].key);
    }
    Settings loaded;
    for (const auto& item : kSettings) {
        applySetting(loaded, item.key, readSetting(original, item.key));
        TEST_ASSERT_EQUAL_STRING(readSetting(original, item.key).c_str(),
                                 readSetting(loaded, item.key).c_str());
    }
}

// -------------------------------------------------------- черга та обмін

void test_queue_drops_oldest_when_full() {
    RecordQueue queue(3);
    for (uint32_t i = 1; i <= 3; ++i) TEST_ASSERT_TRUE(queue.push(reading(i)));
    TEST_ASSERT_FALSE(queue.push(reading(4)));
    TEST_ASSERT_EQUAL(2, queue.all().front().number);
    TEST_ASSERT_EQUAL(1, queue.removed());
}

void test_queue_confirms_only_sent_records() {
    RecordQueue queue(3);
    for (uint32_t i = 1; i <= 3; ++i) queue.push(reading(i));
    const auto batch = queue.nextBatch(2);
    queue.push(reading(4));  // під час запиту витіснено запис 1
    queue.confirm(batch);
    TEST_ASSERT_EQUAL(2, queue.size());
    TEST_ASSERT_EQUAL(3, queue.all().front().number);
}

void test_queue_sends_event_separately() {
    RecordQueue queue(10);
    queue.push(reading(1));
    queue.push(reading(2));
    queue.push(event(3));
    queue.push(reading(4));
    TEST_ASSERT_EQUAL(2, queue.nextBatch(20).size());
    queue.confirm(queue.nextBatch(20));
    TEST_ASSERT_EQUAL(1, queue.nextBatch(20).size());
    TEST_ASSERT_EQUAL(3, queue.nextBatch(20)[0].number);
}

void test_queue_sets_time_after_synchronization() {
    RecordQueue queue(10);
    queue.push(reading(1, 0));
    Record old = reading(2, 0);
    old.bootId = 0xCD;
    queue.push(old);
    queue.setClock(0xAB, 5000);
    TEST_ASSERT_EQUAL(5000, queue.all().front().clockOffset);
    TEST_ASSERT_EQUAL(1, queue.dropUntimed());
    TEST_ASSERT_EQUAL(1, queue.size());
}

void test_reading_json() {
    Record record = reading(7, 1767225600);
    record.startedAt = 61;
    record.temperature = 4.26f;
    record.humidity = 60;
    record.sensorOk = true;
    record.shelfId = 2;
    record.weight = 1450.04f;
    TEST_ASSERT_EQUAL_STRING(
        "{\"readings\":[{\"message_id\":\"000000ab-7\",\"temperature\":4.3,"
        "\"humidity\":60,\"door_open\":false,\"sensor_ok\":true,"
        "\"recorded_at\":\"2026-01-01T00:01:01Z\","
        "\"weights\":[{\"shelf_id\":2,\"weight_g\":1450}]}]}",
        readingsJson({record}).c_str());
}

void test_event_json() {
    Record record = event(8);
    record.clockOffset = 1767225600;
    record.rule = Rule::Door;
    record.endedAt = 240;
    record.value = 4;
    record.shelfId = 2;
    TEST_ASSERT_EQUAL_STRING(
        "{\"message_id\":\"000000ab-8\",\"rule_code\":\"R-02\","
        "\"started_at\":\"2026-01-01T00:00:00Z\","
        "\"ended_at\":\"2026-01-01T00:04:00Z\",\"value\":4}",
        eventJson(record).c_str());
}

void test_server_answers() {
    TEST_ASSERT_TRUE(classify(200) == Outcome::Delivered);
    TEST_ASSERT_TRUE(classify(204) == Outcome::Delivered);
    TEST_ASSERT_TRUE(classify(401) == Outcome::BadKey);
    TEST_ASSERT_TRUE(classify(422) == Outcome::Refused);
    for (int status : {-1, 0, 408, 429, 500, 503}) {
        TEST_ASSERT_TRUE(classify(status) == Outcome::Retry);
    }
}

void test_backoff_grows_to_minute() {
    Backoff pause;
    for (uint32_t expected : {2, 4, 8, 16, 32, 60, 60}) {
        TEST_ASSERT_EQUAL(expected, pause.next());
    }
    pause.reset();
    TEST_ASSERT_EQUAL(2, pause.next());
}

int main() {
    UNITY_BEGIN();
    RUN_TEST(test_temperature_filter_ignores_single_spike);
    RUN_TEST(test_temperature_filter_follows_real_change);
    RUN_TEST(test_weight_is_known_only_when_stable);
    RUN_TEST(test_debouncer_ignores_bounce);
    RUN_TEST(test_weight_calibration);
    RUN_TEST(test_trend_predicts_time_to_limit);
    RUN_TEST(test_trend_ignores_flat_line_and_few_points);
    RUN_TEST(test_heat_exposure_is_integral);
    RUN_TEST(test_overheat_starts_exactly_at_limit_duration);
    RUN_TEST(test_overheat_is_reported_when_finished);
    RUN_TEST(test_short_overheat_and_exact_limit_are_normal);
    RUN_TEST(test_long_gap_interrupts_overheat);
    RUN_TEST(test_door_must_be_open_longer_than_limit);
    RUN_TEST(test_weight_change_with_closed_door);
    RUN_TEST(test_weight_change_with_open_door_is_allowed);
    RUN_TEST(test_calibration_change_is_not_a_violation);
    RUN_TEST(test_silent_scale_makes_weight_unknown);
    RUN_TEST(test_faulty_sensor_keeps_last_value);
    RUN_TEST(test_temperature_offset_is_applied);
    RUN_TEST(test_settings_accept_valid_values);
    RUN_TEST(test_settings_reject_invalid_values);
    RUN_TEST(test_every_setting_survives_save_and_load);
    RUN_TEST(test_queue_drops_oldest_when_full);
    RUN_TEST(test_queue_confirms_only_sent_records);
    RUN_TEST(test_queue_sends_event_separately);
    RUN_TEST(test_queue_sets_time_after_synchronization);
    RUN_TEST(test_reading_json);
    RUN_TEST(test_event_json);
    RUN_TEST(test_server_answers);
    RUN_TEST(test_backoff_grows_to_minute);
    return UNITY_END();
}
