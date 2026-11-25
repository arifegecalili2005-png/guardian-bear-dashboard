/*
 * Guardian Bear - all module interfaces (pure C). Group 2, THUAS ACS Q2.
 *   bear_logic.c   : decisions, JSON, sensor maths (no hardware, host-tested)
 *   bear_sensors.c : I2C bus, DHT22, MPU6050, BMP180, CO (ADC), eyes, buzzer
 *   bear_net.c     : Wi-Fi + Azure IoT Hub MQTT/TLS
 *   bear_main.c    : the program
 */
#ifndef BEAR_H
#define BEAR_H
#include <stdbool.h>
#include <stdint.h>
#include <stddef.h>
#include "esp_err.h"

#ifdef __cplusplus
extern "C" {
#endif
/* starts the Guardian Bear program (bear_main.c) */
void bear_start(void);

/* ======== logic ======== */
/* Decision logic without any hardware calls (host-tested in test_host.c). */

typedef enum { MODE_BABYSITTER = 0, MODE_PLAY = 1 } bear_mode_t;

/* "" when all is fine, else "co_high", "temp_high" or "temp_low" (CO first). */
const char *logic_check_alert(float co_ppm, float temp_c);
bool        logic_is_motion(float ax, float ay, float az);
const char *logic_mode_name(bear_mode_t m);
bool        logic_parse_mode(const char *name, bear_mode_t *out);
/* Build the telemetry JSON. Returns length or -1 if the buffer is too small. */
int logic_telemetry_json(char *buf, size_t len, unsigned long seq, float co, float t,
                         float h, float p, bool motion, bear_mode_t m, const char *alert);

/* ======== json_util ======== */
/* Tiny helper: find "key":"value" in a null-terminated JSON text and copy the
 * string value into out. Good enough for our small, known messages; not a
 * full JSON parser. Returns true if found. */
bool json_get_string(const char *json, const char *key, char *out, size_t out_len);

/* ======== bear_i2c ======== */
/* Shared I2C bus (MPU6050 0x68 and BMP180 0x77 sit on the same two wires). */
esp_err_t i2c_bus_init(int sda, int scl);
esp_err_t i2c_write_reg(uint8_t addr, uint8_t reg, uint8_t value);
esp_err_t i2c_read_regs(uint8_t addr, uint8_t reg, uint8_t *buf, size_t len);

/* ======== dht22 ======== */
/* DHT22 temperature + humidity, one-wire protocol on one GPIO.
 * In the simulator it stands in for the AHT20 of the kit (no AHT20 in Wokwi). */
void dht22_init(int gpio);
/* Read at most every 2 s (sensor limit). Returns false on timeout/checksum. */
bool dht22_read(float *temp_c, float *hum_pct);
/* Pure decode of the 5 data bytes; host-tested. */
bool dht22_decode(const uint8_t d[5], float *temp_c, float *hum_pct);

/* ======== mpu6050 ======== */
/* MPU6050 accelerometer/gyro (on the GY-87 board), I2C address 0x68. */
bool mpu6050_init(void);
/* Acceleration in g (1 g = 9.81 m/s2). Returns false on I2C error. */
bool mpu6050_read_accel(float *ax, float *ay, float *az);

/* ======== bmp180 ======== */
/* BMP180 air pressure + temperature (on the GY-87 board), I2C address 0x77. */

typedef struct {
    int16_t ac1, ac2, ac3; uint16_t ac4, ac5, ac6;
    int16_t b1, b2, mb, mc, md;
} bmp180_calib_t;

bool bmp180_init(void);
/* Pressure in hPa and temperature in degC. Returns false on I2C error. */
bool bmp180_read(float *press_hpa, float *temp_c);

/* Pure math from the datasheet (oss = 0); host-tested in test_host.c */
int32_t bmp180_temp_x10(const bmp180_calib_t *c, int32_t ut, int32_t *b5_out);
int32_t bmp180_pressure_pa(const bmp180_calib_t *c, int32_t up, int32_t b5);

/* ======== co_sensor ======== */
/* CO sensor on GPIO34 (ADC1 channel 6). In the simulator a potentiometer:
 * 0..3.3 V is mapped to 0..100 ppm. On the kit: MiCS analog output. */
bool  co_init(void);
float co_read_ppm(void);

/* ======== outputs ======== */
/* Outputs: two RGB eyes (on/off per colour) and the buzzer (2 kHz tone). */
void outputs_init(void);
void eyes_set(bool r, bool g, bool b);
void buzzer_set(bool on);

/* ======== bear_wifi ======== */
void wifi_start_and_wait(void);   /* blocks until we have an IP address */
bool wifi_is_connected(void);

/* ======== bear_cloud ======== */
/*
 * Azure IoT Hub over MQTT/TLS (same interface as the kit firmware cloud.h).
 *   device -> cloud : telemetry               devices/{id}/messages/events/
 *   cloud -> device : desired properties      $iothub/twin/PATCH/properties/desired/
 *                     direct methods          $iothub/methods/POST/{name}/
 *                     cloud-to-device message devices/{id}/messages/devicebound/
 *   device -> cloud : reported properties     $iothub/twin/PATCH/properties/reported/
 */

/* Called with JSON that may contain "mode" (twin desired part or a C2D message). */
typedef void (*cloud_desired_cb_t)(const char *json);
/* Direct method: write a JSON answer into resp, return 200 / 400 / 404. */
typedef int (*cloud_method_cb_t)(const char *name, const char *payload,
                                 char *resp, size_t resp_len);

void cloud_start(cloud_desired_cb_t on_desired, cloud_method_cb_t on_method);
bool cloud_is_connected(void);
int  cloud_send_telemetry(const char *json, const char *alert);   /* alert may be "" */
int  cloud_report_properties(const char *json);
#ifdef __cplusplus
}
#endif
#endif
