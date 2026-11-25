/* Guardian Bear - sensor and output drivers on ESP-IDF (pure C). */
#include "esp_idf_version.h"
#include "freertos/FreeRTOS.h"
#include "driver/gpio.h"
#include "esp_timer.h"
#include "esp_rom_sys.h"
#include "freertos/task.h"
#include "bear_config.h"
#include "driver/ledc.h"
#include "bear.h"


/* ==================== bear_i2c.c ==================== */
/*
 * I2C bus for ESP-IDF. ESP-IDF 5.2 introduced a new I2C master driver and the
 * old one may not be mixed with it, so we pick the API by IDF version.
 * Source: ESP-IDF Programming Guide, "Inter-Integrated Circuit (I2C)".
 */

#define I2C_FREQ_HZ  100000
#define I2C_TIMEOUT_MS 100

#if ESP_IDF_VERSION >= ESP_IDF_VERSION_VAL(5, 2, 0)
#include "driver/i2c_master.h"
/* ---------------- new driver (IDF >= 5.2) ---------------- */

static i2c_master_bus_handle_t s_bus;
static struct { uint8_t addr; i2c_master_dev_handle_t dev; } s_devs[4];

static i2c_master_dev_handle_t dev_for(uint8_t addr)
{
    for (int i = 0; i < 4; i++) {
        if (s_devs[i].dev && s_devs[i].addr == addr) return s_devs[i].dev;
    }
    for (int i = 0; i < 4; i++) {
        if (!s_devs[i].dev) {
            i2c_device_config_t dc = {
                .dev_addr_length = I2C_ADDR_BIT_LEN_7,
                .device_address = addr,
                .scl_speed_hz = I2C_FREQ_HZ,
            };
            if (i2c_master_bus_add_device(s_bus, &dc, &s_devs[i].dev) != ESP_OK) return NULL;
            s_devs[i].addr = addr;
            return s_devs[i].dev;
        }
    }
    return NULL;
}

esp_err_t i2c_bus_init(int sda, int scl)
{
    i2c_master_bus_config_t bc = {
        .i2c_port = I2C_NUM_0,
        .sda_io_num = sda,
        .scl_io_num = scl,
        .clk_source = I2C_CLK_SRC_DEFAULT,
        .glitch_ignore_cnt = 7,
        .flags.enable_internal_pullup = true,
    };
    return i2c_new_master_bus(&bc, &s_bus);
}

esp_err_t i2c_write_reg(uint8_t addr, uint8_t reg, uint8_t value)
{
    i2c_master_dev_handle_t d = dev_for(addr);
    if (!d) return ESP_FAIL;
    uint8_t b[2] = { reg, value };
    return i2c_master_transmit(d, b, 2, I2C_TIMEOUT_MS);
}

esp_err_t i2c_read_regs(uint8_t addr, uint8_t reg, uint8_t *buf, size_t len)
{
    i2c_master_dev_handle_t d = dev_for(addr);
    if (!d) return ESP_FAIL;
    return i2c_master_transmit_receive(d, &reg, 1, buf, len, I2C_TIMEOUT_MS);
}

#else
/* ---------------- classic driver (IDF 4.4 - 5.1) ---------------- */
#include "driver/i2c.h"

esp_err_t i2c_bus_init(int sda, int scl)
{
    i2c_config_t c = {
        .mode = I2C_MODE_MASTER,
        .sda_io_num = sda,
        .scl_io_num = scl,
        .sda_pullup_en = GPIO_PULLUP_ENABLE,
        .scl_pullup_en = GPIO_PULLUP_ENABLE,
        .master.clk_speed = I2C_FREQ_HZ,
    };
    esp_err_t e = i2c_param_config(I2C_NUM_0, &c);
    if (e != ESP_OK) return e;
    return i2c_driver_install(I2C_NUM_0, I2C_MODE_MASTER, 0, 0, 0);
}

esp_err_t i2c_write_reg(uint8_t addr, uint8_t reg, uint8_t value)
{
    uint8_t b[2] = { reg, value };
    return i2c_master_write_to_device(I2C_NUM_0, addr, b, 2, pdMS_TO_TICKS(I2C_TIMEOUT_MS));
}

esp_err_t i2c_read_regs(uint8_t addr, uint8_t reg, uint8_t *buf, size_t len)
{
    return i2c_master_write_read_device(I2C_NUM_0, addr, &reg, 1, buf, len,
                                        pdMS_TO_TICKS(I2C_TIMEOUT_MS));
}
#endif


/* ==================== dht22.c ==================== */
/* DHT22 bit-banging with ESP-IDF GPIO + microsecond timer.
 * Start: pull low >= 1 ms, release. Sensor answers 80 us low / 80 us high,
 * then 40 bits: 50 us low + (26-28 us high = 0 | 70 us high = 1). */

static int s_pin = -1;
static portMUX_TYPE s_mux = portMUX_INITIALIZER_UNLOCKED;

