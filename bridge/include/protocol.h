#pragma once
#include <stdint.h>
#include <string.h>
#include <math.h>
#include <stdio.h>
#include <initializer_list>

struct Controls {
    float yaw = 0, throttle = 0, roll = 0, pitch = 0;
    unsigned arm = 0, flip = 0;
};

inline bool parseControls(const char *line, Controls &out) {
    Controls value;
    char extra;
    if (sscanf(line, "S %f %f %f %f %u %u %c", &value.yaw, &value.throttle,
               &value.roll, &value.pitch, &value.arm, &value.flip, &extra) != 6)
        return false;
    for (float v : {value.yaw, value.throttle, value.roll, value.pitch})
        if (!isfinite(v) || v < -1 || v > 1) return false;
    // Flip stays disabled at the protocol boundary for this checkpoint.
    if (value.arm > 1 || value.flip != 0) return false;
    out = value;
    return true;
}

inline bool parseMac(const char *text, uint8_t mac[6]) {
    if (strlen(text) != 17) return false;
    uint8_t parsed[6];
    for (int i = 0; i < 6; ++i) {
        unsigned n = 0;
        for (int j = 0; j < 2; ++j) {
            char c = text[i * 3 + j];
            if (c >= '0' && c <= '9') n = n * 16 + c - '0';
            else if (c >= 'a' && c <= 'f') n = n * 16 + c - 'a' + 10;
            else if (c >= 'A' && c <= 'F') n = n * 16 + c - 'A' + 10;
            else return false;
        }
        if (i < 5 && text[i * 3 + 2] != ':') return false;
        parsed[i] = n;
    }
    bool nonzero = false;
    for (uint8_t b : parsed) nonzero |= b != 0;
    if (!nonzero || (parsed[0] & 1)) return false;
    memcpy(mac, parsed, 6);
    return true;
}

inline void makePacket(const uint8_t mac[6], const Controls &value, uint8_t packet[25]) {
    static_assert(sizeof(float) == 4, "StampFly requires float32");
    memset(packet, 0, 25);
    memcpy(packet, mac + 3, 3);
    const float axes[] = {value.yaw, value.throttle, value.roll, value.pitch};
    // ESP32 is little endian. Native tests also verify the byte order.
    memcpy(packet + 3, axes, 16);
    packet[19] = value.arm;
    packet[20] = 0;
    packet[21] = 0;
    packet[22] = 4;
    for (int i = 0; i < 24; ++i) packet[24] += packet[i];
}
