"""
Naughty-or-Nice Judge - Sundai build (v3, matched to the hardware on hand)

Laptop + webcam does the judging. An Arduino Uno/Nano (USB serial) runs the booth:
  ultrasonic sensor = "someone stepped up" trigger, LCD 1602 = verdict + score,
  RGB LED = red/green, buzzer = jingle for NICE, sad trombone for NAUGHTY.

PRIVACY: photos are never written to disk or posted anywhere. The frame lives in RAM,
goes to the vision model once, and is dropped. Only the text verdict goes to the web.

Setup:
  pip install anthropic opencv-python requests pyserial
  optional: pip install mediapipe pyttsx3
  export GITHUB_TOKEN=github_pat_...   # FREE: GitHub Models (token with models:read)
  # or: export ANTHROPIC_API_KEY=...   # paid: Claude
  export ARDUINO_PORT=/dev/tty.usbmodem1101   # Windows: COM3. Leave unset to use Enter key
  export WEBHOOK_URL=https://your-app.vercel.app/api/verdict   # optional leaderboard
  export OUTPUTS=screen,arduino,speaker
"""
import base64, json, os, time
import cv2
import requests

OUTPUTS = [o.strip() for o in os.getenv("OUTPUTS", "screen,arduino").split(",") if o.strip()]
ARDUINO_PORT = os.getenv("ARDUINO_PORT")
WEBHOOK_URL = os.getenv("WEBHOOK_URL")
MODEL = "claude-sonnet-5-5"

PROMPT = """You are Santa's head judge at a hacker house. Look at this person and their surroundings
and deliver a funny, kind-hearted verdict. Roast lightly, never about body, race, gender or age -
judge only clothing, props, pose, vibe and what they're holding.
Reply ONLY with JSON:
{"verdict": "NAUGHTY" or "NICE", "score": 0-100 niceness,
 "evidence": ["3 short funny bullet points"], "sentence": "one-line punishment or reward",
 "lcd": "max 16 chars, a punchy summary for a tiny screen"}"""

GITHUB_TOKEN = os.getenv("GITHUB_TOKEN")
GITHUB_MODEL = os.getenv("GITHUB_MODEL", "openai/gpt-4o-mini")   # free tier via GitHub Models
if GITHUB_TOKEN:
    client = None
else:
    import anthropic                       # only needed for the paid Claude path
    client = anthropic.Anthropic()
arduino = None

# ---------- input ----------
def connect_arduino():
    global arduino
    if not ARDUINO_PORT:
        return
    try:
        import serial
        arduino = serial.Serial(ARDUINO_PORT, 9600, timeout=0.1)
        time.sleep(2)                       # Uno resets when the port opens
        print(f"Arduino connected on {ARDUINO_PORT}")
    except Exception as e:
        print(f"[arduino offline, using Enter key] {e}")

TRIGGER = os.getenv("TRIGGER", "face")      # "face" = camera auto-trigger, "enter" = keyboard
try:
    _cascade = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
    if _cascade.empty():
        _cascade = None
except Exception:
    _cascade = None
if _cascade is None:
    print("[face detector missing - using motion trigger. For faces: pip install 'opencv-python<5']")
_last_judged = 0.0
_prev = None

def someone_in_frame(small):
    """Face detection if available, otherwise 'something big moved'."""
    global _prev
    gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
    if _cascade is not None:
        return len(_cascade.detectMultiScale(gray, scaleFactor=1.2, minNeighbors=5, minSize=(40, 40))) > 0
    gray = cv2.GaussianBlur(gray, (21, 21), 0)
    if _prev is None:
        _prev = gray; return False
    diff = cv2.threshold(cv2.absdiff(_prev, gray), 25, 255, cv2.THRESH_BINARY)[1]
    _prev = gray
    return cv2.countNonZero(diff) > 0.04 * diff.size

def wait_for_face(cam, hold_s=1.0, cooldown_s=12.0):
    """Trigger when a face stays in front of the camera for hold_s seconds. No extra hardware."""
    global _last_judged
    print("Waiting for someone to step up...")
    since = None
    while True:
        ok, frame = cam.read()
        if not ok:
            time.sleep(0.1); continue
        small = cv2.resize(frame, (320, 240))
        present = someone_in_frame(small)
        del frame, small
        now = time.time()
        if present and now - _last_judged > cooldown_s:
            since = since or now
            if now - since >= hold_s:
                _last_judged = now
                if arduino:
                    arduino.write(b"J\n")       # tell the booth to show "judging..."
                return
        else:
            since = None
        time.sleep(0.05)

def wait_for_trigger(cam=None):
    if TRIGGER == "face" and cam is not None:
        return wait_for_face(cam)
    if arduino:
        arduino.reset_input_buffer()
        while True:
            line = arduino.readline().decode(errors="ignore").strip()
            if line == "T":                 # Arduino: someone is standing in front of the booth
                return
    else:
        input("Press Enter to be judged... ")

