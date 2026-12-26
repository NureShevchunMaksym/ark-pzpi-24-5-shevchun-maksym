#include "Console.h"

#include "Log.h"

#include "Storage.h"

namespace {

constexpr size_t kMaxLine = 200;

// Відокремлює перше слово; решта рядка може містити пробіли.
String takeWord(String& text) {
    text.trim();
    const int space = text.indexOf(' ');
    const String word = space < 0 ? text : text.substring(0, space);
    text = space < 0 ? "" : text.substring(space + 1);
    text.trim();
    return word;
}

}  // namespace

void Console::poll() {
    while (Serial.available()) {
        const char symbol = Serial.read();
        // Термінал додає до вставленого тексту керівні послідовності ESC[200~.
        if (symbol == '\x1b' || inEscape_) {
            inEscape_ = symbol != '~' && !isalpha(symbol);
        } else if (symbol == '\n' || symbol == '\r') {
            if (line_.length()) Serial.println();
            line_.trim();
            if (line_.length()) execute(line_);
            line_ = "";
        } else if (symbol == '\b' || symbol == '\x7f') {
            erase();
        } else if (line_.length() < kMaxLine) {
            type(symbol);
        }
    }
}

// Показує введений символ; ключ і пароль замінюються зірочками.
void Console::type(char symbol) {
    Serial.write(isSecret() ? '*' : symbol);
    line_ += symbol;
}

void Console::erase() {
    if (!line_.length()) return;
    line_.remove(line_.length() - 1);
    Serial.print("\b \b");
}

bool Console::isSecret() const {
    for (const auto& item : fridge::kSettings) {
        if (item.secret && line_.startsWith(String("set ") + item.key + " ")) return true;
    }
    return false;
}

void Console::execute(const String& line) {
    String arguments = line;
    const String command = takeWord(arguments);
    if (command == "help") help();
    else if (command == "show") show();
    else if (command == "status") status();
    else if (command == "set") set(arguments);
    else if (command == "tare") tare();
    else if (command == "calibrate") calibrateWeight(arguments);
    else if (command == "temp") calibrateTemperature(arguments);
    else if (command == "wifi") setWifi(arguments);
    else if (command == "restart") ESP.restart();
    else if (command == "reset") reset();
    else logLine("Невідома команда. Список команд: help");
}

void Console::help() const {
    logLine("  show                 усі налаштування");
    logLine("  set <назва> <знач.>  змінити налаштування");
    logLine("  status               стан пристрою");
    logLine("  tare                 запам'ятати порожню полицю");
    logLine("  calibrate <грами>    калібрувати вагу за еталоном на полиці");
    logLine("  temp <°C>            калібрувати температуру за термометром");
    logLine("  wifi on|off          увімкнути або вимкнути мережу");
    logLine("  restart              перезапустити пристрій");
    logLine("  reset                повернути початкові налаштування");
}

void Console::show() const {
    for (const auto& item : fridge::kSettings) {
        std::string value = fridge::readSetting(settings_, item.key);
        if (value.empty()) value = "(не задано)";
        else if (item.secret) value = "********";
        logLine("  %-15s = %s  (%s)", item.key, value.c_str(), item.description);
    }
}

void Console::status() {
    const fridge::State& state = monitor_.state();
    logLine("  температура: %.1f °C%s", state.temperature,
                  state.sensorOk ? "" : " (датчик не відповідає)");
    logLine("  вага: %s, код АЦП %.0f",
            state.weight ? (std::to_string(lroundf(*state.weight)) + " г").c_str()
                         : "невідома",
            state.scaleCode);
    logLine("  перегрівання: %.2f °C·год", state.heatExposure);
    if (state.minutesToLimit) {
        logLine("  прогноз: межу буде досягнуто через %.0f хв",
                      *state.minutesToLimit);
    }
    logLine("  сервер: %s, у черзі %u, втрачено %u",
                  uploader_.online() ? "на зв'язку" : "немає зв'язку",
                  uploader_.queued(), uploader_.lost());
    logLine("  вільна пам'ять: %u байтів", ESP.getFreeHeap());
}

void Console::set(const String& arguments) {
    String value = arguments;
    const String key = takeWord(value);
    change(key.c_str(), value.c_str());
}

// Єдине місце, де налаштування змінюються, зберігаються й застосовуються.
void Console::change(const std::string& key, const std::string& value) {
    const std::string error = fridge::applySetting(settings_, key, value);
    if (!error.empty()) {
        logLine("Помилка, %s: %s", key.c_str(), error.c_str());
        return;
    }
    monitor_.configure(settings_);
    uploader_.configure(settings_.network);
    logLine(storage::saveSettings(settings_)
                      ? "Збережено: %s"
                      : "Застосовано, але не збережено в пам'яті: %s",
                  key.c_str());
}

void Console::tare() {
    const auto raw = sensors_.averageScale();
    if (!raw) {
        logLine("Датчик ваги не відповідає");
        return;
    }
    change("weight_zero", std::to_string(*raw));
}

void Console::calibrateWeight(const String& argument) {
    const auto raw = sensors_.averageScale();
    if (!raw) {
        logLine("Датчик ваги не відповідає");
        return;
    }
    const auto scale = settings_.weight.scaleFor(*raw, argument.toFloat());
    if (!scale) {
        logLine("Спочатку виконайте tare, покладіть еталон і вкажіть його вагу");
        return;
    }
    change("weight_scale", std::to_string(*scale));
}

void Console::calibrateTemperature(const String& argument) {
    const auto climate = sensors_.readClimate();
    if (!climate || argument.isEmpty()) {
        logLine("Вкажіть температуру за термометром, датчик має працювати");
        return;
    }
    change("temp_offset", std::to_string(argument.toFloat() - climate->temperature));
}

void Console::setWifi(const String& argument) {
    if (argument != "on" && argument != "off") {
        logLine("Використання: wifi on або wifi off");
        return;
    }
    uploader_.setEnabled(argument == "on");
    logLine("Мережу %s", argument == "on" ? "увімкнено" : "вимкнено");
}

void Console::reset() {
    storage::eraseSettings();
    logLine("Початкові налаштування відновлено, перезапуск");
    ESP.restart();
}
