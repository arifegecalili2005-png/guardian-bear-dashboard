/* Guardian Bear - networking: Wi-Fi + Azure IoT Hub over MQTT/TLS (pure C, ESP-IDF). */
#include <string.h>
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "freertos/event_groups.h"
#include "esp_event.h"
#include "esp_netif.h"
#include "esp_wifi.h"
#include "nvs_flash.h"
#include "bear_config.h"
#include "bear_log.h"
#include <stdio.h>
#include <stdlib.h>
#include "esp_idf_version.h"
#include "mqtt_client.h"
#include "bear_azure_ca.h"
#include "bear.h"

/* ==================== Wi-Fi ==================== */
/* Wi-Fi station mode. Based on ESP-IDF example wifi/getting_started/station
 * (Espressif, Apache-2.0). Same code as the kit firmware, plus: open network
 * allowed (Wokwi-GUEST) and "already initialised" is not an error. */

static const char *TAG_WIFI = "wifi";
#define WIFI_CONNECTED_BIT BIT0
static EventGroupHandle_t s_events;

static void handler(void *arg, esp_event_base_t base, int32_t id, void *data)
{
    if (base == WIFI_EVENT && id == WIFI_EVENT_STA_START) {
        esp_wifi_connect();
    } else if (base == WIFI_EVENT && id == WIFI_EVENT_STA_DISCONNECTED) {
        xEventGroupClearBits(s_events, WIFI_CONNECTED_BIT);
        LOG(TAG_WIFI, "lost, reconnecting...");
        esp_wifi_connect();
    } else if (base == IP_EVENT && id == IP_EVENT_STA_GOT_IP) {
        ip_event_got_ip_t *ev = (ip_event_got_ip_t *)data;
        LOG(TAG_WIFI, "connected, IP " IPSTR, IP2STR(&ev->ip_info.ip));
        xEventGroupSetBits(s_events, WIFI_CONNECTED_BIT);
    }
}

/* ESP_ERR_INVALID_STATE = "was already done": fine for us. */
static void ok_or_done(esp_err_t e, const char *what)
{
    if (e != ESP_OK && e != ESP_ERR_INVALID_STATE) LOG(TAG_WIFI, "%s failed: 0x%x", what, e);
}

void wifi_start_and_wait(void)
{
    s_events = xEventGroupCreate();
    esp_err_t e = nvs_flash_init();
    if (e == ESP_ERR_NVS_NO_FREE_PAGES || e == ESP_ERR_NVS_NEW_VERSION_FOUND) {
        nvs_flash_erase();
        e = nvs_flash_init();
    }
    ok_or_done(e, "nvs");
    ok_or_done(esp_netif_init(), "netif");
    ok_or_done(esp_event_loop_create_default(), "event loop");
    esp_netif_create_default_wifi_sta();

    wifi_init_config_t cfg = WIFI_INIT_CONFIG_DEFAULT();
    ok_or_done(esp_wifi_init(&cfg), "wifi init");
    esp_event_handler_register(WIFI_EVENT, ESP_EVENT_ANY_ID, &handler, NULL);
    esp_event_handler_register(IP_EVENT, IP_EVENT_STA_GOT_IP, &handler, NULL);

    wifi_config_t wc;
    memset(&wc, 0, sizeof(wc));
    strncpy((char *)wc.sta.ssid, WIFI_SSID, sizeof(wc.sta.ssid));
    strncpy((char *)wc.sta.password, WIFI_PASS, sizeof(wc.sta.password));
    wc.sta.channel = WIFI_CHANNEL;
    /* Open network in the simulator, WPA2 at home / school. */
    wc.sta.threshold.authmode = (WIFI_PASS[0] == '\0') ? WIFI_AUTH_OPEN : WIFI_AUTH_WPA2_PSK;

    esp_wifi_set_mode(WIFI_MODE_STA);
    esp_wifi_set_config(WIFI_IF_STA, &wc);
    ok_or_done(esp_wifi_start(), "wifi start");
    LOG(TAG_WIFI, "connecting to \"%s\"...", WIFI_SSID);

    xEventGroupWaitBits(s_events, WIFI_CONNECTED_BIT, pdFALSE, pdTRUE, portMAX_DELAY);
}

bool wifi_is_connected(void)
{
    return s_events && (xEventGroupGetBits(s_events) & WIFI_CONNECTED_BIT);
}

