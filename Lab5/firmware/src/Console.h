#pragma once
// Налаштування пристрою командами послідовного порту.

#include <Arduino.h>

#include "Hardware.h"
#include "Uploader.h"

class Console {
public:
    Console(fridge::Settings& settings, fridge::Monitor& monitor, Sensors& sensors,
            Uploader& uploader)
        : settings_(settings), monitor_(monitor), sensors_(sensors), uploader_(uploader) {}

    void poll();

private:
    void type(char symbol);
    void erase();
    bool isSecret() const;
    void execute(const String& line);
    void help() const;
    void show() const;
    void status();
    void set(const String& arguments);
    void tare();
    void calibrateWeight(const String& argument);
    void calibrateTemperature(const String& argument);
    void setWifi(const String& argument);
    void reset();
    void change(const std::string& key, const std::string& value);

    fridge::Settings& settings_;
    fridge::Monitor& monitor_;
    Sensors& sensors_;
    Uploader& uploader_;
    String line_;
    bool inEscape_ = false;
};
