// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once
#define _GNU_SOURCE
#include <stdint.h>
#include <stdbool.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

// The Flipper parser addresses two adjacent 16-byte blocks as one bit stream.
typedef struct { uint8_t data[32]; } MfClassicBlock;
typedef struct { unsigned year, month, day, hour, minute, second; } DateTime;
typedef struct { char text[2048]; } FuriString;

#define FURI_LOG_D(...) ((void)0)
#define furi_hal_rtc_is_flag_set(x) false
#define furi_string_free free
#define furi_string_get_cstr(s) ((s)->text)
#define furi_string_cat(s,v) furi_string_cat_printf(s, "%s", v)

static inline FuriString *furi_string_alloc(void) {
    FuriString *s = calloc(1, sizeof(*s));
    if(!s) exit(2);
    return s;
}

static inline void furi_string_cat_printf(FuriString *s, const char *fmt, ...)
    __attribute__((format(printf,2,3)));
static inline void furi_string_cat_printf(FuriString *s, const char *fmt, ...) {
    size_t used = strlen(s->text);
    va_list args;
    va_start(args, fmt);
    int n = vsnprintf(s->text + used, sizeof(s->text) - used, fmt, args);
    va_end(args);
    if(n < 0 || (size_t)n >= sizeof(s->text) - used) exit(2);
}

static inline uint64_t bit_lib_get_bits_64(const uint8_t *p, unsigned pos, unsigned n) {
    if(n > 64 || pos > 256 || n > 256 - pos) exit(2);
    uint64_t value = 0;
    for(unsigned i = pos; i < pos + n; ++i)
        value = (value << 1) | ((p[i / 8] >> (7 - i % 8)) & 1);
    return value;
}
#define bit_lib_get_bits_32(p,o,n) ((uint32_t)bit_lib_get_bits_64(p,o,n))
#define bit_lib_get_bits_16(p,o,n) ((uint16_t)bit_lib_get_bits_64(p,o,n))
#define bit_lib_get_bits(p,o,n) ((uint8_t)bit_lib_get_bits_64(p,o,n))

static inline uint32_t datetime_datetime_to_timestamp(DateTime *d) {
    struct tm t = {.tm_year = d->year - 1900, .tm_mon = d->month - 1,
        .tm_mday = d->day, .tm_hour = d->hour, .tm_min = d->minute, .tm_sec = d->second};
    return timegm(&t);
}
static inline void datetime_timestamp_to_datetime(uint32_t value, DateTime *d) {
    time_t stamp = value;
    struct tm t;
    if(!gmtime_r(&stamp, &t)) exit(2);
    *d = (DateTime){t.tm_year + 1900, t.tm_mon + 1, t.tm_mday, t.tm_hour, t.tm_min, t.tm_sec};
}
bool mosgortrans_parse_transport_block(const MfClassicBlock *, FuriString *);
