// espnow — authenticated ESP-NOW link for the SSR node and its remotes.
//
//   commander (id 0)  the XIAO on the SSR board; owns the load and the master key
//   remote   (id 1..) a XIAO that issues ON / OFF
//
// The design of record is docs/ESPNOW-AUTH.md.  What this build is, in one
// line: every frame carries src, dst, type and a counter, and a 128-bit
// HMAC-SHA-256 tag over all of it; the receiver keeps the highest counter it has
// accepted per sender and drops anything that does not beat it.  No encryption,
// by request — the traffic is readable and that is expected.
//
// Deliberately absent: eFuse, flash encryption, secure boot, OTA, repeaters,
// buttons.  See the non-goals section of the doc.

#include <Arduino.h>
#include <Preferences.h>
#include <WiFi.h>
#include <esp_now.h>
#include <esp_wifi.h>

#include "config.h"
#include "frame.h"
#include "secrets.h"

#if defined(ROLE_COMMANDER)
#define ROLE_NAME "commander"
#elif defined(ROLE_REMOTE)
#define ROLE_NAME "remote"
#else
#error "build with -DROLE_COMMANDER=1 or -DROLE_REMOTE=1"
#endif

// ---------------------------------------------------------------- counter --
// Persistence rule from the doc: the value in NVS is the highest counter ever
// *reserved*, not the highest used.  A boot reserves the next block of 256 and
// writes it once, so a reboot always moves forward and never rewinds.  255 lost
// values per crash is the price of not writing flash on every frame.

static Preferences prefs;
static uint32_t ctr = 0;
static uint32_t ctr_top = 0;

static uint32_t counter_reserve() {
  uint32_t stored = prefs.getUInt("ctr", 0);
  uint32_t top = stored + COUNTER_BLOCK;
  prefs.putUInt("ctr", top);
  ctr = stored;
  ctr_top = top;
  return ctr + 1;
}

static uint32_t counter_next() {
  if (ctr + 1 > ctr_top) return counter_reserve();
  return ++ctr;
}

// ------------------------------------------------------------------ peers --

struct Peer {
  bool used = false;
  uint8_t id = 0;
  uint8_t mac[6] = {0};
  bool bound = false;         // we know its MAC (learned from a valid frame)
  uint32_t last_accepted = 0; // strict anti-replay high-water mark
  uint32_t last_ok_ms = 0;    // last accepted frame, for the lease
  uint8_t rejects = 0;        // consecutive tag-valid-but-stale frames
  uint32_t last_resync_ms = 0;
  bool nonce_valid = false;
  uint8_t nonce[NONCE_LEN] = {0};
};

static Peer peers[ID_SLOTS];
static bool enabled_ok[ID_SLOTS];   // default true: a new remote just works

static Peer *peer_by_id(uint8_t id) {
  if (id > ID_MAX) return nullptr;
  Peer &p = peers[id];
  if (!p.used) {
    p.used = true;
    p.id = id;
  }
  return &p;
}

static bool peer_set_mac(Peer &p, const uint8_t *mac) {
  // Already known and unchanged: return before touching NVS.  Writing here on
  // every frame would wear flash at the frame rate, which is the kind of bug
  // that shows up as a mysterious failure a year later.
  if (p.bound && memcmp(p.mac, mac, 6) == 0) return true;

  memcpy(p.mac, mac, 6);
  p.bound = true;

  esp_now_peer_info_t info = {};
  memcpy(info.peer_addr, mac, 6);
  info.channel = WIFI_CHANNEL;
  info.encrypt = false;
  bool ok = esp_now_is_peer_exist(mac) || (esp_now_add_peer(&info) == ESP_OK);

  if (ok) {                                  // addressing, not identity
    char k[8];
    snprintf(k, sizeof k, "m%u", p.id);
    prefs.putBytes(k, mac, 6);
  }
  return ok;
}

// ------------------------------------------------------------------- send --

static volatile bool send_done = false;
static volatile esp_now_send_status_t send_status = ESP_NOW_SEND_FAIL;

// Last frame kept verbatim, so the console can re-send it unchanged ("again",
// which the receiver must reject as stale) or with one byte flipped ("corrupt",
// which it must reject on the tag).  These two commands are how the security
// properties are demonstrated on real hardware rather than asserted.
static uint8_t last_wire[MAX_FRAME];
static size_t last_len = 0;
static uint8_t last_mac[6] = {0};
static uint8_t prev_wire[MAX_FRAME];   // one frame older, for a stale replay
static size_t prev_len = 0;
static uint8_t prev_mac[6] = {0};