void dht22_init(int gpio)
{
    s_pin = gpio;
    gpio_reset_pin(gpio);
    gpio_set_direction(gpio, GPIO_MODE_INPUT_OUTPUT_OD);
    gpio_set_pull_mode(gpio, GPIO_PULLUP_ONLY);
    gpio_set_level(gpio, 1);
}

/* Wait while the line is at `level`; return microseconds waited, -1 on timeout. */
static int wait_while(int level, int timeout_us)
{
    int64_t t0 = esp_timer_get_time();
    while (gpio_get_level(s_pin) == level) {
        if (esp_timer_get_time() - t0 > timeout_us) return -1;
    }
    return (int)(esp_timer_get_time() - t0);
}

bool dht22_read(float *temp_c, float *hum_pct)
{
    uint8_t d[5] = { 0 };
    bool ok = true;
    if (s_pin < 0) return false;

    gpio_set_level(s_pin, 0);
    vTaskDelay(pdMS_TO_TICKS(2));            /* start signal >= 1 ms */

    portENTER_CRITICAL(&s_mux);              /* timing critical: ~5 ms */
    gpio_set_level(s_pin, 1);
    esp_rom_delay_us(30);
    if (wait_while(1, 100) < 0 || wait_while(0, 100) < 0 || wait_while(1, 100) < 0) {
        ok = false;
    }
    for (int i = 0; ok && i < 40; i++) {
        if (wait_while(0, 80) < 0) { ok = false; break; }
        int high = wait_while(1, 100);
        if (high < 0) { ok = false; break; }
        d[i / 8] = (uint8_t)((d[i / 8] << 1) | (high > 40 ? 1 : 0));
    }
    portEXIT_CRITICAL(&s_mux);
    gpio_set_level(s_pin, 1);

    return ok && dht22_decode(d, temp_c, hum_pct);
}


/* ==================== mpu6050.c ==================== */
/* MPU6050 driver. Source: InvenSense "MPU-6000/6050 Register Map" rev 4.2
 * (PWR_MGMT_1 = 0x6B, ACCEL_XOUT_H = 0x3B, +-2 g range = 16384 LSB/g). */

#define MPU_ADDR        0x68
#define REG_PWR_MGMT_1  0x6B
#define REG_ACCEL_XOUT  0x3B
#define REG_WHO_AM_I    0x75

bool mpu6050_init(void)
{
    uint8_t who = 0;
    if (i2c_read_regs(MPU_ADDR, REG_WHO_AM_I, &who, 1) != ESP_OK) return false;
    return i2c_write_reg(MPU_ADDR, REG_PWR_MGMT_1, 0x00) == ESP_OK;   /* wake up */
}

bool mpu6050_read_accel(float *ax, float *ay, float *az)
{
    uint8_t b[6];
    if (i2c_read_regs(MPU_ADDR, REG_ACCEL_XOUT, b, 6) != ESP_OK) return false;
    *ax = (int16_t)((b[0] << 8) | b[1]) / 16384.0f;
    *ay = (int16_t)((b[2] << 8) | b[3]) / 16384.0f;
    *az = (int16_t)((b[4] << 8) | b[5]) / 16384.0f;
    return true;
}


/* ==================== bmp180.c ==================== */
/* BMP180 driver: read calibration once, then start/read conversions.
 * Source: Bosch BMP180 datasheet (registers 0xAA..0xBF calib, 0xF4 ctrl,
 * 0xF6 result; 0x2E = temperature, 0x34 = pressure oss 0; 4.5 ms each). */

#define BMP_ADDR   0x77
static bmp180_calib_t s_cal;
static bool s_ok = false;

static int16_t s16(const uint8_t *b) { return (int16_t)((b[0] << 8) | b[1]); }
static uint16_t u16(const uint8_t *b) { return (uint16_t)((b[0] << 8) | b[1]); }

bool bmp180_init(void)
{
    uint8_t id = 0, b[22];
    if (i2c_read_regs(BMP_ADDR, 0xD0, &id, 1) != ESP_OK || id != 0x55) return false;
    if (i2c_read_regs(BMP_ADDR, 0xAA, b, 22) != ESP_OK) return false;
    s_cal.ac1 = s16(b + 0);  s_cal.ac2 = s16(b + 2);  s_cal.ac3 = s16(b + 4);
    s_cal.ac4 = u16(b + 6);  s_cal.ac5 = u16(b + 8);  s_cal.ac6 = u16(b + 10);
    s_cal.b1  = s16(b + 12); s_cal.b2  = s16(b + 14); s_cal.mb  = s16(b + 16);
    s_cal.mc  = s16(b + 18); s_cal.md  = s16(b + 20);
    s_ok = true;
    return true;
}

