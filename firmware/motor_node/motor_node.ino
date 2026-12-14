// Fish Fillet QC Line — MOTOR NODE (Arduino Uno R3)
// Belt: Autonics A6K-G264 stepper via a step/direction driver. Chute: servo, open loop.
// Inspection-light relay. All pins/limits come from config_generated.h.
//
// NO CHUTE POSITION FEEDBACK: "chute=FRESH" means commanded there and CHUTE_TRAVEL_MS has passed.
// It does not prove the chute moved. A jam or dead servo is invisible to this code.
//
// Local safety rules (enforced here no matter what the Pi sends):
//  - belt FWD only after a chute command has finished its travel time
//  - chute moves only while the belt is stopped
//  - heartbeat lost (no frame for NODE_TIMEOUT_MS after the first HB) -> belt stop, light off,
//    servo holds; latched until the next HELLO
//  - one belt run is cut at MAX_BELT_RUN_MS; light is cut at LIGHT_MAX_ON_MS
// Hardware E-STOP must remove motor and servo power directly; this code is not the E-STOP.
//
// UNCONFIRMED HARDWARE: driver model and wiring. Pulses come from tone() (Timer2), so they do not
// disturb Servo.h (Timer1). The driver must be set to 1-pulse input: CW = step, CCW = direction.
#include <Servo.h>
#include <EEPROM.h>
#include <avr/wdt.h>
#include "config_generated.h"
#include "fishline_protocol.h"

const char *POS_NAME[3] = {"FRESH", "REVIEW", "SPOILED"};

Servo chute;
bool beltFwd = false, lightOn = false, moving = false, hbSeen = false, hbLost = false;
unsigned long beltStart = 0, lightStart = 0, moveStart = 0, lastRx = 0, lastBlink = 0, rampAt = 0;
unsigned int stepHz = 0;
unsigned int targetHz = BELT_STEP_HZ;  // run-time rate from "BELT,FWD,<hz>"; BELT_STEP_HZ when absent
#define MAX_RUN_HZ 4000
int moveTarget = -1;
int chutePos = -1;         // last finished command; -1 = none since boot, so the servo stays detached
uint16_t bootId = 0;

bool estopActive() {
#if PIN_ESTOP_SENSE >= 0
  return digitalRead(PIN_ESTOP_SENSE) == HIGH;          // pulled up: open wire reads stopped
#else
  return false;
#endif
}

void drive(bool fwd) {
  if (fwd) {
    digitalWrite(PIN_DIR, FWD_DIR_HIGH ? HIGH : LOW);
    digitalWrite(PIN_HOLD_OFF, LOW);                    // driver needs HOLD OFF low for over 1 ms before pulses
    delay(2);
    stepHz = BELT_START_HZ < targetHz ? BELT_START_HZ : targetHz;
    tone(PIN_STEP, stepHz);
    rampAt = millis();
  } else {
    noTone(PIN_STEP);
    digitalWrite(PIN_STEP, LOW);
    stepHz = 0;
  }
  beltFwd = fwd;
}

void rampBelt(unsigned long now) {                      // a stepper stalls if started at full rate
  if (!beltFwd || stepHz >= targetHz || now - rampAt < 10) return;
  rampAt = now;
  unsigned long span = targetHz > BELT_START_HZ ? targetHz - BELT_START_HZ : 0;
  unsigned long next = (unsigned long)stepHz + span * 10UL / BELT_RAMP_MS + 1;
  stepHz = next > targetHz ? targetHz : next;
  tone(PIN_STEP, stepHz);
}

void light(bool on) {
  relayWrite(PIN_LIGHT, on, LIGHT_ACTIVE_LOW);
  lightOn = on;
  if (on) lightStart = millis();
}

void safeOutputs() {   // servo is NOT moved: it holds where it is
  drive(false);
  digitalWrite(PIN_HOLD_OFF, HIGH);                     // motor is stopped: release it so a jam can be cleared by hand
  light(false);
}

void sendStatus() {
  char body[MAX_LINE];
  snprintf(body, sizeof(body), "ST,belt=%s,chute=%s,light=%d,hb_lost=%d,up=%lu,estop=%d,boot=%u",
           beltFwd ? "FWD" : "STOP", moving ? "MOVING" : (chutePos >= 0 ? POS_NAME[chutePos] : "NONE"),
           lightOn, hbLost, millis() / 1000UL, estopActive(), bootId);
  sendFrame(0, body);
}

