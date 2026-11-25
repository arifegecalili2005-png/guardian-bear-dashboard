/*
 * Guardian Bear - configuration (pins, limits, cloud). Group 2, THUAS ACS Q2.
 * Pure C. Same values as the real kit firmware where possible.
 */
#ifndef BEAR_CONFIG_H
#define BEAR_CONFIG_H

/* ---------- pins (see diagram.json) ---------- */
#define PIN_I2C_SDA      21      /* MPU6050 + BMP180 (= GY-87) */
#define PIN_I2C_SCL      22
#define PIN_DHT          15      /* DHT22 (simulator stand-in for AHT20) */
#define PIN_CO_ADC_CH    6       /* GPIO34 = ADC1 channel 6 (CO sensor, potentiometer in sim) */
#define PIN_BUZZER       19
#define PIN_EYE_L_R      25
#define PIN_EYE_L_G      26
#define PIN_EYE_L_B      27
#define PIN_EYE_R_R      32
#define PIN_EYE_R_G      33
#define PIN_EYE_R_B      23

/* ---------- limits (demo values, NOT a certified CO alarm) ---------- */
#define CO_ALERT_PPM     35.0f
#define TEMP_HIGH_C      28.0f
#define TEMP_LOW_C       16.0f
#define MOTION_G_DELTA   0.30f   /* |acc| - 1 g above this = motion */

/* ---------- timing ---------- */
#define TELEMETRY_PERIOD_MS  10000   /* + immediately when a new alert starts */

/* ---------- Wi-Fi ---------- */
#define WIFI_SSID        "Wokwi-GUEST"   /* open network of the simulator */
#define WIFI_PASS        ""
#define WIFI_CHANNEL     6               /* Wokwi-GUEST channel: faster connect */

/* ---------- Azure IoT Hub (MQTT over TLS, port 8883) ---------- */
#define IOTHUB_HOST      "guardian-bear-hub.azure-devices.net"
#define DEVICE_ID        "guardian-bear-01"
#define MQTT_URI         "mqtts://" IOTHUB_HOST ":8883"
#define MQTT_USERNAME    IOTHUB_HOST "/" DEVICE_ID "/?api-version=2021-04-12"
/* Device SAS token (valid until 25 Dec 2026). Keep this file private. */
#define MQTT_PASSWORD    "SharedAccessSignature sr=guardian-bear-hub.azure-devices.net%2Fdevices%2Fguardian-bear-01&sig=klX1l8GvXsNxDja5RnEuTu8jRFSVqaWm4KOqfcoJtbE%3D&se=1798189278"

#endif
