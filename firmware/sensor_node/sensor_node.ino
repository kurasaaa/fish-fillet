// Fish Fillet QC Line — SENSOR NODE (Arduino Uno)
// MQ-137 + TGS2603 through an ADS1115 (or A0-A3), VOC fan relay. Sends RAW millivolts only;
// every conversion, validity check and threshold lives on the Pi (fishline/voc.py) so there is
// one copy of those constants. -1 is sent for a channel whose ADC did not answer.
// Heater warm-up is NOT handled here: the heaters are powered with the node and the Pi waits
// voc.warmup_min of node uptime before inspections.
// Heartbeat lost -> fan to its fault state, sampling stopped; latched until HELLO.
// Requires library "Adafruit ADS1X15".
#include <Wire.h>
#include <EEPROM.h>
#include <Adafruit_ADS1X15.h>
#include "config_generated.h"
#include "fishline_protocol.h"

const int CH[N_CHANNELS] = CHANNELS;     // 0-3 = ADS1115 channel, 100-103 = A0-A3
Adafruit_ADS1115 ads;
bool adsOk = false, usesAds = false;
bool fanOn = false, hbSeen = false, hbLost = false;
unsigned long lastRx = 0, lastBlink = 0;
uint16_t bootId = 0;

struct { bool active; int n, i; unsigned long interval, next; char token[12]; } smp = {false, 0, 0, 0, 0, ""};

void fan(bool on) { relayWrite(PIN_FAN, on, FAN_ACTIVE_LOW); fanOn = on; }

const int ADC_AVG = 64;     // built-in ADC steps are 4.9 mV; averaging resolves changes smaller than one step

long readMv(int code) {
  if (code < 100) {
    if (!adsOk) return -1;
    int16_t raw = ads.readADC_SingleEnded(code);
    if (Wire.getWireTimeoutFlag()) { Wire.clearWireTimeoutFlag(); return -1; }   // I2C fault at run time
    return lround(ads.computeVolts(raw) * 1000.0);
  }
  int pin = A0 + (code - 100);
  analogRead(pin);                       // first conversion after a channel switch is unreliable
  long sum = 0;
  for (int i = 0; i < ADC_AVG; i++) sum += analogRead(pin);
  return lround(sum * (5000.0 / 1023.0) / ADC_AVG);     // assumes 5.0 V AREF (default): the board's own 5 V rail
}

void sendStatus() {
  char body[MAX_LINE];
  snprintf(body, sizeof(body), "ST,fan=%d,hb_lost=%d,up=%lu,adc=%s,sampling=%d,boot=%u", fanOn, hbLost, millis() / 1000UL,
           usesAds ? (adsOk ? "ok" : "fail") : "internal", smp.active, bootId);
  sendFrame(0, body);
}

const char *execute(const char *type, int argc, char **argv) {
  if (hbLost) return "hb_lost";
  if (!strcmp(type, "FAN") && argc >= 3) { fan(!strcmp(argv[2], "ON")); return nullptr; }
  if (!strcmp(type, "SAMPLE") && argc >= 5) {
    if (smp.active) return "busy";
    smp.n = atoi(argv[2]);
    smp.interval = strtoul(argv[3], nullptr, 10);
    if (smp.n < 1 || smp.n > 500 || smp.interval < 20) return "bad_arg";
    strncpy(smp.token, argv[4], sizeof(smp.token) - 1);
    smp.token[sizeof(smp.token) - 1] = 0;
    smp.i = 0;
    smp.next = millis();
    smp.active = true;
    return nullptr;
  }
  return "unknown";
}

void handle(char *line) {
  char *argv[MAX_ARGS];
  uint16_t seq;
  int argc = parseFrame(line, argv, &seq);
  if (!argc) return;
  lastRx = millis();
  const char *type = argv[1];
  char body[MAX_LINE];
  if (seq == 0 && strcmp(type, "HB")) return;      // seq 0 is only valid for HB
  if (seq == 0) {
    hbSeen = true;
    if (!hbLost) sendStatus();
    return;
  }
  if (!strcmp(type, "HELLO")) {           // new Pi session: start from a safe state
    fan(false);
    smp.active = false;
    lastSeq = 0;
    hbSeen = hbLost = false;
    snprintf(body, sizeof(body), "HELLO,fw=sensor,ver=%s,proto=%d,cfg=%s,boot=%u,adc=%s", FW_VERSION, PROTO_VERSION,
             CONFIG_HASH, bootId, usesAds ? (adsOk ? "ok" : "fail") : "internal");
    sendFrame(seq, body);
    return;
  }
  if (seq == lastSeq) { Serial.print(lastReply); return; }
  if (seq < lastSeq && lastSeq - seq < 30000 && !isSafeCommand(argc, argv)) {
    snprintf(body, sizeof(body), "NAK,%s,out_of_order", type);
    sendFrame(seq, body);
    return;
  }
  if (seq > lastSeq || lastSeq - seq >= 30000) lastSeq = seq;
  const char *reason = execute(type, argc, argv);
  if (reason) snprintf(body, sizeof(body), "NAK,%s,%s", type, reason);
  else snprintf(body, sizeof(body), "ACK,%s", type);
  sendFrame(seq, body, lastReply);
}

void setup() {
  relayWrite(PIN_FAN, false, FAN_ACTIVE_LOW);
  pinMode(PIN_FAN, OUTPUT);
  pinMode(LED_BUILTIN, OUTPUT);
  Serial.begin(115200);
  for (int i = 0; i < N_CHANNELS; i++) if (CH[i] < 100) usesAds = true;
  if (usesAds) {
    Wire.begin();
    Wire.setWireTimeout(3000, true);     // a stuck I2C bus must not freeze the node (no AVR WDT here: CH340
                                         // clones often have the old bootloader, which boot-loops on WDT reset)
    adsOk = ads.begin();                 // 0x48
    ads.setGain(GAIN_TWOTHIRDS);         // +/-6.144 V full scale; inputs must still stay <= VDD + 0.3 V
  }
  bootId = (uint16_t)(EEPROM.read(0) | (EEPROM.read(1) << 8)) + 1;
  EEPROM.update(0, bootId & 0xFF);
  EEPROM.update(1, bootId >> 8);
  char body[24];
  snprintf(body, sizeof(body), "EVT,BOOT,%u", bootId);
  sendEvent(body);
}

void loop() {
  char *line = readLine();
  if (line) handle(line);
  unsigned long now = millis();       // after handle(): handle() stamps lastRx/beltStart/... with millis()

  if (hbSeen && !hbLost && now - lastRx > NODE_TIMEOUT_MS) {
    hbLost = true;
    smp.active = false;
    fan(FAN_FAULT_ON);
    sendEvent("EVT,HB_LOST");
  }
  if (smp.active && (long)(now - smp.next) >= 0) {
    smp.next += smp.interval;
    smp.i++;
    char body[MAX_LINE];
    int n = snprintf(body, sizeof(body), "S,%s,%d,%lu", smp.token, smp.i, now);
    for (int c = 0; c < N_CHANNELS && n > 0 && n < (int)sizeof(body); c++)
      n += snprintf(body + n, sizeof(body) - n, ",%ld", readMv(CH[c]));
    sendEvent(body);
    if (smp.i >= smp.n) {
      smp.active = false;
      snprintf(body, sizeof(body), "EVT,SAMPLE_DONE,%s", smp.token);
      sendEvent(body);
    }
  }
  if (now - lastBlink > (hbLost ? 150UL : 500UL)) { lastBlink = now; digitalWrite(LED_BUILTIN, !digitalRead(LED_BUILTIN)); }
}
