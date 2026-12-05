#include <Arduino.h>
#include <WiFi.h>
#include <esp_now.h>
#include <esp_wifi.h>
#include <initializer_list>
#include "protocol.h"

constexpr uint8_t CHANNEL = 3;
constexpr uint32_t HOST_TIMEOUT_MS = 300;
const uint8_t BROADCAST[6] = {255, 255, 255, 255, 255, 255};
uint8_t droneMac[6] = {};
bool paired = false, streaming = false, ready = false;
Controls controls;
uint32_t lastHost = 0, lastSend = 0;
QueueHandle_t pairingQueue;

void printMac() {
    for (int i = 0; i < 6; ++i) Serial.printf(i ? ":%02x" : "%02x", droneMac[i]);
}

void receive(const uint8_t *sender, const uint8_t *data, int length) {
    const uint8_t magic[] = {0xaa, 0x55, 0x16, 0x88};
    if (length == 11 && data[0] == CHANNEL && memcmp(data + 7, magic, 4) == 0 &&
        memcmp(sender, data + 1, 6) == 0 && !(sender[0] & 1)) {
        // Keep Wi-Fi callbacks nonblocking; all state and USB output live in loop().
        xQueueOverwrite(pairingQueue, sender);
    }
    // Telemetry is optional and deliberately omitted until the flight checkpoint.
}

void setMac(const uint8_t *mac) {
    // Never switch aircraft while streaming.
    if (paired && memcmp(droneMac, mac, 6) == 0) return;
    if (streaming) { Serial.println("ERR pairing_while_streaming"); return; }
    memcpy(droneMac, mac, 6);
    paired = true;
    Serial.print("PAIRED "); printMac(); Serial.println();
}

void command(char *line) {
    if (strcmp(line, "PING") == 0) {
        Serial.printf("PONG paired=%d mac=", paired);
        printMac();
        Serial.printf(" streaming=%d ready=%d\n", streaming, ready);
    } else if (strncmp(line, "MAC ", 4) == 0) {
        uint8_t mac[6];
        if (parseMac(line + 4, mac)) setMac(mac);
        else Serial.println("ERR invalid_mac");
    } else if (strncmp(line, "S ", 2) == 0) {
        Controls next;
        if (!ready || !paired || !parseControls(line, next)) {
            streaming = false;
            Serial.println("ERR invalid_state_or_controls");
            return;
        }
        controls = next;
        lastHost = millis();
        streaming = true;
    } else {
        Serial.println("ERR unknown_command");
    }
}

void setup() {
    Serial.begin(115200);
    pairingQueue = xQueueCreate(1, 6);
    WiFi.mode(WIFI_STA);
    WiFi.disconnect();
    if (!pairingQueue || esp_wifi_set_channel(CHANNEL, WIFI_SECOND_CHAN_NONE) != ESP_OK ||
        esp_now_init() != ESP_OK) { Serial.println("ERR radio_init"); return; }
    esp_now_peer_info_t peer = {};
    memcpy(peer.peer_addr, BROADCAST, 6);
    peer.channel = CHANNEL;
    peer.ifidx = WIFI_IF_STA;
    peer.encrypt = false;
    if (esp_now_add_peer(&peer) != ESP_OK || esp_now_register_recv_cb(receive) != ESP_OK) {
        Serial.println("ERR radio_peer"); return;
    }
    ready = true;
    Serial.println("READY channel=3 flip=disabled");
}

void loop() {
    uint8_t mac[6];
    if (pairingQueue && xQueueReceive(pairingQueue, mac, 0) == pdTRUE) setMac(mac);
    static char line[128];
    static size_t used = 0;
    static bool overflow = false;
    // Bound input processing so junk cannot starve the watchdog.
    for (int n = 0; n < 128 && Serial.available(); ++n) {
        char c = Serial.read();
        if (c == '\r') continue;
        if (c == '\n') {
            if (overflow) { streaming = false; Serial.println("ERR line_too_long"); }
            else { line[used] = 0; command(line); }
            used = 0; overflow = false;
        } else if (used < sizeof(line) - 1 && !overflow) line[used++] = c;
        else overflow = true;
    }
    uint32_t now = millis();
    if (streaming && now - lastHost > HOST_TIMEOUT_MS) {
        streaming = false;
        controls = Controls{};
        Serial.println("ERR host_timeout");
    }
    if (ready && paired && streaming && now - lastSend >= 20) {
        uint8_t packet[25];
        makePacket(droneMac, controls, packet);
        if (esp_now_send(BROADCAST, packet, sizeof(packet)) != ESP_OK) {
            streaming = false;
            Serial.println("ERR radio_send");
        }
        lastSend = now;
    }
    delay(1);
}
