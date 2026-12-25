#include "Log.h"

#include <Arduino.h>

#include <cstdarg>

void logLine(const char* format, ...) {
    char text[320];
    va_list arguments;
    va_start(arguments, format);
    vsnprintf(text, sizeof text, format, arguments);
    va_end(arguments);
    Serial.println(text);
}
