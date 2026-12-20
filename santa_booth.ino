// Santa Booth - Arduino Uno + Sensor Shield V5.2
// Naughty-or-Nice Judge, hardware side.
//
// WIRING (each shield pin row = G / V / S):
//   Buzzer:        row 8 (G, V, S)
//   Ultrasonic:    VCC -> V, GND -> G, TRIG -> S of row 7, ECHO -> S of row 4
//   LCD 1602 I2C:  shield IIC header: GND, 5V, SDA, SCL
//   3 RED LEDs:    S of rows 9, 10, 12
//   3 GREEN LEDs:  S of rows 2, 5, 6
//   Each LED: shield S pin -> resistor (220-1k ohm) -> LONG leg; SHORT leg -> breadboard GND rail -> any shield G
//   (Pins 3 and 11 avoided on purpose: tone() interferes with them.)
//
// Library: "LiquidCrystal I2C" by Frank de Brabander. If the LCD is blank, turn the
// blue contrast screw, or change 0x27 to 0x3F below.

#include <Wire.h>
#include <LiquidCrystal_I2C.h>

const int TRIG = 7, ECHO = 4, BUZZ = 8;
const int REDS[3]   = {9, 10, 12};
const int GREENS[3] = {2, 5, 6};

const int TRIGGER_CM = 80;                 // someone closer than this...
const unsigned long HOLD_MS = 1000;        // ...for this long = judge them
const unsigned long COOLDOWN_MS = 15000;   // wait between judgments
const unsigned long JUDGE_TIMEOUT_MS = 60000; // give up if the laptop never answers

LiquidCrystal_I2C lcd(0x27, 16, 2);
unsigned long nearSince = 0, lastTrigger = 0;
bool judging = false;

// ---------- lights ----------
void lights(bool red, bool green) {
  for (int i = 0; i < 3; i++) { digitalWrite(REDS[i], red); digitalWrite(GREENS[i], green); }
}

void allOff() { lights(false, false); }

void twinkle() {            // idle: red and green take turns, like tree lights
  bool phase = (millis() / 600) % 2;
  for (int i = 0; i < 3; i++) {
    digitalWrite(REDS[i],   (i % 2) == phase);
    digitalWrite(GREENS[i], (i % 2) != phase);
  }
}

void chase() {              // judging: one light runs around all six
  int step = (millis() / 120) % 6;
  allOff();
  if (step < 3) digitalWrite(REDS[step], HIGH);
  else          digitalWrite(GREENS[step - 3], HIGH);
}

void flash(bool red, int times) {
  for (int i = 0; i < times; i++) {
    lights(red, !red); delay(150);
    allOff();          delay(100);
  }
  lights(red, !red);   // stay on in the verdict color
}

// ---------- sound ----------
void jingleBells() {   // E E E, E E E, E G C D E
  int notes[] = {659,659,659,0,659,659,659,0,659,784,523,587,659};
  int durs[]  = {150,150,300,50,150,150,300,50,150,150,200,100,400};
  for (int i = 0; i < 13; i++) { if (notes[i]) tone(BUZZ, notes[i], durs[i]); delay(durs[i] + 40); }
}

void merryChristmas() {   // "We Wish You a Merry Christmas" (traditional carol, public domain)
  const int N_D4=294, N_E4=330, N_FS4=370, N_G4=392, N_A4=440, N_B4=494, N_C5=523;
  int notes[] = {N_D4, N_G4,N_G4,N_A4,N_G4,N_FS4, N_E4,N_E4, N_E4, N_A4,N_A4,N_B4,N_A4,N_G4, N_FS4,N_D4, N_D4, N_B4,N_B4,N_C5,N_B4,N_A4, N_G4,N_E4, N_D4,N_D4, N_E4,N_A4,N_FS4, N_G4};
  int durs[]  = {300,300,150,150,150,150,300,300,300,300,150,150,150,150,300,300,300,300,150,150,150,150,300,300,150,150,300,300,300,600};
  for (int i = 0; i < 30; i++) { tone(BUZZ, notes[i], durs[i] * 0.9); delay(durs[i] + 20); }
}

void sadTrombone() {
  int notes[] = {392, 370, 349, 330};
  for (int i = 0; i < 4; i++) { tone(BUZZ, notes[i], i == 3 ? 900 : 400); delay(i == 3 ? 950 : 450); }
}

// ---------- screen ----------
void idleScreen() {
  lcd.clear(); lcd.print(" SANTA'S COURT ");
  lcd.setCursor(0, 1); lcd.print("Step up 2 judge");
}

// ---------- sensor ----------
long distanceCm() {
  digitalWrite(TRIG, LOW);  delayMicroseconds(2);
  digitalWrite(TRIG, HIGH); delayMicroseconds(10);
  digitalWrite(TRIG, LOW);
  long us = pulseIn(ECHO, HIGH, 30000);
  return us == 0 ? 999 : us / 58;
}

// ---------- verdict ----------
void showVerdict(String msg) {
  // msg = "N,23,Coal for you", "G,87,Peak elf vibes" or "S,85,Smile = 85/100!"
  int c1 = msg.indexOf(','), c2 = msg.indexOf(',', c1 + 1);
  if (c1 < 0 || c2 < 0) return;
  bool naughty = msg.charAt(0) == 'N';
  String score = msg.substring(c1 + 1, c2);
  String text  = msg.substring(c2 + 1);

  lcd.clear();
  lcd.print(naughty ? "NAUGHTY " : "NICE!   "); lcd.print(score); lcd.print("/100");
  lcd.setCursor(0, 1); lcd.print(text);

  flash(naughty, 6);
  if (naughty) sadTrombone();
  else if (msg.charAt(0) == 'S') merryChristmas();
  else jingleBells();
  delay(6000);

  judging = false;
  idleScreen();
}

void setup() {
  pinMode(TRIG, OUTPUT); pinMode(ECHO, INPUT); pinMode(BUZZ, OUTPUT);
  for (int i = 0; i < 3; i++) { pinMode(REDS[i], OUTPUT); pinMode(GREENS[i], OUTPUT); }
  Serial.begin(9600);
  lcd.init(); lcd.backlight();
  idleScreen();
  flash(false, 2); flash(true, 2); allOff();   // startup self-test: green then red
}

void loop() {
  if (Serial.available()) {
    String msg = Serial.readStringUntil('\n');
    msg.trim();
    if (msg == "J") {                  // laptop camera saw a face: show "judging..."
      judging = true; lastTrigger = millis();
      lcd.clear(); lcd.print("Santa is"); lcd.setCursor(0, 1); lcd.print("judging you...");
    } else if (msg.length() > 2) showVerdict(msg);
  }

  if (judging && millis() - lastTrigger > JUDGE_TIMEOUT_MS) {
    judging = false;               // laptop never answered: reset instead of hanging
    idleScreen();
  }

  if (judging) { chase(); delay(20); return; }

  twinkle();

  long d = distanceCm();
  if (d < TRIGGER_CM) {
    if (nearSince == 0) nearSince = millis();
    if (millis() - nearSince > HOLD_MS && millis() - lastTrigger > COOLDOWN_MS) {
      Serial.println("T");
      lastTrigger = millis(); nearSince = 0; judging = true;
      lcd.clear(); lcd.print("Santa is"); lcd.setCursor(0, 1); lcd.print("judging you...");
    }
  } else {
    nearSince = 0;
  }
  delay(60);
}
