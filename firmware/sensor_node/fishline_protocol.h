// Fish Fillet QC Line — serial protocol v2 framing (shared by both nodes).
// SOURCE: firmware/common/fishline_protocol.h — tools/gen_firmware_config.py copies it into each sketch.
// Frame: $<seq>,<TYPE>[,arg...]*<XX>\n   XX = XOR of the bytes between '$' and '*' (2 hex digits).
// Duplicate seq -> the previous reply is re-sent without acting again. Lower seq -> NAK out_of_order.
// seq 0 is reserved for HB (Pi -> node) and ST (node status reply); node events use their own counter.
#pragma once
#include <Arduino.h>

#define PROTO_VERSION 2
#define FW_VERSION "3.1.0"
#define MAX_LINE 96
#define MAX_ARGS 8

static char rxBuf[MAX_LINE];
static uint8_t rxLen = 0;
static bool rxOverflow = false;
static char lastReply[MAX_LINE];
static uint16_t lastSeq = 0;
static uint16_t nodeSeq = 0;

static uint8_t xorSum(const char *s, size_t n) {
  uint8_t x = 0;
  for (size_t i = 0; i < n; i++) x ^= (uint8_t)s[i];
  return x;
}

// Builds "$<seq>,<body>*XX\n" into out (MAX_LINE) and writes it.
static void sendFrame(uint16_t seq, const char *body, char *keep = nullptr) {
  char inner[MAX_LINE];
  int n = snprintf(inner, sizeof(inner), "%u,%s", seq, body);
  if (n < 0 || n >= (int)sizeof(inner)) return;
  char out[MAX_LINE + 6];
  snprintf(out, sizeof(out), "$%s*%02X\n", inner, xorSum(inner, strlen(inner)));
  Serial.print(out);
  if (keep) strncpy(keep, out, MAX_LINE - 1);
}

static void sendEvent(const char *body) {          // unsolicited frame with the node's own counter
  nodeSeq = nodeSeq % 65535 + 1;
  sendFrame(nodeSeq, body);
}

// Returns argc (>= 2) and fills argv for a valid frame, 0 otherwise. Modifies line in place.
static int parseFrame(char *line, char **argv, uint16_t *seq) {
  size_t len = strlen(line);
  if (len < 6 || line[0] != '$' || line[len - 3] != '*') return 0;
  line[len - 3] = 0;
  char *body = line + 1;
  uint8_t want = (uint8_t)strtoul(line + len - 2, nullptr, 16);
  if (xorSum(body, strlen(body)) != want) return 0;
  int argc = 0;
  for (char *tok = strtok(body, ","); tok && argc < MAX_ARGS; tok = strtok(nullptr, ",")) argv[argc++] = tok;
  if (argc < 2) return 0;
  *seq = (uint16_t)strtoul(argv[0], nullptr, 10);
  return argc;
}

// Reads Serial without blocking; returns a complete line (without '\n') or nullptr.
static char *readLine() {
  while (Serial.available()) {
    char c = Serial.read();
    if (c == '\r') continue;
    if (c == '\n') {
      bool bad = rxOverflow;
      rxBuf[rxLen] = 0;
      rxLen = 0;
      rxOverflow = false;
      if (!bad) return rxBuf;
      continue;
    }
    if (rxLen < MAX_LINE - 1) rxBuf[rxLen++] = c;
    else rxOverflow = true;                     // drop the whole over-long line
  }
  return nullptr;
}

// STOP/OFF commands are idempotent: a retransmitted safe-state command must never be refused
// as out_of_order (that would leave the belt running).
static bool isSafeCommand(int argc, char **argv) {
  return argc >= 3 && (!strcmp(argv[2], "STOP") || !strcmp(argv[2], "OFF"));
}

static void relayWrite(int pin, bool on, bool activeLow) {
  digitalWrite(pin, (on != activeLow) ? HIGH : LOW);
}
