#pragma once
// Черга даних, які ще не підтвердив сервер.

#include <algorithm>
#include <cstdint>
#include <deque>
#include <vector>

#include "Rules.h"

namespace fridge {

// Вимірювання або подія. Зберігається у флешпам'яті без перетворень.
struct Record {
    enum class Kind : uint8_t { Reading, Event };

    int64_t clockOffset = 0;  // час UTC мінус час роботи; 0 - ще невідомий
    uint32_t bootId = 0;      // разом із number дає унікальний номер
    uint32_t number = 0;
    uint32_t startedAt = 0;
    uint32_t endedAt = 0;  // лише для події
    uint32_t shelfId = 0;
    float temperature = 0;
    float humidity = 0;
    float weight = -1;  // від'ємна - вага невідома
    float value = 0;    // лише для події
    Kind kind = Kind::Reading;
    Rule rule = Rule::Temperature;
    bool doorOpen = false;
    bool sensorOk = false;
};

class RecordQueue {
public:
    explicit RecordQueue(size_t capacity) : capacity_(capacity) {}

    // Якщо місця немає, втрачається найстаріший запис. Повертає false при втраті.
    bool push(const Record& record) {
        const bool fits = records_.size() < capacity_;
        if (!fits) {
            records_.pop_front();
            ++removed_;
        }
        records_.push_back(record);
        return fits;
    }

    // Записи цього запуску отримують час, щойно він став відомий.
    void setClock(uint32_t bootId, int64_t offset) {
        for (auto& record : records_) {
            if (record.bootId == bootId && record.clockOffset == 0) {
                record.clockOffset = offset;
            }
        }
    }

    // Час записів попереднього запуску вже не дізнатися.
    size_t dropUntimed() {
        const auto isUntimed = [](const Record& r) { return r.clockOffset == 0; };
        const size_t before = records_.size();
        records_.erase(std::remove_if(records_.begin(), records_.end(), isUntimed),
                       records_.end());
        return before - records_.size();
    }

    // Наступна частина: кілька вимірювань підряд або одна подія.
    std::vector<Record> nextBatch(size_t limit) const {
        std::vector<Record> batch;
        for (const auto& record : records_) {
            const bool isEvent = record.kind == Record::Kind::Event;
            if (batch.size() == limit || (isEvent && !batch.empty())) break;
            batch.push_back(record);
            if (isEvent) break;
        }
        return batch;
    }

    // Прибирає передану частину. Поки тривав запит, старі записи могли
    // витіснити нові, тому порівнюються номери, а не кількість.
    void confirm(const std::vector<Record>& batch) {
        for (const auto& sent : batch) {
            if (!records_.empty() && records_.front().bootId == sent.bootId &&
                records_.front().number == sent.number) {
                records_.pop_front();
            }
        }
    }

    bool empty() const { return records_.empty(); }
    size_t size() const { return records_.size(); }
    size_t removed() const { return removed_; }
    const std::deque<Record>& all() const { return records_; }

private:
    size_t capacity_;
    size_t removed_ = 0;
    std::deque<Record> records_;
};

}  // namespace fridge
