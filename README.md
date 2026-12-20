# 🎅 Santa's Court: The AI Naughty-or-Nice Judge

**Step up to the booth. An AI Santa looks at you, roasts your outfit, gives you a niceness score, and plays your verdict on a buzzer. It runs entirely on a laptop, costs nothing, and never saves a photo.**

Built solo in one day at [Sundai Club](https://www.sundai.foundation/) (Christmas hardware hack, TQ Hacker House, Cambridge).

## What it does

1. **You step up.** The camera spots a face and holds it for a second. A live window shows "SANTA'S COURT".
2. **Santa judges.** The LCD and window switch to "Santa is judging you...".
3. **The verdict lands** on screen, on the LCD, on the buzzer and out loud:

| What you do | Score | Buzzer plays |
|---|---|---|
| Peace sign ✌️ | 90, NICE | Jingle Bells |
| Smile 😊 | 85, NICE | We Wish You a Merry Christmas |
| Frown 😠 | 25 or less, NAUGHTY | Sad trombone |
| Anything else | The AI decides | Jingle Bells or sad trombone |

Every verdict comes with three pieces of "evidence" about your outfit, props and background, plus a sentence to serve.

## How it works

- **Roast:** Gemma 3 (4B), a vision model running locally through [Ollama](https://ollama.com). Free, offline, no API key.
- **Smile:** OpenCV's face and smile detectors on the photo.
- **Peace sign and frown:** a separate, strict yes/no question to the same local model.
- **Booth hardware:** an Arduino Uno with a sensor shield drives a 16x2 I2C LCD and a buzzer, over USB serial.

## Privacy

Photos never touch the disk. Each frame lives in memory, goes to the local model, and is dropped. Nothing leaves the laptop. The judge only jokes about clothes, props, gestures and background, never anyone's body, race, gender or age.

## Run it (laptop only)

```bash
git clone https://github.com/KalyaniG-Personal/santa-court.git
cd santa-court
python3 -m venv venv && source venv/bin/activate
pip install -r requirements.txt

# Free local AI (about 3 GB, once)
curl -fsSL https://ollama.com/install.sh | sh
ollama pull gemma3:4b

OUTPUTS=screen,speaker python3 naughty_nice_judge.py
```

Look at the camera for a second. Press control+C to stop.

## Full booth (Arduino)

| Part | Sensor Shield V5.2 pin |
|---|---|
| Buzzer | Column 8: G, V, S |
| LCD 1602 with I2C backpack | IIC header: GND, 5V, SDA, SCL |

1. In the Arduino IDE, install **LiquidCrystal I2C** by Frank de Brabander.
2. Upload `santa_booth.ino` to an Arduino Uno. If your LCD backpack chip says **PCF8574AT**, change `0x27` to `0x3F`.
3. Quit the Arduino IDE so the port is free, then run:

```bash
ARDUINO_PORT=/dev/cu.usbmodem1101 OUTPUTS=screen,arduino,speaker python3 naughty_nice_judge.py
```

Test the buzzer from the Arduino Serial Monitor (9600 baud): `G,90,Test`, `S,85,Smile`, `N,20,Coal`.

## Options

| Setting | What it does |
|---|---|
| `CAMERA=1` | Use a second (external) webcam |
| `TRIGGER=enter` | Press Enter to judge instead of face detection |
| `PREVIEW=0` | Hide the camera window |
| `AI_WIDTH=384` | Smaller photo for faster verdicts |
| `SMILE_NEIGHBORS=15` / `30` | Easier / stricter smile detection |
| `OLLAMA_MODEL=...` | Use a different local vision model |

## Make your own judge

Change `PROMPT` and `apply_house_rules` in `naughty_nice_judge.py`: a Halloween judge, a dog-show judge, an office HR judge.

## License

MIT