static void on_sent(const esp_now_send_info_t *tx, esp_now_send_status_t status) {
  (void)tx;
  send_status = status;
  send_done = true;
}

static const uint8_t *mac_for(uint8_t dst) {
#if defined(ROLE_REMOTE)
  (void)dst;
  return PEER_MAC;                                   // remote -> commander
#else
  Peer *p = peer_by_id(dst);
  return (p && p->bound) ? p->mac : nullptr;         // commander -> remote
#endif
}

static uint8_t *key_for_send(uint8_t dst, uint8_t *out) {
#if defined(ROLE_COMMANDER)
  key_derive(MASTER_KEY, dst, false, out);           // cmd->remote|id=dst
#else
  (void)dst;
  key_derive(MASTER_KEY, MY_ID, true, out);          // remote->cmd|id=me
#endif
  return out;
}

static bool send_msg(uint8_t dst, uint8_t type, const void *payload, uint16_t len) {
  const uint8_t *mac = mac_for(dst);
  if (!mac) {
    Serial.printf("  TX dst=%u type=%u: no MAC known yet (waiting for a valid frame from it)\n",
                  dst, type);
    return false;
  }
  uint8_t key[KEY_LEN];
  key_for_send(dst, key);

  uint8_t wire[MAX_FRAME];
  uint32_t c = counter_next();
  size_t n = frame_build(wire, sizeof wire, MY_ID, dst, type, c, payload, len, key);
  if (n == 0) {
    Serial.println("  TX: frame_build failed (payload too large)");
    return false;
  }

  memcpy(prev_wire, last_wire, last_len);
  prev_len = last_len;
  memcpy(prev_mac, last_mac, 6);
  memcpy(last_wire, wire, n);
  last_len = n;
  memcpy(last_mac, mac, 6);

  char hex[2 * MAX_FRAME + 1];
  hexdump(hex, sizeof hex, wire, n);
  for (int attempt = 0; attempt < SEND_TRIES; attempt++) {
    send_done = false;
    if (esp_now_send(mac, wire, n) != ESP_OK) {
      delay(SEND_GAP_MS);
      continue;
    }
    uint32_t t0 = millis();
    while (!send_done && (millis() - t0) < SEND_GAP_MS) delay(1);
    if (send_done && send_status == ESP_NOW_SEND_SUCCESS) {
      Serial.printf("  TX dst=%u type=%u ctr=%lu len=%u attempt=%d hex=%s\n",
                    dst, type, (unsigned long)c, (unsigned)n, attempt + 1, hex);
      return true;
    }
  }
  Serial.printf("  TX dst=%u type=%u ctr=%lu FAILED after %d attempts\n",
                dst, type, (unsigned long)c, SEND_TRIES);
  return false;
}

// A reply cannot be sent from inside the ESP-NOW receive callback: esp_now_send
// is asynchronous and its send callback is delivered by the same task that is
// running the receive callback, so waiting for it there always times out -- the
// frame goes out anyway and is retried three times, which is exactly what the
// first bench run showed ("FAILED after 3 attempts" with the peer receiving all
// three).  So the callback only *queues*, and loop() sends.
struct Out { uint8_t dst, type, len; uint8_t payload[MAX_PAYLOAD]; };
static Out outq[8];
static uint8_t outq_head = 0, outq_tail = 0;

static void queue_tx(uint8_t dst, uint8_t type, const void *pl, uint16_t len) {
  if (len > MAX_PAYLOAD) return;
  uint8_t next = (uint8_t)((outq_tail + 1) % 8);
  if (next == outq_head) {          // full: drop the newest, and say so
    Serial.printf("  TX queue full, dropped type=%u for id=%u\n", type, dst);
    return;
  }
  Out &o = outq[outq_tail];
  o.dst = dst; o.type = type; o.len = (uint8_t)len;
  if (len) memcpy(o.payload, pl, len);
  outq_tail = next;
}

static void drain_tx() {
  while (outq_head != outq_tail) {
    Out &o = outq[outq_head];
    send_msg(o.dst, o.type, o.payload, o.len);
    outq_head = (uint8_t)((outq_head + 1) % 8);
  }
}

