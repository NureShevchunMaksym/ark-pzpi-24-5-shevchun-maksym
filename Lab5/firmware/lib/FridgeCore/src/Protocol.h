#pragma once
// Обмін із сервером: формат повідомлень і реакція на відповіді.

#include <algorithm>
#include <cstdint>
#include <string>
#include <vector>

#include "RecordQueue.h"

namespace fridge {

std::string messageId(const Record& record);
std::string isoTime(int64_t epoch);
std::string readingsJson(const std::vector<Record>& records);
std::string eventJson(const Record& record);

enum class Outcome {
    Delivered,  // записи можна прибрати з черги
    Retry,      // тимчасова помилка, повторити пізніше
    BadKey,     // потрібно виправити ключ пристрою
    Refused,    // сервер ніколи не прийме ці записи
};

// status <= 0 - немає зв'язку.
Outcome classify(int status);

// Пауза перед повторною спробою: 2, 4, 8 ... 60 секунд.
class Backoff {
public:
    uint32_t next() {
        const uint32_t current = seconds_;
        seconds_ = std::min<uint32_t>(seconds_ * 2, 60);
        return current;
    }
    void reset() { seconds_ = 2; }

private:
    uint32_t seconds_ = 2;
};

}  // namespace fridge
