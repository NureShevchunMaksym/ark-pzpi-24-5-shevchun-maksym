/**
 * @file code-examples-refactoring-methods.c
 * @brief Приклади коду до практичної роботи № 2
 *        «Методи рефакторингу коду програмного забезпечення».
 *
 * Методи: Replace Magic Number with Symbolic Constant, Remove Control Flag,
 * Substitute Algorithm. Для кожного методу наведено код до рефакторингу
 * (функції з суфіксом _before) і після рефакторингу (суфікс _after).
 * Функція main викликає обидві версії на однакових прикладах і показує,
 * що результати збігаються.
 *
 * Збірка та запуск:
 *   gcc -std=c99 -Wall -Wextra code-examples-refactoring-methods.c -o pract2
 *   ./pract2
 */
#include <ctype.h>
#include <stddef.h>
#include <stdio.h>
#include <time.h>

#ifdef _WIN32
#include <windows.h>
#endif

/* ======================================================================
 * 1 ДО РЕФАКТОРИНГУ — Replace Magic Number with Symbolic Constant
 * ====================================================================== */

double sensor_to_celsius_before(int raw)
{
    double volts = raw * 3.3 / 4095;
    double t = (volts - 0.5) * 100;
    if (t < -40 || t > 125)
        return -273.15;
    return t;
}

int sensor_is_valid_before(int raw)
{
    return raw >= 0 && raw <= 4095;
}

/* ======================================================================
 * 1 ПІСЛЯ РЕФАКТОРИНГУ — Replace Magic Number with Symbolic Constant
 * ====================================================================== */

#define ADC_MAX         4095    /* найбільше значення 12-бітного АЦП */
#define ADC_VREF_V      3.3     /* опорна напруга АЦП, В */
#define TMP36_OFFSET_V  0.5     /* напруга датчика при 0 °C, В */
#define TMP36_C_PER_V   100.0   /* 10 мВ на 1 °C */
#define TEMP_MIN_C      (-40.0) /* робочий діапазон датчика, °C */
#define TEMP_MAX_C      125.0
#define TEMP_INVALID_C  (-273.15) /* ознака помилки */

double sensor_to_celsius_after(int raw)
{
    double volts = raw * ADC_VREF_V / ADC_MAX;
    double t = (volts - TMP36_OFFSET_V) * TMP36_C_PER_V;
    if (t < TEMP_MIN_C || t > TEMP_MAX_C)
        return TEMP_INVALID_C;
    return t;
}

int sensor_is_valid_after(int raw)
{
    return raw >= 0 && raw <= ADC_MAX;
}

/* ======================================================================
 * 2 ДО РЕФАКТОРИНГУ — Remove Control Flag
 * ====================================================================== */

int is_identifier_before(const char *s)
{
    int valid = 1;
    int i;
    if (!(isalpha((unsigned char)s[0]) || s[0] == '_'))
        valid = 0;
    i = 1;
    while (valid && s[i] != '\0') {
        if (!(isalnum((unsigned char)s[i]) || s[i] == '_'))
            valid = 0;
        else
            i++;
    }
    return valid;
}

/* ======================================================================
 * 2 ПІСЛЯ РЕФАКТОРИНГУ — Remove Control Flag
 * ====================================================================== */

int is_identifier_after(const char *s)
{
    if (!(isalpha((unsigned char)s[0]) || s[0] == '_'))
        return 0;
    for (size_t i = 1; s[i] != '\0'; i++) {
        if (!(isalnum((unsigned char)s[i]) || s[i] == '_'))
            return 0;
    }
    return 1;
}

/* ======================================================================
 * 3 ДО РЕФАКТОРИНГУ — Substitute Algorithm
 * ====================================================================== */

int gcd_before(int a, int b)
{
    int result = 1;
    int min = a < b ? a : b;
    for (int d = 2; d <= min; d++) {
        if (a % d == 0 && b % d == 0)
            result = d;
    }
    return result;
}

/* ======================================================================
 * 3 ПІСЛЯ РЕФАКТОРИНГУ — Substitute Algorithm
 * ====================================================================== */

/* Найбільший спільний дільник (алгоритм Евкліда), a > 0, b > 0. */
int gcd_after(int a, int b)
{
    while (b != 0) {
        int r = a % b;
        a = b;
        b = r;
    }
    return a;
}

/* ======================================================================
 * ДЕМОНСТРАЦІЯ: обидві версії на однакових прикладах
 * ====================================================================== */

static const char *same(int equal)
{
    return equal ? "однаково" : "РІЗНИЦЯ!";
}

static void demo_sensor(void)
{
    const int raws[] = {0, 700, 2000, 4095, 4096};
    const size_t n = sizeof raws / sizeof raws[0];

    puts("1. Replace Magic Number with Symbolic Constant");
    puts("   raw   | температура до | температура після | АЦП до / після");
    for (size_t i = 0; i < n; i++) {
        int raw = raws[i];
        double t_before = sensor_to_celsius_before(raw);
        double t_after = sensor_to_celsius_after(raw);
        int v_before = sensor_is_valid_before(raw);
        int v_after = sensor_is_valid_after(raw);
        printf("   %5d | %14.2f | %17.2f | %d / %d   %s\n", raw, t_before, t_after,
               v_before, v_after, same(t_before == t_after && v_before == v_after));
    }
    puts("   (-273.15 означає, що температура поза робочим діапазоном датчика)\n");
}

static void demo_identifier(void)
{
    const char *words[] = {"max_value", "_tmp42", "1abc", "x-y", ""};
    const size_t n = sizeof words / sizeof words[0];

    puts("2. Remove Control Flag (1 - ідентифікатор, 0 - ні)");
    for (size_t i = 0; i < n; i++) {
        int before = is_identifier_before(words[i]);
        int after = is_identifier_after(words[i]);
        char quoted[32];
        snprintf(quoted, sizeof quoted, "\"%s\"", words[i]);
        printf("   %-12s  до: %d  після: %d   %s\n", quoted, before, after,
               same(before == after));
    }
    puts("");
}

static void demo_gcd(void)
{
    const int pairs[][2] = {{12, 18}, {100, 75}, {17, 5}};
    const size_t n = sizeof pairs / sizeof pairs[0];

    puts("3. Substitute Algorithm (найбільший спільний дільник)");
    for (size_t i = 0; i < n; i++) {
        int a = pairs[i][0], b = pairs[i][1];
        int before = gcd_before(a, b);
        int after = gcd_after(a, b);
        char call[32];
        snprintf(call, sizeof call, "gcd(%d, %d)", a, b);
        printf("   %-13s  до: %-2d  після: %-2d   %s\n", call, before, after,
               same(before == after));
    }

    puts("   Великі числа 1000000007 і 998244353, рахуємо час...");
    clock_t start = clock();
    int before = gcd_before(1000000007, 998244353);
    double t_before = (double)(clock() - start) / CLOCKS_PER_SEC;

    start = clock();
    int after = gcd_after(1000000007, 998244353);
    double t_after = (double)(clock() - start) / CLOCKS_PER_SEC;

    printf("   до:    %d, час %.3f с\n", before, t_before);
    printf("   після: %d, час %.3f с   %s\n\n", after, t_after, same(before == after));
}

int main(void)
{
#ifdef _WIN32
    SetConsoleOutputCP(CP_UTF8); /* щоб у консолі Windows була кирилиця */
#endif
    demo_sensor();
    demo_identifier();
    demo_gcd();
    return 0;
}
