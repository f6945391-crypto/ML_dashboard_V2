/*
 * main.c — Nodo IoT víctima HTTP (ESP32) para el IoT AE-IDS.
 *
 * Base: el main.c del lab L6 (esp_http_server, example_connect, recursos /info /status /wot).
 * ESTE ESQUELETO conserva esa base y añade UN endpoint opcional: GET /metrics, que expone
 * heap libre y conexiones activas para evidenciar la saturación durante los ataques.
 *
 * Restricción: proyecto ESP-IDF. Solo se edita main.c. El resto (CMakeLists, idf_component.yml,
 * protocol_examples_common) viene del L6 y NO se toca.
 *
 * MiniMax: NO reescribas los handlers del L6 desde cero. Pega aquí tu main.c del L6 que YA
 * funciona y añade únicamente la sección marcada [NUEVO /metrics]. Si /metrics estorba, omítelo.
 */

#include <string.h>
#include <esp_log.h>
#include <esp_http_server.h>
#include "esp_event.h"
#include "esp_netif.h"
#include "protocol_examples_common.h"
#if !CONFIG_IDF_TARGET_LINUX
#include <esp_wifi.h>
#include <esp_system.h>
#include "nvs_flash.h"
#include "esp_chip_info.h"
#include "esp_timer.h"
#include <inttypes.h>
#endif

static const char *TAG = "iot_ae_ids";

/* ============================================================================
 *  [L6 EXISTENTE]  Aquí van SIN CAMBIOS tus handlers del lab L6:
 *    hello_get_handler, echo_post_handler, ctrl_put_handler, http_404_error_handler,
 *    info_get_handler   (GET /info),
 *    status_get_handler (GET /status),
 *    wot_get_handler    (GET /wot).
 *  y sus descriptores httpd_uri_t (hello, echo, ctrl, info_uri, status_uri, wot_uri).
 *
 *  MiniMax: PEGA aquí ese bloque tal cual desde tu proyecto L6 que ya compila.
 * ========================================================================== */
/* ... handlers del L6 ... */


#if !CONFIG_IDF_TARGET_LINUX
/* ============================================================================
 *  [NUEVO /metrics]  Métricas del nodo para evidenciar saturación bajo ataque.
 *  Devuelve JSON con heap libre/mínimo y uptime. Opcional pero útil para el informe.
 * ========================================================================== */
static esp_err_t metrics_get_handler(httpd_req_t *req)
{
    uint32_t uptime_s = (uint32_t)(esp_timer_get_time() / 1000000ULL);
    char resp[256];
    int len = snprintf(resp, sizeof(resp),
        "{"
          "\"heap_libre_bytes\":%" PRIu32 ","
          "\"heap_minimo_bytes\":%" PRIu32 ","
          "\"uptime_segundos\":%" PRIu32
        "}",
        esp_get_free_heap_size(),
        esp_get_minimum_free_heap_size(),
        uptime_s);
    /* TODO (opcional avanzado): añadir nº de sockets abiertos si se instrumenta el httpd. */
    httpd_resp_set_type(req, "application/json");
    httpd_resp_send(req, resp, len);
    ESP_LOGI(TAG, "GET /metrics -> %d bytes", len);
    return ESP_OK;
}

static const httpd_uri_t metrics_uri = {
    .uri = "/metrics", .method = HTTP_GET, .handler = metrics_get_handler, .user_ctx = NULL,
};
#endif


static httpd_handle_t start_webserver(void)
{
    httpd_handle_t server = NULL;
    httpd_config_t config = HTTPD_DEFAULT_CONFIG();
    config.lru_purge_enable = true;
    /* NOTA saturación: max_open_sockets sale de CONFIG_LWIP_MAX_SOCKETS (=10 por defecto).
     * Subirlo un poco da algo más de aguante, pero NO evita el DoS (es el punto del experimento). */
    /* config.max_open_sockets = 7; */

    if (httpd_start(&server, &config) == ESP_OK) {
        ESP_LOGI(TAG, "Registrando handlers");
        /* TODO: registrar los handlers del L6:
         *   httpd_register_uri_handler(server, &hello);
         *   httpd_register_uri_handler(server, &echo);
         *   httpd_register_uri_handler(server, &ctrl);
         *   httpd_register_uri_handler(server, &info_uri);
         *   httpd_register_uri_handler(server, &status_uri);
         *   httpd_register_uri_handler(server, &wot_uri);
         */
#if !CONFIG_IDF_TARGET_LINUX
        httpd_register_uri_handler(server, &metrics_uri);   /* [NUEVO] */
#endif
        return server;
    }
    ESP_LOGE(TAG, "Error al iniciar el servidor");
    return NULL;
}

#if !CONFIG_IDF_TARGET_LINUX
static void connect_handler(void *arg, esp_event_base_t base, int32_t id, void *data)
{
    httpd_handle_t *server = (httpd_handle_t *)arg;
    if (*server == NULL) *server = start_webserver();
}
static void disconnect_handler(void *arg, esp_event_base_t base, int32_t id, void *data)
{
    httpd_handle_t *server = (httpd_handle_t *)arg;
    if (*server && httpd_stop(*server) == ESP_OK) *server = NULL;
}
#endif

void app_main(void)
{
    static httpd_handle_t server = NULL;
    ESP_ERROR_CHECK(nvs_flash_init());
    ESP_ERROR_CHECK(esp_netif_init());
    ESP_ERROR_CHECK(esp_event_loop_create_default());
    ESP_ERROR_CHECK(example_connect());   /* WiFi STA + IP por DHCP (helper del L6) */

#if !CONFIG_IDF_TARGET_LINUX
#ifdef CONFIG_EXAMPLE_CONNECT_WIFI
    ESP_ERROR_CHECK(esp_event_handler_register(IP_EVENT, IP_EVENT_STA_GOT_IP, &connect_handler, &server));
    ESP_ERROR_CHECK(esp_event_handler_register(WIFI_EVENT, WIFI_EVENT_STA_DISCONNECTED, &disconnect_handler, &server));
#endif
#endif

    server = start_webserver();
    while (server) { sleep(5); }
}
