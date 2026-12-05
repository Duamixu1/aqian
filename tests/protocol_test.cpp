#include "protocol.h"
#include <assert.h>

int main() {
    Controls state;
    assert(parseControls("S 0.5 -0.6 0.3 0 1 0", state));
    for (auto bad : {"S nan 0 0 0 0 0", "S inf 0 0 0 0 0", "S 2 0 0 0 0 0",
                     "S 0 0 0 0 0 1", "S 0 0 0 0 -1 0", "S 0 0 0 0 0 0 junk",
                     "S 0 0 0 0 0"}) assert(!parseControls(bad, state));
    uint8_t mac[6], packet[25];
    assert(parseMac("02:12:34:ab:cd:ef", mac));
    for (auto bad : {"ff:ff:ff:ff:ff:ff", "00:00:00:00:00:00", "02:12:34:ab:cd:eg",
                     "2:12:34:ab:cd:ef", "02:12:34:ab:cd:ef!"}) assert(!parseMac(bad, mac));
    makePacket(mac, state, packet);
    const uint8_t expected[] = {
        0xab, 0xcd, 0xef, 0, 0, 0, 0x3f, 0x9a, 0x99, 0x19, 0xbf,
        0x9a, 0x99, 0x99, 0x3e, 0, 0, 0, 0, 1, 0, 0, 4
    };
    assert(memcmp(packet, expected, sizeof(expected)) == 0);
    assert(packet[23] == 0);
    unsigned sum = 0;
    for (int i = 0; i < 24; ++i) sum += packet[i];
    assert(packet[24] == (sum & 255));
}