/* ==================== Azure IoT Hub ==================== */
/*
 * Azure IoT Hub MQTT client (pure C, ESP-MQTT), ported from the kit firmware
 * (guardian-bear-cloud/src/cloud.c). Differences: works with ESP-IDF 4.4 and 5.x
 * config layouts, checks the server with the Azure root CA in bear_azure_ca.h,
 * and also accepts plain cloud-to-device messages.
 * Sources: ESP-IDF example protocols/mqtt/ssl (Espressif, Apache-2.0);
 * Microsoft Learn "Communicate with an IoT hub using the MQTT protocol".
 */

static const char *TAG_CLOUD = "cloud";

static esp_mqtt_client_handle_t s_client;
static volatile bool s_connected = false;
static cloud_desired_cb_t s_on_desired;
static cloud_method_cb_t  s_on_method;
static unsigned s_rid = 100;

#define TOPIC_TELEMETRY "devices/" DEVICE_ID "/messages/events/"
#define TOPIC_C2D       "devices/" DEVICE_ID "/messages/devicebound/"
#define TWIN_GET_RID    "1"

static void copy_field(char *dst, size_t dst_len, const char *src, int len)
{
    size_t n = (len < 0) ? 0 : (size_t)len;
    if (n >= dst_len) n = dst_len - 1;
    memcpy(dst, src, n);
    dst[n] = '\0';
}

static void handle_incoming(const char *topic, const char *payload)
{
    /* 1) whole twin, answer to our GET:  $iothub/twin/res/200/?$rid=1 */
    if (strncmp(topic, "$iothub/twin/res/", 17) == 0) {
        int status = atoi(topic + 17);
        if (strstr(topic, "$rid=" TWIN_GET_RID) && status == 200) {
            const char *desired = strstr(payload, "\"desired\"");
            if (s_on_desired) s_on_desired(desired ? desired : "{}");
        } else if (status >= 300) {
            LOG(TAG_CLOUD, "twin request failed, status=%d", status);
        }
        return;
    }
    /* 2) desired property changed (dashboard button) */
    if (strncmp(topic, "$iothub/twin/PATCH/properties/desired/", 38) == 0) {
        if (s_on_desired) s_on_desired(payload);
        return;
    }
    /* 3) direct method: $iothub/methods/POST/{name}/?$rid={rid} */
    if (strncmp(topic, "$iothub/methods/POST/", 21) == 0) {
        char name[32];
        const char *start = topic + 21;
        const char *slash = strchr(start, '/');
        const char *rid   = strstr(topic, "$rid=");
        if (!slash || !rid) return;
        copy_field(name, sizeof(name), start, (int)(slash - start));
        char resp[256] = "{}";
        int status = s_on_method ? s_on_method(name, payload, resp, sizeof(resp)) : 404;
        char res_topic[96];
        snprintf(res_topic, sizeof(res_topic), "$iothub/methods/res/%d/?$rid=%s", status, rid + 5);
        esp_mqtt_client_publish(s_client, res_topic, resp, 0, 0, 0);
        LOG(TAG_CLOUD, "method '%s' -> %d %s", name, status, resp);
        return;
    }
    /* 4) plain cloud-to-device message, e.g. {"mode":"play"} from IoT Explorer */
    if (strncmp(topic, TOPIC_C2D, strlen(TOPIC_C2D)) == 0) {
        if (strstr(payload, "identify") && s_on_method) {
            char resp[64];
            s_on_method("identify", payload, resp, sizeof(resp));
        } else if (s_on_desired) {
            s_on_desired(payload);
        }
    }
}

