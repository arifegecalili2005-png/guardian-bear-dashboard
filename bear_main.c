/*
 * Guardian Bear - main program (pure C, ESP-IDF APIs). Group 2, THUAS ACS Q2.
 *
 * Every second: read sensors, decide alarm, drive eyes + buzzer.
 * Every 10 s (and at once when a new alert starts): telemetry to Azure IoT Hub.
 * Cloud -> bear: mode via device twin, direct methods identify / getStatus / setMode.
 *
 * Babysitter mode: alarm = red blinking eyes + buzzer, otherwise soft blue night light.
 * Play mode      : eyes change colour on motion, NO buzzer (the phone warns the parents).
 */
#include <stdio.h>
#include <string.h>
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "esp_timer.h"
#include "bear_config.h"
#include "bear.h"
#include "bear_log.h"

static const char *TAG = "bear";

static volatile bear_mode_t s_mode = MODE_BABYSITTER;   /* safe default */
static volatile bool s_identify = false;
static volatile bool s_report_mode = false;
static float s_co, s_temp = 21.0f, s_hum = 45.0f, s_press;

/* colours for play mode: red, yellow, green, cyan, blue, purple */
static const bool PLAY_COLORS[6][3] = {
    {1,0,0}, {1,1,0}, {0,1,0}, {0,1,1}, {0,0,1}, {1,0,1} };

/* ---------- cloud callbacks (run in the MQTT task) ---------- */
static void on_desired(const char *json)
{
    char m[16];
    bear_mode_t nm;
    if (json_get_string(json, "mode", m, sizeof(m)) && logic_parse_mode(m, &nm)) {
        s_mode = nm;
        LOG(TAG, "mode -> %s (from cloud)", logic_mode_name(nm));
    }
    s_report_mode = true;            /* always confirm what we run now */
}

static int on_method(const char *name, const char *payload, char *resp, size_t len)
{
    if (strcmp(name, "identify") == 0) {
        s_identify = true;
        snprintf(resp, len, "{\"result\":\"blinking\"}");
        return 200;
    }
    if (strcmp(name, "getStatus") == 0) {
        snprintf(resp, len,
                 "{\"mode\":\"%s\",\"co_ppm\":%.1f,\"temp_c\":%.1f,\"hum_pct\":%.1f,"
                 "\"press_hpa\":%.1f,\"uptime_s\":%lu}",
                 logic_mode_name(s_mode), s_co, s_temp, s_hum, s_press,
                 (unsigned long)(esp_timer_get_time() / 1000000));
        return 200;
    }
    if (strcmp(name, "setMode") == 0) {
        on_desired(payload);
        snprintf(resp, len, "{\"mode\":\"%s\"}", logic_mode_name(s_mode));
        return 200;
    }
    snprintf(resp, len, "{\"error\":\"unknown method\"}");
    return 404;
}

/* ---------- main task ---------- */
static void bear_task(void *arg)
{
    LOG(TAG, "Guardian Bear starting (pure C / ESP-IDF)");
    outputs_init();
    eyes_set(0, 0, 1);
    dht22_init(PIN_DHT);
    bool co_ok  = co_init();
    bool i2c_ok = i2c_bus_init(PIN_I2C_SDA, PIN_I2C_SCL) == ESP_OK;
    bool imu_ok = i2c_ok && mpu6050_init();
    bool bmp_ok = i2c_ok && bmp180_init();
    LOG("boot", "mpu6050=%d bmp180=%d dht22=1 co_adc=%d", imu_ok, bmp_ok, co_ok);

    wifi_start_and_wait();
    cloud_start(on_desired, on_method);

    unsigned long seq = 0, tick = 0;
    int64_t last_send = -TELEMETRY_PERIOD_MS * 1000LL;
    char last_alert[16] = "";
    int color = 0;
    bool blink = false;

    for (;;) {
        /* --- sensors --- */
        s_co = co_read_ppm();
        if (tick % 2 == 0) {                         /* DHT22: max every 2 s */
            float t, h;
            if (dht22_read(&t, &h)) { s_temp = t; s_hum = h; }
        }
        if (bmp_ok && tick % 5 == 0) {
            float p, bt;
            if (bmp180_read(&p, &bt)) s_press = p;
        }
        bool motion = false;
        if (imu_ok) {
            float ax, ay, az;
            if (mpu6050_read_accel(&ax, &ay, &az)) motion = logic_is_motion(ax, ay, az);
        }

        /* --- decide + outputs --- */
        const char *alert = logic_check_alert(s_co, s_temp);
        bool alarm = alert[0] != '\0';
        blink = !blink;

        if (s_identify) {
            s_identify = false;
            for (int i = 0; i < 5; i++) {
                eyes_set(1, 1, 1); vTaskDelay(pdMS_TO_TICKS(150));
                eyes_set(0, 0, 0); vTaskDelay(pdMS_TO_TICKS(150));
            }
        }
        if (s_mode == MODE_BABYSITTER) {
            if (alarm) { eyes_set(blink, 0, 0); buzzer_set(blink); }
            else       { eyes_set(0, 0, 1);     buzzer_set(false); }   /* night light */
        } else {
            buzzer_set(false);                   /* never scare the child in play mode */
            if (motion) color = (color + 1) % 6;
            eyes_set(PLAY_COLORS[color][0], PLAY_COLORS[color][1], PLAY_COLORS[color][2]);
        }

        /* --- cloud --- */
        if (s_report_mode && cloud_is_connected()) {
            char rep[40];
            snprintf(rep, sizeof(rep), "{\"mode\":\"%s\"}", logic_mode_name(s_mode));
            if (cloud_report_properties(rep) >= 0) {
                s_report_mode = false;
                LOG(TAG, "reported mode=%s to device twin", logic_mode_name(s_mode));
            }
        }
        bool new_alert = alarm && strcmp(alert, last_alert) != 0;
        int64_t now = esp_timer_get_time();
        if (cloud_is_connected() &&
            (now - last_send >= TELEMETRY_PERIOD_MS * 1000LL || new_alert)) {
            char json[300];
            if (logic_telemetry_json(json, sizeof(json), seq, s_co, s_temp, s_hum, s_press,
                                     motion, s_mode, alert) > 0) {
                int id = cloud_send_telemetry(json, alert);
                LOG("cloud", "%s %s", id >= 0 ? "sent" : "NOT sent", json);
                seq++;
                last_send = now;
            }
        }
        strncpy(last_alert, alert, sizeof(last_alert) - 1);

        tick++;
        vTaskDelay(pdMS_TO_TICKS(1000));
    }
}

void bear_start(void)   /* called from sketch.ino */
{
    xTaskCreate(bear_task, "bear", 8192, NULL, 5, NULL);
}
