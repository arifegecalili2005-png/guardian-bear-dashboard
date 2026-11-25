/*
 * Guardian Bear - Wokwi entry point.
 *
 * ALL program code is pure C in the .c / .h files of this project and uses the
 * ESP-IDF APIs directly (esp_wifi, esp-mqtt, driver/gpio, i2c, adc, ledc).
 * The Wokwi web editor can only build through the Arduino-ESP32 core, which is
 * itself ESP-IDF. This file is just the door: it starts the C program.
 */
#include "bear.h"

void setup() {
  bear_start();          // pure C: bear_main.c
}

void loop() {
  vTaskDelay(1000);      // nothing here, the C task does the work
}