// ------------------------------------------------------------------ state --

#if defined(ROLE_COMMANDER)
static bool load_on = false;
static uint8_t owner = 0xFF;      // the remote that last commanded ON
static const uint8_t PIN_GATE = D1;   // GPIO3 == GATE_DRV

static void drive_gate() { digitalWrite(PIN_GATE, load_on ? HIGH : LOW); }

static void broadcast_state() {
  uint8_t st = load_on ? 1 : 0;
  for (uint8_t id = 1; id <= ID_MAX; id++) {
    Peer &p = peers[id];
    if (p.used && p.bound) queue_tx(id, MSG_STATE, &st, 1);
  }
}
#else
static bool commander_state = false;
static bool have_state = false;
#endif

// ---------------------------------------------------------------- resync --

static void send_resync_req(uint8_t dst) {
  Peer *p = peer_by_id(dst);
  if (!p) return;
  // Two draws, four bytes each.  The first version shifted one 32-bit value by
  // 8*i for i up to 7, which is undefined behaviour in C and showed up on the
  // bench as a nonce whose two halves were identical (627e4a3f627e4a3f) -- half
  // the entropy, and a compiler was free to make it worse.
  uint32_t r0 = esp_random(), r1 = esp_random();
  for (int i = 0; i < 4; i++) {
    p->nonce[i] = (uint8_t)(r0 >> (8 * i));
    p->nonce[i + 4] = (uint8_t)(r1 >> (8 * i));
  }
  p->nonce_valid = true;
  p->last_resync_ms = millis();
  p->rejects = 0;
  Serial.printf("  resync: requesting from id=%u (nonce set)\n", dst);
  queue_tx(dst, MSG_RESYNC_REQ, p->nonce, NONCE_LEN);
}

static void note_reject_stale(Peer &p) {
  if (p.rejects < 255) p.rejects++;
  if (p.rejects >= RESYNC_REJECTS &&
      (millis() - p.last_resync_ms) > RESYNC_COOLDOWN_MS) {
    send_resync_req(p.id);
  }
}

// ------------------------------------------------------------------- rx ----

