/* Simple serial log. printf goes to UART0 = the Wokwi serial monitor.
 * (ESP_LOGx is muted by default in the simulator's build, so we use printf.) */
#ifndef BEAR_LOG_H
#define BEAR_LOG_H
#include <stdio.h>
#define LOG(tag, fmt, ...) printf("[%s] " fmt "\n", tag, ##__VA_ARGS__)
#endif
