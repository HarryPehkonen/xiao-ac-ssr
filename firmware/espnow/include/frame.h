// Wire format, key derivation and the tag.  Everything here is portable C++:
// no Arduino, no ESP-NOW, no globals — so the same code can be unit-tested and
// mirrored line for line by tools/espnow_check.py.
#pragma once
#include <stddef.h>
#include <stdint.h>

#include "config.h"

struct Frame {
  uint8_t src = 0, dst = 0, type = 0, flags = 0;
  uint32_t ctr = 0;
  uint16_t len = 0;
  uint8_t payload[MAX_PAYLOAD] = {0};
};

// Build a wire frame: header || payload || tag.  Returns the byte count, or 0
// if the arguments do not fit.
size_t frame_build(uint8_t *out, size_t cap, uint8_t src, uint8_t dst,
                   uint8_t type, uint32_t ctr, const void *payload, uint16_t len,
                   const uint8_t key[32]);

// Structural checks only: magic, version, length, bounds.
bool frame_parse(const uint8_t *in, size_t n, Frame &f);

// Tag check over the exact bytes received.  Constant-time compare.
bool frame_verify(const Frame &f, const uint8_t *wire, size_t n,
                  const uint8_t key[32]);

// HKDF-SHA-256 (RFC 5869), one 32-byte output block, so T(1) only.
//   upstream = true  -> the remote is the sender:  "remote->cmd|id=N"
//   upstream = false -> the commander is the sender: "cmd->remote|id=N"
void key_derive(const uint8_t master[32], uint8_t remote_id, bool upstream,
                uint8_t out[32]);

// Known-answer vector, fixed in code: a fixed key, frame and counter.  The
// host-side checker computes the same value independently; if the two disagree
// the link would still "work" while being wrong, which is why it runs at boot.
void kat_vector(uint8_t out_tag[TAG_LEN]);

// xxd-style helper for the console.
void hexdump(char *out, size_t cap, const uint8_t *b, size_t n);