static void handle_frame(const uint8_t *mac, const uint8_t *data, int len) {
  Frame f;
  if (!frame_parse(data, (size_t)len, f)) {
    Serial.printf("  RX reject: malformed (%d bytes)\n", len);
    return;
  }
  if (f.dst != MY_ID || f.src == MY_ID) return;      // not for us

  uint8_t key[KEY_LEN];
  if (f.src == ID_COMMANDER) key_derive(MASTER_KEY, MY_ID, false, key);
  else                       key_derive(MASTER_KEY, f.src, true, key);

  if (!frame_verify(f, data, (size_t)len, key)) {
    Serial.printf("  RX reject: bad tag (src=%u type=%u ctr=%lu)\n",
                  f.src, f.type, (unsigned long)f.ctr);
    return;
  }

  Peer *p = peer_by_id(f.src);
  if (!p) {
    Serial.printf("  RX reject: src id %u out of range\n", f.src);
    return;
  }
  if (!peer_set_mac(*p, mac)) {
    Serial.printf("  RX from id=%u but esp_now_add_peer failed\n", f.src);
    return;
  }

  // Resync traffic bypasses the counter check by design: an ACK is bound to a
  // nonce we just issued, and a REQ only causes an ACK (no state change), so
  // neither can be used to replay a command.
  if (f.type == MSG_RESYNC_ACK) {
    if (f.len == NONCE_LEN + 4 && p->nonce_valid &&
        memcmp(f.payload, p->nonce, NONCE_LEN) == 0) {
      uint32_t next = ((uint32_t)f.payload[8] << 24) | ((uint32_t)f.payload[9] << 16) |
                      ((uint32_t)f.payload[10] << 8) | f.payload[11];
      p->last_accepted = next - 1;
      p->nonce_valid = false;
      p->rejects = 0;
      Serial.printf("  resync: id=%u accepted, will accept counters > %lu\n",
                    f.src, (unsigned long)p->last_accepted);
    } else {
      Serial.printf("  RX reject: resync ACK with wrong nonce (src=%u)\n", f.src);
    }
    return;
  }

  if (f.ctr <= p->last_accepted) {
    // Equal is a duplicate of the frame we just accepted -- normally our own
    // sender's retry, because the ack arrived later than SEND_GAP_MS.  It is
    // dropped silently and must NOT count towards a resync: counting it would
    // make a healthy link resync itself on every retry.  Strictly lower is a
    // stale frame, and that is what the resync trigger is for.
    bool duplicate = (f.ctr == p->last_accepted);
    Serial.printf("  RX %s (src=%u type=%u ctr=%lu, last=%lu)\n",
                  duplicate ? "duplicate: dropped" : "reject: stale",
                  f.src, f.type, (unsigned long)f.ctr, (unsigned long)p->last_accepted);
    if (!duplicate) note_reject_stale(*p);
    return;
  }
  p->last_accepted = f.ctr;
  p->last_ok_ms = millis();
  p->rejects = 0;

  if (f.type == MSG_RESYNC_REQ && f.len == NONCE_LEN) {
    uint8_t ack[NONCE_LEN + 4];
    memcpy(ack, f.payload, NONCE_LEN);
    uint32_t next = ctr + 1;                      // what we will send next
    ack[8] = (uint8_t)(next >> 24);
    ack[9] = (uint8_t)(next >> 16);
    ack[10] = (uint8_t)(next >> 8);
    ack[11] = (uint8_t)next;
    Serial.printf("  resync: id=%u asked; answering with next counter %lu\n",
                  f.src, (unsigned long)next);
    queue_tx(f.src, MSG_RESYNC_ACK, ack, sizeof ack);
    return;
  }

#if defined(ROLE_COMMANDER)
  if (!enabled_ok[f.src] && f.type == MSG_COMMAND) {
    Serial.printf("  RX ignored: id=%u is disabled (frame was fresh; counter advanced)\n",
                  f.src);
    return;
  }
  switch (f.type) {
    case MSG_COMMAND:
      if (f.len == 1) {
        bool want = f.payload[0] != 0;
        load_on = want;
        owner = want ? f.src : 0xFF;
        drive_gate();
        Serial.printf("  STATE %s (commanded by id=%u)\n", load_on ? "ON" : "OFF", f.src);
        broadcast_state();
      }
      break;
    case MSG_HEARTBEAT:
      Serial.printf("  heartbeat from id=%u (age 0)\n", f.src);
      {
        uint8_t st = load_on ? 1 : 0;
        queue_tx(f.src, MSG_STATE, &st, 1);
      }
      break;
    default:
      Serial.printf("  RX ignored: type=%u from id=%u\n", f.type, f.src);
      break;
  }
#else
  switch (f.type) {
    case MSG_STATE:
      if (f.len == 1) {
        commander_state = f.payload[0] != 0;
        have_state = true;
        Serial.printf("  commander says: %s\n", commander_state ? "ON" : "OFF");
      }
      break;
    default:
      Serial.printf("  RX ignored: type=%u from id=%u\n", f.type, f.src);
      break;
  }
#endif
}

static void on_recv(const esp_now_recv_info_t *info, const uint8_t *data, int len) {
  handle_frame(info->src_addr, data, len);
}

// ---------------------------------------------------------------- console --

static void print_self() {
  uint8_t mac[6] = {0};
  esp_wifi_get_mac(WIFI_IF_STA, mac);
  char hex[32];
  snprintf(hex, sizeof hex, "%02X:%02X:%02X:%02X:%02X:%02X",
           mac[0], mac[1], mac[2], mac[3], mac[4], mac[5]);
  Serial.printf("  role=%s id=%u mac=%s channel=%d\n", ROLE_NAME, MY_ID, hex, WIFI_CHANNEL);
  Serial.printf("  counter: used=%lu reserved-to=%lu\n",
                (unsigned long)ctr, (unsigned long)ctr_top);
}

#if defined(ROLE_COMMANDER)
static void print_list() {
  Serial.println("  id  enabled  mac                last-seen  last-ctr  note");
  bool any = false;
  for (uint8_t id = 1; id <= ID_MAX; id++) {
    Peer &p = peers[id];
    if (!p.used) continue;
    any = true;
    char mac[20] = "-";
    if (p.bound) {
      snprintf(mac, sizeof mac, "%02X:%02X:%02X:%02X:%02X:%02X",
               p.mac[0], p.mac[1], p.mac[2], p.mac[3], p.mac[4], p.mac[5]);
    }
    uint32_t age = p.last_ok_ms ? (millis() - p.last_ok_ms) / 1000 : 0;
    Serial.printf("  %-3u %-8s %-18s %7lus  %-8lu  %s\n",
                  id, enabled_ok[id] ? "yes" : "no", mac,
                  (unsigned long)age, (unsigned long)p.last_accepted,
                  p.last_ok_ms ? (id == owner ? "owner" : "") : "never heard");
  }
  if (!any) Serial.println("  (no remotes yet: none has sent a valid frame)");
}