def snap_photo_in_memory(cam):
    for _ in range(5):
        cam.read()
    ok, frame = cam.read()
    if not ok:
        raise RuntimeError("camera read failed")
    if not someone_there(frame):
        return None
    ok, jpg = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 80])
    del frame
    return jpg.tobytes()

_face = None
def someone_there(frame):
    """MediaPipe face check so we don't judge an empty hallway. Skipped if mediapipe isn't installed."""
    global _face
    try:
        import mediapipe as mp
        _face = _face or mp.solutions.face_detection.FaceDetection(min_detection_confidence=0.5)
        return bool(_face.process(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)).detections)
    except Exception:
        return True

# ---------- AI ----------
def judge(jpg_bytes):
    if GITHUB_TOKEN:
        return judge_github(jpg_bytes)
    msg = client.messages.create(
        model=MODEL, max_tokens=400,
        messages=[{"role": "user", "content": [
            {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                         "data": base64.b64encode(jpg_bytes).decode()}},
            {"type": "text", "text": PROMPT},
        ]}],
    )
    text = msg.content[0].text
    return json.loads(text[text.find("{"): text.rfind("}") + 1])

def judge_github(jpg_bytes):
    """Free path: GitHub Models (OpenAI-compatible). Needs a GitHub token with models:read."""
    img = "data:image/jpeg;base64," + base64.b64encode(jpg_bytes).decode()
    r = requests.post(
        "https://models.github.ai/inference/chat/completions",
        headers={"Authorization": f"Bearer {GITHUB_TOKEN}", "Content-Type": "application/json"},
        json={"model": GITHUB_MODEL, "max_tokens": 400, "messages": [{"role": "user", "content": [
            {"type": "text", "text": PROMPT},
            {"type": "image_url", "image_url": {"url": img, "detail": "low"}},
        ]}]},
        timeout=30,
    )
    if r.status_code == 429:
        raise RuntimeError("GitHub Models free limit hit - wait a minute and try again")
    r.raise_for_status()
    text = r.json()["choices"][0]["message"]["content"]
    return json.loads(text[text.find("{"): text.rfind("}") + 1])

# ---------- outputs ----------
def out_screen(v):
    color = "\033[91m" if v["verdict"] == "NAUGHTY" else "\033[92m"
    lines = ["*** NORTH POLE TRIBUNAL ***", time.strftime("%H:%M"), "",
             f"VERDICT: {v['verdict']}   NICENESS: {v['score']}/100", "", "EVIDENCE:",
             *[f"- {e}" for e in v["evidence"]], "", f"SENTENCE: {v['sentence']}"]
    print("\033[2J\033[H" + color + "\n".join(lines) + "\033[0m\n")

def out_arduino(v):
    # protocol: "N,<score>,<lcd text>\n" or "G,<score>,<lcd text>\n"
    if arduino:
        code = "N" if v["verdict"] == "NAUGHTY" else "G"
        lcd = "".join(c for c in v.get("lcd", v["verdict"]) if c.isascii())[:16]
        arduino.write(f"{code},{v['score']},{lcd}\n".encode())

_tts = None
def out_speaker(v):
    global _tts
    text = f"{v['verdict']}! {' '.join(v['evidence'])} Your sentence: {v['sentence']}"
    try:
        import pyttsx3
        _tts = _tts or pyttsx3.init()
        _tts.say(text); _tts.runAndWait()
    except Exception:
        os.system(f"say {json.dumps(text)} 2>/dev/null || espeak {json.dumps(text)}")

def out_web(v):
    if WEBHOOK_URL:
        requests.post(WEBHOOK_URL, json={k: v[k] for k in ("verdict", "score", "evidence", "sentence")},
                      timeout=5)        # text only, never the image

OUTPUT_FNS = {"screen": out_screen, "arduino": out_arduino, "speaker": out_speaker}

# ---------- main ----------
def main():
    connect_arduino()
    if not GITHUB_TOKEN and not os.getenv("ANTHROPIC_API_KEY"):
        raise SystemExit("No key found. Run:  source .env   (it should contain export GITHUB_TOKEN=github_pat_...)")
    cam_index = int(os.getenv("CAMERA", "0"))
    cam = cv2.VideoCapture(cam_index)
    ok, _ = cam.read()
    if not ok:
        raise SystemExit(f"Camera {cam_index} not working. Allow camera access for Terminal in "
                         "System Settings > Privacy & Security > Camera, quit Terminal fully (Cmd+Q), "
                         "reopen it, and try again. Or try another camera: CAMERA=1")
    print(f"Using camera {cam_index}")
    print(f"Judge ready. Outputs: {OUTPUTS}")
    while True:
        wait_for_trigger(cam)
        try:
            photo = snap_photo_in_memory(cam)
            if photo is None:
                print("nobody there, skipping"); continue
            v = judge(photo); del photo
        except Exception as e:
            print(f"[judge error] {e}"); continue
        for name in OUTPUTS:
            try:
                OUTPUT_FNS[name](v)
            except Exception as e:
                print(f"[{name} failed, skipping] {e}")
        try:
            out_web(v)
        except Exception as e:
            print(f"[web failed] {e}")

if __name__ == "__main__":
    main()
