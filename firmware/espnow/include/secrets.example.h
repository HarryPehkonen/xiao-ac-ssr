#pragma once
#include <stdint.h>

// Copy this file to `secrets.h` in the same directory and fill it in.
//
// `secrets.h` is gitignored and must never be committed: this repository is
// public, and the master key IS the security model.  See docs/ESPNOW-AUTH.md.
//
// The commander is id 0.  Every remote gets its own id (1..15) and the same
// master; its two per-device keys are derived from it with HKDF-SHA-256, so a
// remote can only ever speak as itself.

#define MY_ID 0

static const uint8_t MASTER_KEY[32] = {
    0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
    0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
    0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
    0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
};

#if defined(ROLE_REMOTE)
// The commander's MAC.  It prints itself at boot on its console: `id`.
static const uint8_t PEER_MAC[6] = {0x00, 0x00, 0x00, 0x00, 0x00, 0x00};
#endif