static void forget(uint8_t id) {
  Peer &p = peers[id];
  if (p.bound) esp_now_del_peer(p.mac);
  char k[8];
  snprintf(k, sizeof k, "m%u", id); prefs.remove(k);
  snprintf(k, sizeof k, "e%u", id); prefs.remove(k);
  memset(&p, 0, sizeof p);
  enabled_ok[id] = true;
  Serial.printf("  forgot id=%u (it will reappear, as new, on its next heartbeat)\n", id);
}

#endif   // commander-only: it names `owner`

static void print_peers() {
  bool any = false;
  for (uint8_t id = 0; id <= ID_MAX; id++) {
    Peer &p = peers[id];
    if (!p.used) continue;
    any = true;
    Serial.printf("  id=%u bound=%d mac=%02X:%02X:%02X:%02X:%02X:%02X "
                  "last_accepted=%lu last_ok=%lums rejects=%u nonce=%d\n",
                  id, p.bound,
                  p.mac[0], p.mac[1], p.mac[2], p.mac[3], p.mac[4], p.mac[5],
                  (unsigned long)p.last_accepted,
                  (unsigned long)p.last_ok_ms, p.rejects, p.nonce_valid);
  }
  if (!any) Serial.println("  (none)");
}

static void print_help() {
#if defined(ROLE_COMMANDER)
  Serial.println("  commands: on | off | toggle | list | state | status | id | peers | "
                 "enable <id> | disable <id> | forget <id> | resync <id> | test | "
                 "again | older | corrupt | help");
#else
  Serial.println("  commands: on | off | hb | state | id | peers | resync <id> | "
                 "test | again | older | corrupt | help");
#endif
}

static void command_local(bool on) {
#if defined(ROLE_COMMANDER)
  load_on = on;
  owner = 0xFF;
  drive_gate();
  Serial.printf("  STATE %s (local console)\n", load_on ? "ON" : "OFF");
  broadcast_state();
#else
  uint8_t v = on ? 1 : 0;
  send_msg(ID_COMMANDER, MSG_COMMAND, &v, 1);
#endif
}

