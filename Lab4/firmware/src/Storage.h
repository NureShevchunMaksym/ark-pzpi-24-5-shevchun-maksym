#pragma once
// Збереження налаштувань і черги у флешпам'яті.

#include <vector>

#include "RecordQueue.h"
#include "Settings.h"

namespace storage {

bool begin();

fridge::Settings loadSettings();
bool saveSettings(const fridge::Settings& settings);
void eraseSettings();

// Журнал потрібен лише без зв'язку: щохвилинний запис зношував би пам'ять.
bool appendRecord(const fridge::Record& record);
bool saveRecords(const fridge::RecordQueue& queue);
std::vector<fridge::Record> loadRecords();
void clearRecords();

}  // namespace storage
