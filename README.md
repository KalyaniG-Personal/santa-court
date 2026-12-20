# 🎅 Santa's Court: The AI Naughty-or-Nice Judge

**Step up to the booth. An AI Santa judges you live, gives you a verdict, a roast and a niceness score, and never saves your photo.**

Built in one day at [Sundai Club](https://www.sundai.foundation/) (Christmas hardware hack, TQ Hacker House, Cambridge).

## How it works

1. An ultrasonic sensor notices someone stepping up (or press Enter).
2. A webcam snaps one photo, **kept in memory only**, never written to disk or uploaded anywhere except the vision model.
3. A vision model judges your outfit, props and vibe: **NAUGHTY or NICE**, a score out of 100, three pieces of "evidence" and a sentence.
4. The booth announces it with a red or green LED flash, Jingle Bells or a sad trombone, an LCD verdict, and Santa's voice.

## Run it (laptop only, no hardware needed)

```bash
git clone https://github.com/KalyaniG-Personal/santa-court.git
cd santa-court
python3 -m venv venv && source venv/bin/activate
pip install -r requirements.txt

# Free: a GitHub token with the "Models: read-only" permission
export GITHUB_TOKEN=github_pat_...
# (or, with Claude: export ANTHROPIC_API_KEY=sk-ant-...)

OUTPUTS=screen,speaker python3 naughty_nice_judge.py
```

Look at the camera for a second and Santa judges you. (Prefer a key press? Add `TRIGGER=enter`.)

## Full booth (Arduino)

| Part | Sensor Shield V5.2 pin |
|---|---|
| Buzzer | row 8 (G, V, S) |
| Ultrasonic HC-SR04 | Trig → S7, Echo → S4, VCC → V, GND → G |
| LCD 1602 (I2C) | IIC header |
| 3 red LEDs (with resistors) | S9, S10, S12 |
| 3 green LEDs (with resistors) | S2, S5, S6 |

1. Install the **LiquidCrystal I2C** library (Frank de Brabander) in the Arduino IDE.
2. Upload `santa_booth/santa_booth.ino` to an Arduino Uno.
3. Close the Serial Monitor, then run:

```bash
export ARDUINO_PORT=/dev/cu.usbmodemXXXX   # from: ls /dev/cu.usb*
OUTPUTS=screen,speaker,arduino python3 naughty_nice_judge.py
```

## Make your own judge

Change `PROMPT` in `naughty_nice_judge.py`: Halloween judge, office HR judge, dog-show judge...

## Privacy

Photos never touch the disk. Each frame lives in RAM, is sent to the model once, and is dropped. Only the text verdict is kept. The judge is told to roast clothes, props and vibe only, never anyone's body, race, gender or age.

## License

MIT