static void poll_console() {
  static char line[64];
  static size_t n = 0;
  while (Serial.available()) {
    int c = Serial.read();
    if (c == '\r') continue;
    if (c != '\n') {
      if (n + 1 < sizeof line) line[n++] = (char)c;
      continue;
    }
    line[n] = 0;
    n = 0;

    if (!strcmp(line, "help") || !strcmp(line, "?")) { print_help(); }
    else if (!strcmp(line, "on")) { command_local(true); }
    else if (!strcmp(line, "off")) { command_local(false); }
    else if (!strcmp(line, "id") || !strcmp(line, "mac")) { print_self(); }
    else if (!strcmp(line, "peers")) { print_peers(); }
#if defined(ROLE_COMMANDER)
    else if (!strcmp(line, "list")) { print_list(); }
    else if (!strcmp(line, "status")) {
      long left = -1;
      if (load_on && owner != 0xFF && peers[owner].last_ok_ms) {
        long elapsed = (long)(millis() - peers[owner].last_ok_ms);
        left = (long)LEASE_MS - elapsed;
        if (left < 0) left = 0;
      }
      Serial.printf("  load=%s owner=%s lease=%lds\n", load_on ? "ON" : "OFF",
                    (owner == 0xFF) ? "none" : "remote", left / 1000);
      uint8_t n = 0, en = 0;
      for (uint8_t id = 1; id <= ID_MAX; id++) {
        if (!peers[id].used) continue;
        n++;
        if (enabled_ok[id]) en++;
      }
      Serial.printf("  remotes known=%u enabled=%u\n", n, en);
      print_list();
    }
    else if (!strncmp(line, "status ", 7)) {
      int id = atoi(line + 7);
      if (id < 1 || id > ID_MAX) { Serial.println("  status [id]"); }
      else if (!peers[id].used) { Serial.printf("  id=%u: never heard\n", id); }
      else {
        Peer &p = peers[id];
        Serial.printf("  id=%u enabled=%s bound=%d last-ctr=%lu age=%lus rejects=%u\n",
                      id, enabled_ok[id] ? "yes" : "no", p.bound,
                      (unsigned long)p.last_accepted,
                      (unsigned long)(p.last_ok_ms ? (millis() - p.last_ok_ms) / 1000 : 0),
                      p.rejects);
      }
    }
    else if (!strcmp(line, "toggle")) { command_local(!load_on); }
    else if (!strncmp(line, "enable ", 7)) {
      int id = atoi(line + 7);
      if (id >= 1 && id <= ID_MAX) {
        char k[8]; snprintf(k, sizeof k, "e%u", id);
        prefs.putUChar(k, 1); enabled_ok[id] = true;
        Serial.printf("  id=%u enabled\n", id);
      } else Serial.println("  enable <id>");
    }
    else if (!strncmp(line, "disable ", 8)) {
      int id = atoi(line + 8);
      if (id >= 1 && id <= ID_MAX) {
        char k[8]; snprintf(k, sizeof k, "e%u", id);
        prefs.putUChar(k, 0); enabled_ok[id] = false;
        Serial.printf("  id=%u disabled (its commands are ignored; it still shows in list)\n", id);
      } else Serial.println("  disable <id>");
    }
    else if (!strncmp(line, "forget ", 7)) {
      int id = atoi(line + 7);
      if (id >= 1 && id <= ID_MAX) forget((uint8_t)id);
      else Serial.println("  forget <id>");
    }
#endif
    else if (!strcmp(line, "test")) {
      uint8_t tag[TAG_LEN];
      kat_vector(tag);
      char hex[2 * TAG_LEN + 1];
      hexdump(hex, sizeof hex, tag, TAG_LEN);
      Serial.printf("  kat tag=%s\n", hex);
    }
    else if (!strncmp(line, "resync ", 7)) {
      int id = atoi(line + 7);
      if (id > 0 && id <= ID_MAX) send_resync_req((uint8_t)id);
      else Serial.println("  resync <id> with 1..15");
    }
    else if (!strcmp(line, "again")) {
      if (!last_len) { Serial.println("  nothing sent yet"); }
      else {
        Serial.printf("  again: re-sending %u bytes unchanged (the receiver must "
                      "reject it as stale)\n", (unsigned)last_len);
        esp_now_send(last_mac, last_wire, last_len);
      }
    }
    else if (!strcmp(line, "older")) {
      if (!prev_len) { Serial.println("  only one frame sent so far"); }
      else {
        Serial.printf("  older: re-sending the PREVIOUS frame unchanged -- its "
                      "counter is now behind the receiver's, so it must be "
                      "rejected as stale\n");
        esp_now_send(prev_mac, prev_wire, prev_len);
      }
    }
    else if (!strcmp(line, "corrupt")) {
      if (!last_len) { Serial.println("  nothing sent yet"); }
      else {
        uint8_t bad[MAX_FRAME];
        memcpy(bad, last_wire, last_len);
        bad[HDR_LEN] ^= 0x01;              // flip one payload bit, keep the tag
        Serial.printf("  corrupt: re-sending with payload byte 0 flipped (the "
                      "receiver must reject the tag)\n");
        esp_now_send(last_mac, bad, last_len);
      }
    }
    else if (!strcmp(line, "hb")) {
#if defined(ROLE_REMOTE)
      send_msg(ID_COMMANDER, MSG_HEARTBEAT, nullptr, 0);
#else
      Serial.println("  hb is a remote command");
#endif
    }
    else if (!strcmp(line, "status")) {
#if defined(ROLE_COMMANDER)
      Serial.println("  status is the commander's view; see 'list'");
#else
      Serial.printf("  commander state: %s\n",
                    have_state ? (commander_state ? "ON" : "OFF") : "unknown");
      print_self();
#endif
    }
    else if (!strcmp(line, "state")) {
#if defined(ROLE_COMMANDER)
      Serial.printf("  STATE %s owner=%u\n", load_on ? "ON" : "OFF", owner);
#else
      Serial.printf("  commander state: %s\n",
                    have_state ? (commander_state ? "ON" : "OFF") : "unknown");
#endif
      print_self();
      print_peers();
    }
    else if (line[0]) { Serial.printf("  ? '%s' (try help)\n", line); }
  }
}

