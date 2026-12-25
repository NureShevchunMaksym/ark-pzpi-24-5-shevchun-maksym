#include "Protocol.h"

#include <ArduinoJson.h>

#include <cmath>
#include <cstdio>
#include <ctime>

namespace fridge {

namespace {

// Одного знака після коми достатньо для датчиків.
double rounded(float value) { return std::round(double(value) * 10) / 10; }

std::string momentOf(const Record& record, uint32_t uptime) {
    return isoTime(record.clockOffset + uptime);
}

const char* ruleCode(Rule rule) {
    switch (rule) {
        case Rule::Temperature: return "R-01";
        case Rule::Door: return "R-02";
        default: return "R-03";
    }
}

std::string serialize(const JsonDocument& document) {
    std::string text;
    serializeJson(document, text);
    return text;
}

}  // namespace

std::string messageId(const Record& record) {
    char text[24];
    std::snprintf(text, sizeof text, "%08lx-%lu", (unsigned long)record.bootId,
                  (unsigned long)record.number);
    return text;
}

std::string isoTime(int64_t epoch) {
    const std::time_t moment = epoch;
    char text[24];
    std::strftime(text, sizeof text, "%Y-%m-%dT%H:%M:%SZ", std::gmtime(&moment));
    return text;
}

std::string readingsJson(const std::vector<Record>& records) {
    JsonDocument document;
    JsonArray readings = document["readings"].to<JsonArray>();
    for (const auto& record : records) {
        JsonObject item = readings.add<JsonObject>();
        item["message_id"] = messageId(record);
        item["temperature"] = rounded(record.temperature);
        item["humidity"] = rounded(record.humidity);
        item["door_open"] = record.doorOpen;
        item["sensor_ok"] = record.sensorOk;
        item["recorded_at"] = momentOf(record, record.startedAt);
        JsonArray weights = item["weights"].to<JsonArray>();
        if (record.shelfId != 0 && record.weight >= 0) {
            JsonObject weight = weights.add<JsonObject>();
            weight["shelf_id"] = record.shelfId;
            weight["weight_g"] = rounded(record.weight);
        }
    }
    return serialize(document);
}

std::string eventJson(const Record& record) {
    JsonDocument document;
    document["message_id"] = messageId(record);
    document["rule_code"] = ruleCode(record.rule);
    document["started_at"] = momentOf(record, record.startedAt);
    document["ended_at"] = momentOf(record, record.endedAt);
    document["value"] = rounded(record.value);
    if (record.rule == Rule::Weight && record.shelfId != 0) {
        document["shelf_id"] = record.shelfId;
    }
    return serialize(document);
}

Outcome classify(int status) {
    if (status >= 200 && status < 300) return Outcome::Delivered;
    if (status == 401 || status == 403) return Outcome::BadKey;
    if (status >= 400 && status < 500 && status != 408 && status != 429) {
        return Outcome::Refused;
    }
    return Outcome::Retry;
}

}  // namespace fridge
