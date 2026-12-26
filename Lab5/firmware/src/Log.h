#pragma once
// Повідомлення послідовного порту. Рядок друкується цілим, тому повідомлення
// двох задач не змішуються.

void logLine(const char* format, ...) __attribute__((format(printf, 1, 2)));