// ------------------------------------------------------------------ setup --

void setup() {
#if defined(ROLE_COMMANDER)
  pinMode(PIN_GATE, OUTPUT);
  digitalWrite(PIN_GATE, LOW);      // fail-safe, before anything else
#endif

  Serial.begin(115200);
  delay(300);
  Serial.printf("\nespnow %s — build %s %s\n", ROLE_NAME, __DATE__, __TIME__);

  prefs.begin("ssr", false);
  counter_reserve();                 // reserve this boot's block up front

  WiFi.mode(WIFI_STA);
  WiFi.disconnect();
  esp_wifi_set_channel(WIFI_CHANNEL, WIFI_SECOND_CHAN_NONE);
  if (esp_now_init() != ESP_OK) {
    Serial.println("  FATAL: esp_now_init failed");
    return;
  }
  esp_now_register_send_cb(on_sent);
  esp_now_register_recv_cb(on_recv);
  print_self();                      // after the interface is up: before it,
                                     // esp_wifi_get_mac() answers 00:00:00:00:00:00

  // Peers learned at run time are remembered in NVS, so a commander reboot does
  // not go deaf-and-dumb until the next heartbeat from each remote.
  for (uint8_t id = 0; id <= ID_MAX; id++) {
    char ek[8];
    snprintf(ek, sizeof ek, "e%u", id);
    enabled_ok[id] = prefs.isKey(ek) ? (prefs.getUChar(ek, 1) != 0) : true;
  }
  for (uint8_t id = 1; id <= ID_MAX; id++) {
    char k[8];
    snprintf(k, sizeof k, "m%u", id);
    if (!prefs.isKey(k) || prefs.getBytesLength(k) != 6) continue;
    uint8_t mac[6];
    prefs.getBytes(k, mac, 6);
    Peer *p = peer_by_id(id);
    if (p && peer_set_mac(*p, mac)) {
      Serial.printf("  restored peer id=%u mac=%02X:%02X:%02X:%02X:%02X:%02X\n",
                    id, mac[0], mac[1], mac[2], mac[3], mac[4], mac[5]);
    }
  }

#if defined(ROLE_REMOTE)
  {
    esp_now_peer_info_t peerinfo = {};
    memcpy(peerinfo.peer_addr, PEER_MAC, 6);
    peerinfo.channel = WIFI_CHANNEL;
    peerinfo.encrypt = false;
    if (!esp_now_is_peer_exist(PEER_MAC)) esp_now_add_peer(&peerinfo);
    Serial.printf("  commander peer %02X:%02X:%02X:%02X:%02X:%02X added\n",
                  PEER_MAC[0], PEER_MAC[1], PEER_MAC[2],
                  PEER_MAC[3], PEER_MAC[4], PEER_MAC[5]);
  }
#endif

  {
    uint8_t tag[TAG_LEN];
    kat_vector(tag);
    char hex[2 * TAG_LEN + 1];
    hexdump(hex, sizeof hex, tag, TAG_LEN);
    Serial.printf("  kat tag=%s  (tools/espnow_check.py --kat must print the same)\n", hex);
  }

  Serial.println("  ready");
  print_help();
}

// ------------------------------------------------------------------- loop --

void loop() {
  poll_console();
  drain_tx();

  uint32_t now = millis();

#if defined(ROLE_REMOTE)
  static uint32_t last_hb = 0;
  static bool booted = false;
  if (!booted && now > 1500) {        // announce, do not wait a full period
    booted = true;
    last_hb = now;
    Serial.println("  heartbeat (boot)");
    send_msg(ID_COMMANDER, MSG_HEARTBEAT, nullptr, 0);
  } else if (now - last_hb >= HEARTBEAT_MS) {
    last_hb = now;
    Serial.println("  heartbeat (15 min tick)");
    send_msg(ID_COMMANDER, MSG_HEARTBEAT, nullptr, 0);
  }
#else
  if (load_on && owner != 0xFF) {
    Peer &p = peers[owner];
    if (p.used && (now - p.last_ok_ms) > LEASE_MS) {
      load_on = false;
      owner = 0xFF;
      drive_gate();
      Serial.printf("  STATE OFF (lease expired: no fresh frame for %lu s)\n",
                    (unsigned long)(LEASE_MS / 1000));
      broadcast_state();
    }
  }
#endif

  delay(5);
}
