/* Guardian Bear - pure logic and maths (no hardware calls, host-tested by test_host.c). */
#include "bear_config.h"
#include <math.h>
#include <stdio.h>
#include <string.h>
#include "bear.h"


/* ==================== logic.c ==================== */
const char *logic_check_alert(float co_ppm, float temp_c)
{
    if (co_ppm >= CO_ALERT_PPM) return "co_high";
    if (temp_c >= TEMP_HIGH_C)  return "temp_high";
    if (temp_c <= TEMP_LOW_C)   return "temp_low";
    return "";
}

bool logic_is_motion(float ax, float ay, float az)
{
    float g = sqrtf(ax * ax + ay * ay + az * az);
    return fabsf(g - 1.0f) > MOTION_G_DELTA;
}

const char *logic_mode_name(bear_mode_t m) { return m == MODE_PLAY ? "play" : "babysitter"; }

bool logic_parse_mode(const char *name, bear_mode_t *out)
{
    if (strcmp(name, "play") == 0)       { *out = MODE_PLAY; return true; }
    if (strcmp(name, "babysitter") == 0) { *out = MODE_BABYSITTER; return true; }
    return false;
}

int logic_telemetry_json(char *buf, size_t len, unsigned long seq, float co, float t,
                         float h, float p, bool motion, bear_mode_t m, const char *alert)
{
    int n = snprintf(buf, len,
        "{\"device\":\"bear01\",\"seq\":%lu,\"co_ppm\":%.1f,\"temp_c\":%.1f,"
        "\"hum_pct\":%.1f,\"press_hpa\":%.1f,\"motion\":%d,\"mode\":\"%s\",\"alert\":\"%s\"}",
        seq, co, t, h, p, motion ? 1 : 0, logic_mode_name(m), alert);
    return (n < 0 || (size_t)n >= len) ? -1 : n;
}


/* ==================== json_util.c ==================== */
bool json_get_string(const char *json, const char *key, char *out, size_t out_len)
{
    char pattern[48];
    if (!json || !key || !out || out_len == 0) return false;
    snprintf(pattern, sizeof(pattern), "\"%s\"", key);

    const char *p = strstr(json, pattern);
    if (!p) return false;
    p += strlen(pattern);
    while (*p == ' ' || *p == '\t' || *p == '\r' || *p == '\n') p++;
    if (*p != ':') return false;
    p++;
    while (*p == ' ' || *p == '\t' || *p == '\r' || *p == '\n') p++;
    if (*p != '"') return false;          /* only string values */
    p++;

    size_t i = 0;
    while (*p && *p != '"' && i + 1 < out_len) out[i++] = *p++;
    out[i] = '\0';
    return *p == '"';                      /* false if truncated / unterminated */
}


/* ==================== dht22_decode.c ==================== */
/* DHT22 frame: hum(16 bit, x10) temp(16 bit, x10, bit15 = minus) checksum.
 * Source: Aosong AM2302/DHT22 datasheet. No hardware calls: host-testable. */

bool dht22_decode(const uint8_t d[5], float *temp_c, float *hum_pct)
{
    if ((uint8_t)(d[0] + d[1] + d[2] + d[3]) != d[4]) return false;
    *hum_pct = ((d[0] << 8) | d[1]) / 10.0f;
    float t = (((d[2] & 0x7F) << 8) | d[3]) / 10.0f;
    *temp_c = (d[2] & 0x80) ? -t : t;
    return true;
}


/* ==================== bmp180_math.c ==================== */
/* BMP180 compensation, Bosch BMP180 datasheet BST-BMP180-DS000-09, section 3.5
 * (integer algorithm, oversampling oss = 0). No hardware calls: host-testable. */

int32_t bmp180_temp_x10(const bmp180_calib_t *c, int32_t ut, int32_t *b5_out)
{
    int32_t x1 = ((ut - (int32_t)c->ac6) * (int32_t)c->ac5) >> 15;
    int32_t x2 = ((int32_t)c->mc << 11) / (x1 + c->md);
    int32_t b5 = x1 + x2;
    if (b5_out) *b5_out = b5;
    return (b5 + 8) >> 4;                    /* 0.1 degC */
}

int32_t bmp180_pressure_pa(const bmp180_calib_t *c, int32_t up, int32_t b5)
{
    const int oss = 0;
    int32_t b6 = b5 - 4000;
    int32_t x1 = (c->b2 * ((b6 * b6) >> 12)) >> 11;
    int32_t x2 = (c->ac2 * b6) >> 11;
    int32_t x3 = x1 + x2;
    int32_t b3 = ((((int32_t)c->ac1 * 4 + x3) << oss) + 2) / 4;
    x1 = (c->ac3 * b6) >> 13;
    x2 = (c->b1 * ((b6 * b6) >> 12)) >> 16;
    x3 = ((x1 + x2) + 2) >> 2;
    uint32_t b4 = ((uint32_t)c->ac4 * (uint32_t)(x3 + 32768)) >> 15;
    uint32_t b7 = ((uint32_t)up - b3) * (uint32_t)(50000 >> oss);
    int32_t p = (b7 < 0x80000000u) ? (int32_t)((b7 * 2) / b4) : (int32_t)((b7 / b4) * 2);
    x1 = (p >> 8) * (p >> 8);
    x1 = (x1 * 3038) >> 16;
    x2 = (-7357 * p) >> 16;
    return p + ((x1 + x2 + 3791) >> 4);
}
