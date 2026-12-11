#pragma once
#include <stdint.h>

// ---- wire ----------------------------------------------------------------
#define FRAME_MAGIC   0xA5
#define FRAME_VERSION 0x01
#define HDR_LEN       12
#define TAG_LEN       16
#define MAX_PAYLOAD   32
#define MIN_FRAME     (HDR_LEN + TAG_LEN)
#define MAX_FRAME     (HDR_LEN + MAX_PAYLOAD + TAG_LEN)

// Domain separation: the tag covers this prefix, which is never on the wire, so
// a frame from another protocol built out of the same key cannot be replayed
// into this one.
#define CTX     "esp32ac/1"
#define CTX_LEN 9

enum : uint8_t {
  MSG_COMMAND = 1,   // payload[0] = 0 off, 1 on   (idempotent)
  MSG_STATE   = 2,   // payload[0] = 0/1, the commander's actual output
  MSG_HEARTBEAT = 3,
  MSG_RESYNC_REQ = 4,
  MSG_RESYNC_ACK = 5,
};

// Identity: the commander is 0, remotes are 1..15.  The wire field is a byte,
// but the tables are small on purpose — "fewer than ten" with room to spare.
#define ID_COMMANDER 0
#define ID_MAX       15
#define ID_SLOTS     (ID_MAX + 1)

// ---- timing --------------------------------------------------------------
#define WIFI_CHANNEL   6
#define HEARTBEAT_MS   (15UL * 60UL * 1000UL)   // remote -> commander
#define LEASE_MS       (15UL * 60UL * 1000UL)   // commander drops the load
#define SEND_TRIES     3
#define SEND_GAP_MS    50
#define RESYNC_REJECTS 3
#define RESYNC_COOLDOWN_MS 60000
#define COUNTER_BLOCK  256      // counters reserved in NVS per boot

// ---- crypto --------------------------------------------------------------
#define KEY_LEN   32
#define NONCE_LEN 8