static void mqtt_event_handler(void *arg, esp_event_base_t base, int32_t id, void *data)
{
    esp_mqtt_event_handle_t ev = (esp_mqtt_event_handle_t)data;
    switch ((esp_mqtt_event_id_t)id) {
    case MQTT_EVENT_CONNECTED:
        s_connected = true;
        LOG(TAG_CLOUD, "MQTT connected to Azure IoT Hub (TLS, server certificate verified)");
        esp_mqtt_client_subscribe(s_client, "$iothub/methods/POST/#", 0);
        esp_mqtt_client_subscribe(s_client, "$iothub/twin/res/#", 0);
        esp_mqtt_client_subscribe(s_client, "$iothub/twin/PATCH/properties/desired/#", 0);
        esp_mqtt_client_subscribe(s_client, TOPIC_C2D "#", 1);
        /* start in the mode the parents chose, even if changed while offline */
        esp_mqtt_client_publish(s_client, "$iothub/twin/GET/?$rid=" TWIN_GET_RID, "", 0, 0, 0);
        break;
    case MQTT_EVENT_DISCONNECTED:
        s_connected = false;
        LOG(TAG_CLOUD, "MQTT disconnected (retrying by itself)");
        break;
    case MQTT_EVENT_DATA: {
        if (ev->current_data_offset != 0 || ev->data_len != ev->total_data_len) break;
        char topic[160];
        char *payload = malloc((size_t)ev->data_len + 1);
        if (!payload) break;
        copy_field(topic, sizeof(topic), ev->topic, ev->topic_len);
        copy_field(payload, (size_t)ev->data_len + 1, ev->data, ev->data_len);
        LOG(TAG_CLOUD, "cloud->bear %s %s", topic, payload);
        handle_incoming(topic, payload);
        free(payload);
        break;
    }
    case MQTT_EVENT_ERROR:
        if (ev->error_handle->error_type == MQTT_ERROR_TYPE_TCP_TRANSPORT) {
            LOG(TAG_CLOUD, "TLS/TCP error: esp_err=0x%x tls_stack=0x%x",
                ev->error_handle->esp_tls_last_esp_err, ev->error_handle->esp_tls_stack_err);
        } else if (ev->error_handle->error_type == MQTT_ERROR_TYPE_CONNECTION_REFUSED) {
            /* 4 or 5 = bad username/password, e.g. expired SAS token */
            LOG(TAG_CLOUD, "broker refused connection, code=%d", ev->error_handle->connect_return_code);
        }
        break;
    default:
        break;
    }
}

void cloud_start(cloud_desired_cb_t on_desired, cloud_method_cb_t on_method)
{
    s_on_desired = on_desired;
    s_on_method  = on_method;

#if ESP_IDF_VERSION >= ESP_IDF_VERSION_VAL(5, 0, 0)
    esp_mqtt_client_config_t cfg = {
        .broker.address.uri = MQTT_URI,
        .broker.verification.certificate = AZURE_ROOT_CA_PEM,
        .credentials.client_id = DEVICE_ID,
        .credentials.username = MQTT_USERNAME,
        .credentials.authentication.password = MQTT_PASSWORD,
        .session.protocol_ver = MQTT_PROTOCOL_V_3_1_1,
        .session.keepalive = 60,
        .network.timeout_ms = 30000,        /* TLS handshake is slow in the simulator */
        .buffer.size = 2048,                /* full twin JSON can be ~1 KB */
    };
#else
    esp_mqtt_client_config_t cfg = {
        .uri = MQTT_URI,
        .cert_pem = AZURE_ROOT_CA_PEM,
        .client_id = DEVICE_ID,
        .username = MQTT_USERNAME,
        .password = MQTT_PASSWORD,
        .protocol_ver = MQTT_PROTOCOL_V_3_1_1,
        .keepalive = 60,
        .network_timeout_ms = 30000,
        .buffer_size = 2048,
    };
#endif
    s_client = esp_mqtt_client_init(&cfg);
    esp_mqtt_client_register_event(s_client, ESP_EVENT_ANY_ID, mqtt_event_handler, NULL);
    esp_mqtt_client_start(s_client);
    LOG(TAG_CLOUD, "connecting to %s ...", IOTHUB_HOST);
}

bool cloud_is_connected(void) { return s_connected; }

int cloud_send_telemetry(const char *json, const char *alert)
{
    if (!s_connected) return -1;
    char topic[128];
    /* IoT Hub: message properties go url-encoded after the topic */
    snprintf(topic, sizeof(topic), TOPIC_TELEMETRY "%s%s",
             (alert && alert[0]) ? "alert=" : "", (alert && alert[0]) ? alert : "");
    return esp_mqtt_client_publish(s_client, topic, json, 0, 1, 0);
}

int cloud_report_properties(const char *json)
{
    if (!s_connected) return -1;
    char topic[80];
    snprintf(topic, sizeof(topic), "$iothub/twin/PATCH/properties/reported/?$rid=%u", s_rid++);
    return esp_mqtt_client_publish(s_client, topic, json, 0, 0, 0);
}