bool bmp180_read(float *press_hpa, float *temp_c)
{
    uint8_t b[3];
    if (!s_ok) return false;
    if (i2c_write_reg(BMP_ADDR, 0xF4, 0x2E) != ESP_OK) return false;
    vTaskDelay(pdMS_TO_TICKS(6));
    if (i2c_read_regs(BMP_ADDR, 0xF6, b, 2) != ESP_OK) return false;
    int32_t ut = (b[0] << 8) | b[1];

    if (i2c_write_reg(BMP_ADDR, 0xF4, 0x34) != ESP_OK) return false;
    vTaskDelay(pdMS_TO_TICKS(6));
    if (i2c_read_regs(BMP_ADDR, 0xF6, b, 3) != ESP_OK) return false;
    int32_t up = ((b[0] << 16) | (b[1] << 8) | b[2]) >> 8;   /* oss = 0 */

    int32_t b5;
    *temp_c = bmp180_temp_x10(&s_cal, ut, &b5) / 10.0f;
    *press_hpa = bmp180_pressure_pa(&s_cal, up, b5) / 100.0f;
    return true;
}


/* ==================== co_sensor.c ==================== */
/* ADC one-shot read. IDF 5 has the "adc_oneshot" driver, IDF 4.4 the adc1_ API.
 * Source: ESP-IDF Programming Guide, "Analog to Digital Converter (ADC) Oneshot". */

#define CO_FULL_SCALE_PPM 100.0f

#if ESP_IDF_VERSION >= ESP_IDF_VERSION_VAL(5, 0, 0)
#include "esp_adc/adc_oneshot.h"
static adc_oneshot_unit_handle_t s_adc;

bool co_init(void)
{
    adc_oneshot_unit_init_cfg_t u = { .unit_id = ADC_UNIT_1 };
    if (adc_oneshot_new_unit(&u, &s_adc) != ESP_OK) return false;
    adc_oneshot_chan_cfg_t c = { .atten = ADC_ATTEN_DB_11, .bitwidth = ADC_BITWIDTH_12 };
    return adc_oneshot_config_channel(s_adc, (adc_channel_t)PIN_CO_ADC_CH, &c) == ESP_OK;
}

float co_read_ppm(void)
{
    int raw = 0;
    if (adc_oneshot_read(s_adc, (adc_channel_t)PIN_CO_ADC_CH, &raw) != ESP_OK) return -1;
    return raw * CO_FULL_SCALE_PPM / 4095.0f;
}
#else
#include "driver/adc.h"

bool co_init(void)
{
    adc1_config_width(ADC_WIDTH_BIT_12);
    return adc1_config_channel_atten((adc1_channel_t)PIN_CO_ADC_CH, ADC_ATTEN_DB_11) == ESP_OK;
}

float co_read_ppm(void)
{
    return adc1_get_raw((adc1_channel_t)PIN_CO_ADC_CH) * CO_FULL_SCALE_PPM / 4095.0f;
}
#endif


/* ==================== outputs.c ==================== */
/* GPIO for the eyes, LEDC (PWM) for the buzzer tone.
 * Source: ESP-IDF Programming Guide, "GPIO" and "LED Control (LEDC)". */

static const int EYE_PINS[6] = { PIN_EYE_L_R, PIN_EYE_L_G, PIN_EYE_L_B,
                                 PIN_EYE_R_R, PIN_EYE_R_G, PIN_EYE_R_B };

void outputs_init(void)
{
    for (int i = 0; i < 6; i++) {
        gpio_reset_pin(EYE_PINS[i]);
        gpio_set_direction(EYE_PINS[i], GPIO_MODE_OUTPUT);
        gpio_set_level(EYE_PINS[i], 0);
    }
    ledc_timer_config_t t = {
        .speed_mode = LEDC_LOW_SPEED_MODE,
        .duty_resolution = LEDC_TIMER_10_BIT,
        .timer_num = LEDC_TIMER_0,
        .freq_hz = 2000,
        .clk_cfg = LEDC_AUTO_CLK,
    };
    ledc_timer_config(&t);
    ledc_channel_config_t c = {
        .gpio_num = PIN_BUZZER,
        .speed_mode = LEDC_LOW_SPEED_MODE,
        .channel = LEDC_CHANNEL_0,
        .timer_sel = LEDC_TIMER_0,
        .duty = 0,
        .hpoint = 0,
    };
    ledc_channel_config(&c);
}

void eyes_set(bool r, bool g, bool b)
{
    gpio_set_level(PIN_EYE_L_R, r); gpio_set_level(PIN_EYE_L_G, g); gpio_set_level(PIN_EYE_L_B, b);
    gpio_set_level(PIN_EYE_R_R, r); gpio_set_level(PIN_EYE_R_G, g); gpio_set_level(PIN_EYE_R_B, b);
}

void buzzer_set(bool on)
{
    ledc_set_duty(LEDC_LOW_SPEED_MODE, LEDC_CHANNEL_0, on ? 512 : 0);   /* 50 % = tone */
    ledc_update_duty(LEDC_LOW_SPEED_MODE, LEDC_CHANNEL_0);
}