// returns nullptr on success or a NAK reason
const char *execute(const char *type, int argc, char **argv) {
  if (hbLost) return "hb_lost";
  if (!strcmp(type, "BELT") && argc >= 3) {
    if (!strcmp(argv[2], "STOP")) { drive(false); return nullptr; }
    if (!strcmp(argv[2], "FWD")) {
      if (estopActive()) return "estop";
      if (moving || chutePos < 0) return "chute_not_ready";
      long hz = argc >= 4 ? atol(argv[3]) : BELT_STEP_HZ;
      if (hz < 31 || hz > MAX_RUN_HZ) return "bad_speed";   // tone() floor; above this the loop starves
      targetHz = (unsigned int)hz;
      drive(true);
      beltStart = millis();
      return nullptr;
    }
    return "bad_arg";
  }
  if (!strcmp(type, "CHUTE") && argc >= 4) {  // CHUTE,<FRESH|REVIEW|SPOILED>,<angle 0-180>: the Pi owns the angles
    int t = -1;
    for (int i = 0; i < 3; i++) if (!strcmp(argv[2], POS_NAME[i])) t = i;
    char *end;
    long angle = strtol(argv[3], &end, 10);
    if (t < 0 || *end || end == argv[3] || angle < 0 || angle > 180) return "bad_arg";
    if (beltFwd) return "belt_running";
    chute.write((int)angle);                 // set the pulse first so attach() never emits the 90° default
    if (!chute.attached()) chute.attach(PIN_SERVO);
    moving = true;
    moveTarget = t;
    moveStart = millis();
    return nullptr;
  }
  if (!strcmp(type, "LIGHT") && argc >= 3) {
    light(!strcmp(argv[2], "ON"));
    return nullptr;
  }
  return "unknown";
}

void handle(char *line) {
  char *argv[MAX_ARGS];
  uint16_t seq;
  int argc = parseFrame(line, argv, &seq);
  if (!argc) return;                       // bad frame: ignored, Pi retries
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
    safeOutputs();
    lastSeq = 0;
    hbSeen = hbLost = false;
    snprintf(body, sizeof(body), "HELLO,fw=motor,ver=%s,proto=%d,cfg=%s,boot=%u", FW_VERSION, PROTO_VERSION,
             CONFIG_HASH, bootId);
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
  // outputs to their safe level BEFORE enabling them (avoids a relay click / belt twitch at boot)
  relayWrite(PIN_LIGHT, false, LIGHT_ACTIVE_LOW);
  pinMode(PIN_LIGHT, OUTPUT);
  digitalWrite(PIN_STEP, LOW);
  digitalWrite(PIN_DIR, LOW);
  digitalWrite(PIN_HOLD_OFF, HIGH);
  pinMode(PIN_STEP, OUTPUT);
  pinMode(PIN_DIR, OUTPUT);
  pinMode(PIN_HOLD_OFF, OUTPUT);
  drive(false);
#if PIN_ESTOP_SENSE >= 0
  pinMode(PIN_ESTOP_SENSE, INPUT_PULLUP);
#endif
  pinMode(LED_BUILTIN, OUTPUT);
  Serial.begin(115200);
  bootId = (uint16_t)(EEPROM.read(0) | (EEPROM.read(1) << 8)) + 1;     // boot counter -> reboot detection
  EEPROM.update(0, bootId & 0xFF);
  EEPROM.update(1, bootId >> 8);
  char body[24];
  snprintf(body, sizeof(body), "EVT,BOOT,%u", bootId);
  sendEvent(body);
  wdt_enable(WDTO_2S);     // genuine Uno (optiboot) handles WDT resets; a hang -> reboot -> safe outputs + new boot id
}

void loop() {
  char *line = readLine();
  if (line) handle(line);
  unsigned long now = millis();       // after handle(): handle() stamps lastRx/beltStart/... with millis()

  if (hbSeen && !hbLost && now - lastRx > NODE_TIMEOUT_MS) {
    hbLost = true;
    safeOutputs();
    sendEvent("EVT,HB_LOST");
  }
  rampBelt(now);
  if (beltFwd && now - beltStart > MAX_BELT_RUN_MS) { drive(false); sendEvent("EVT,BELT_LIMIT"); }
  if (lightOn && now - lightStart > LIGHT_MAX_ON_MS) { light(false); sendEvent("EVT,LIGHT_LIMIT"); }
  if (estopActive() && beltFwd) drive(false);
  wdt_reset();
  if (moving && now - moveStart >= CHUTE_TRAVEL_MS) {
    char body[56];
    moving = false;
    chutePos = moveTarget;
    // read back what the Servo library is really putting out on the pin (pulse width, attached, pin)
    snprintf(body, sizeof(body), "EVT,CHUTE,%s,%lu,us=%d,att=%d,pin=%d", POS_NAME[moveTarget], now - moveStart,
             chute.readMicroseconds(), chute.attached() ? 1 : 0, PIN_SERVO);
    sendEvent(body);
  }
  if (now - lastBlink > (hbLost ? 150UL : 500UL)) { lastBlink = now; digitalWrite(LED_BUILTIN, !digitalRead(LED_BUILTIN)); }
}
