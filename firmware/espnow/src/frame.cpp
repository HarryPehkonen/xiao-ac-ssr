#include "frame.h"

#include <mbedtls/md.h>
#include <stdio.h>
#include <string.h>

// ---- primitives ----------------------------------------------------------

static void hmac_sha256(const uint8_t *key, size_t klen, const uint8_t *data,
                        size_t dlen, uint8_t out[32]) {
  const mbedtls_md_info_t *md = mbedtls_md_info_from_type(MBEDTLS_MD_SHA256);
  mbedtls_md_hmac(md, key, klen, data, dlen, out);
}

// HKDF-SHA-256, RFC 5869, extract + one expand block (L = 32).
//
// Written out rather than called from mbedtls/hkdf.h: it is fifteen lines, it
// is the same code the Python checker mirrors, and it does not depend on which
// mbedTLS the framework happens to ship.
void key_derive(const uint8_t master[32], uint8_t remote_id, bool upstream,
                uint8_t out[32]) {
  uint8_t prk[32];
  hmac_sha256((const uint8_t *)CTX, CTX_LEN, master, 32, prk);  // extract

  char info[32];
  int n = snprintf(info, sizeof info, "%s|id=%u",
                   upstream ? "remote->cmd" : "cmd->remote",
                   (unsigned)remote_id);
  if (n < 0 || n >= (int)sizeof info) {
    memset(out, 0, 32);
    return;
  }

  uint8_t buf[33];
  memcpy(buf, info, (size_t)n);
  buf[n] = 0x01;                                   // T(1) counter
  hmac_sha256(prk, 32, buf, (size_t)n + 1, out);   // expand
}

// ---- wire ----------------------------------------------------------------

static void put_u16(uint8_t *p, uint16_t v) {
  p[0] = (uint8_t)(v >> 8);
  p[1] = (uint8_t)v;
}

static void put_u32(uint8_t *out, uint32_t v) {
  out[0] = (uint8_t)(v >> 24);
  out[1] = (uint8_t)(v >> 16);
  out[2] = (uint8_t)(v >> 8);
  out[3] = (uint8_t)v;
}

static uint16_t get_u16(const uint8_t *p) { return (uint16_t)((p[0] << 8) | p[1]); }

static uint32_t get_u32(const uint8_t *p) {
  return ((uint32_t)p[0] << 24) | ((uint32_t)p[1] << 16) |
         ((uint32_t)p[2] << 8) | (uint32_t)p[3];
}

size_t frame_build(uint8_t *out, size_t cap, uint8_t src, uint8_t dst,
                   uint8_t type, uint32_t ctr, const void *payload, uint16_t len,
                   const uint8_t key[32]) {
  if (len > MAX_PAYLOAD) return 0;
  size_t total = (size_t)HDR_LEN + len + TAG_LEN;
  if (total > cap) return 0;

  out[0] = FRAME_MAGIC;
  out[1] = FRAME_VERSION;
  out[2] = src;
  out[3] = dst;
  out[4] = type;
  out[5] = 0;                       // flags, reserved
  put_u16(out + 6, len);
  put_u32(out + 8, ctr);
  if (len) memcpy(out + HDR_LEN, payload, len);

  // tag = HMAC(key, CTX || header || payload) truncated to 128 bits
  uint8_t buf[CTX_LEN + MAX_FRAME];
  memcpy(buf, CTX, CTX_LEN);
  memcpy(buf + CTX_LEN, out, (size_t)HDR_LEN + len);
  uint8_t tag[32];
  hmac_sha256(key, 32, buf, (size_t)CTX_LEN + HDR_LEN + len, tag);
  memcpy(out + HDR_LEN + len, tag, TAG_LEN);
  return total;
}

bool frame_parse(const uint8_t *in, size_t n, Frame &f) {
  if (n < MIN_FRAME || n > MAX_FRAME) return false;
  if (in[0] != FRAME_MAGIC || in[1] != FRAME_VERSION) return false;
  uint16_t len = get_u16(in + 6);
  if (len > MAX_PAYLOAD) return false;
  if (n != (size_t)HDR_LEN + len + TAG_LEN) return false;

  f.src = in[2];
  f.dst = in[3];
  f.type = in[4];
  f.flags = in[5];
  f.len = len;
  f.ctr = get_u32(in + 8);
  if (len) memcpy(f.payload, in + HDR_LEN, len);
  return true;
}

bool frame_verify(const Frame &f, const uint8_t *wire, size_t n,
                  const uint8_t key[32]) {
  if (n != (size_t)HDR_LEN + f.len + TAG_LEN) return false;

  uint8_t buf[CTX_LEN + MAX_FRAME];
  memcpy(buf, CTX, CTX_LEN);
  memcpy(buf + CTX_LEN, wire, (size_t)HDR_LEN + f.len);
  uint8_t tag[32];
  hmac_sha256(key, 32, buf, (size_t)CTX_LEN + HDR_LEN + f.len, tag);

  // Constant-time compare: a plain memcmp on a tag leaks where it first differs.
  uint8_t diff = 0;
  for (int i = 0; i < TAG_LEN; i++) diff |= (uint8_t)(tag[i] ^ wire[HDR_LEN + f.len + i]);
  return diff == 0;
}

// ---- known answer --------------------------------------------------------

// Fixed key 0x00..0x1f, src 0, dst 1, MSG_COMMAND, counter 0x01020304,
// payload {1}.  tools/espnow_check.py computes this independently; if the two
// disagree, every frame would still verify against itself and the link would be
// wrong in a way no in-system test could see.
void kat_vector(uint8_t out_tag[TAG_LEN]) {
  uint8_t key[32];
  for (int i = 0; i < 32; i++) key[i] = (uint8_t)i;
  uint8_t payload[1] = {1};
  uint8_t wire[MAX_FRAME];
  size_t n = frame_build(wire, sizeof wire, 0, 1, MSG_COMMAND, 0x01020304,
                         payload, 1, key);
  if (n == 0) {
    memset(out_tag, 0, TAG_LEN);
    return;
  }
  memcpy(out_tag, wire + n - TAG_LEN, TAG_LEN);
}

void hexdump(char *out, size_t cap, const uint8_t *b, size_t n) {
  size_t w = 0;
  for (size_t i = 0; i < n && w + 2 < cap; i++) {
    w += (size_t)snprintf(out + w, cap - w, "%02x", b[i]);
  }
  if (w < cap) out[w] = 0;
}
