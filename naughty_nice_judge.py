"""
Naughty-or-Nice Judge - Sundai build (v3, matched to the hardware on hand)

Laptop + webcam does the judging. An Arduino Uno/Nano (USB serial) runs the booth:
  ultrasonic sensor = "someone stepped up" trigger, LCD 1602 = verdict + score,
  RGB LED = red/green, buzzer = jingle for NICE, sad trombone for NAUGHTY.

PRIVACY: photos are never written to disk or posted anywhere. The frame lives in RAM,
goes to the vision model once, and is dropped. Only the text verdict goes to the web.

Setup:
  pip install -r requirements.txt
  FREE (default): install Ollama from ollama.com, then:  ollama pull gemma3:4b
  or paid Claude:  export ANTHROPIC_API_KEY=...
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
STRICT: be a tough judge, about half of people should be NAUGHTY.
Reply ONLY with JSON:
{"verdict": "NAUGHTY" or "NICE", "score": 0-100 niceness,
 "evidence": ["3 short funny bullet points"], "sentence": "one-line punishment or reward",
 "lcd": "max 16 chars, a punchy summary for a tiny screen"}"""

OLLAMA_URL = os.getenv("OLLAMA_URL", "http://localhost:11434")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "gemma3:4b")      # free, runs on this Mac
USE_CLAUDE = bool(os.getenv("ANTHROPIC_API_KEY"))
if USE_CLAUDE:
    import anthropic                       # only needed for the paid Claude path
    client = anthropic.Anthropic()
else:
    client = None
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

# ---------- live window (shown on screen only, never saved) ----------
PREVIEW = os.getenv("PREVIEW", "1") == "1"
WINDOW = "Santa's Court"
_last_verdict = None          # (verdict dict, time shown)

def fit_width(frame, width):
    h, w = frame.shape[:2]
    if w <= width:
        return frame
    return cv2.resize(frame, (width, int(h * width / w)), interpolation=cv2.INTER_AREA)

def _ascii(s):
    return "".join(c for c in str(s) if 32 <= ord(c) < 127)

def show(frame, title, lines=(), color=(255, 255, 255)):
    """Draw the mirrored camera image with a caption band. Display only."""
    if not PREVIEW or frame is None:
        return
    img = cv2.flip(fit_width(frame, 960), 1)
    h, w = img.shape[:2]
    scale = w / 1280
    band = int(h * (0.22 + 0.07 * len(lines)))
    overlay = img.copy()
    cv2.rectangle(overlay, (0, h - band), (w, h), (0, 0, 0), -1)
    img = cv2.addWeighted(overlay, 0.65, img, 0.35, 0)
    y = h - band + int(70 * scale)
    cv2.putText(img, _ascii(title), (int(30 * scale), y), cv2.FONT_HERSHEY_DUPLEX,
                2.0 * scale, color, max(2, int(4 * scale)), cv2.LINE_AA)
    for line in lines:
        y += int(55 * scale)
        cv2.putText(img, _ascii(line)[:70], (int(30 * scale), y), cv2.FONT_HERSHEY_SIMPLEX,
                    1.0 * scale, (255, 255, 255), max(1, int(2 * scale)), cv2.LINE_AA)
    try:
        cv2.imshow(WINDOW, img)
        cv2.waitKey(1)
    except Exception:
        pass                      # no screen available: keep running without the window

def verdict_caption(v):
    color = (60, 60, 255) if v["verdict"] == "NAUGHTY" else (80, 220, 80)   # BGR
    title = f"{v['verdict']}!  {v['score']}/100"
    return title, [f"- {e}" for e in v["evidence"][:3]] + [f"Sentence: {v['sentence']}"], color

def wait_for_face(cam, hold_s=1.0, cooldown_s=12.0):
    """Trigger when a face stays in front of the camera for hold_s seconds. No extra hardware."""
    global _last_judged
    print("Waiting for someone to step up...")
    since = None
    while True:
        ok, frame = cam.read()
        if not ok:
            time.sleep(0.1); continue
        if _last_verdict and time.time() - _last_verdict[1] < cooldown_s:
            show(frame, *verdict_caption(_last_verdict[0]))     # keep the verdict up for a bit
        else:
            show(frame, "SANTA'S COURT", ["Look at the camera to be judged"])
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
        time.sleep(0.01)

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

LAST_SMILE = False

def snap_photo_in_memory(cam):
    for _ in range(5):
        cam.read()
    ok, frame = cam.read()
    if not ok:
        raise RuntimeError("camera read failed")
    if not someone_there(frame):
        return None
    global LAST_SMILE
    LAST_SMILE = detect_smile(frame)
    frame = fit_width(frame, int(os.getenv("AI_WIDTH", "512")))   # smaller photo = much faster verdict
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
    if not USE_CLAUDE:
        return judge_ollama(jpg_bytes)
    msg = client.messages.create(
        model=MODEL, max_tokens=400,
        messages=[{"role": "user", "content": [
            {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                         "data": base64.b64encode(jpg_bytes).decode()}},
            {"type": "text", "text": PROMPT},
        ]}],
    )
    return parse_verdict(msg.content[0].text)

GAME_SYSTEM = ("You are the host of a light-hearted Christmas costume game at a hackathon. "
               "Players volunteer to be judged. You never identify anyone and never comment on facial "
               "features, bodies, race, gender or age. You only joke about visible clothing, accessories, "
               "objects, background, pose, hand gestures and the overall mood (smiling, frowning). Always answer with a single JSON object and nothing else.")

FALLBACKS = [
    {"verdict": "NICE", "score": 77, "evidence": ["Showed up to a hackathon on a Sunday",
     "Brought festive energy", "Did not break the build (yet)"], "sentence": "One extra cookie.",
     "lcd": "Elf-approved!"},
    {"verdict": "NAUGHTY", "score": 31, "evidence": ["Suspiciously calm during a live demo",
     "Laptop has 47 open tabs", "Pushed straight to main"], "sentence": "Coal, and a code review.",
     "lcd": "Coal incoming"},
]

def parse_verdict(text):
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end == -1:
        raise ValueError("no JSON in reply")
    v = json.loads(text[start:end + 1])
    v["verdict"] = "NAUGHTY" if "NAUGHTY" in str(v.get("verdict", "")).upper() else "NICE"
    v["score"] = int(v.get("score", 50))
    v.setdefault("evidence", ["Santa is still deliberating"])
    v.setdefault("sentence", "Santa will be watching.")
    v.setdefault("lcd", v["verdict"])
    return v

def _yes(x):
    return x is True or str(x).strip().lower() in ("true", "yes", "1")

def apply_house_rules(v, peace=False, smiling=False, frowning=False):
    """Booth rules that override the AI: peace sign 90, smile 85, frown = NAUGHTY."""
    if peace:
        v.update(verdict="NICE", score=90, lcd="Peace = 90/100!", tune="jingle")
        v["evidence"] = ["Flashed the peace sign - instant elf points"] + list(v["evidence"])[:2]
        v["sentence"] = "Spreading peace on Earth earns you the good cookies."
    elif smiling:
        v.update(verdict="NICE", score=85, lcd="Smile = 85/100!", tune="smile")
        v["evidence"] = ["That smile could melt the North Pole"] + list(v["evidence"])[:2]
        v["sentence"] = "Santa is coming to town - and he's bringing you presents."
    elif frowning:
        v.update(verdict="NAUGHTY", score=min(v["score"], 25), lcd="Grumpy = coal!")
        v["evidence"] = ["Frowning at Christmas - suspicious"] + list(v["evidence"])[:2]
        v["sentence"] = "Coal, until you crack a smile."
    return v

# ---------- gesture + expression checks ----------
SMILE_NEIGHBORS = int(os.getenv("SMILE_NEIGHBORS", "22"))   # higher = stricter smile detection
try:
    _smile = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_smile.xml")
    if _smile.empty():
        _smile = None
except Exception:
    _smile = None

def detect_smile(frame):
    """OpenCV smile detector on the largest face. Fast, consistent, no AI guessing."""
    if _cascade is None or _smile is None:
        return False
    gray = cv2.equalizeHist(cv2.cvtColor(fit_width(frame, 640), cv2.COLOR_BGR2GRAY))
    faces = _cascade.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=5, minSize=(80, 80))
    if len(faces) == 0:
        return False
    x, y, w, h = max(faces, key=lambda f: f[2] * f[3])
    mouth = gray[y + h // 2: y + h, x: x + w]
    smiles = _smile.detectMultiScale(mouth, scaleFactor=1.7, minNeighbors=SMILE_NEIGHBORS,
                                     minSize=(w // 4, h // 10))
    return len(smiles) > 0

GESTURE_PROMPT = """Look only at the person's hands and facial expression. Answer two questions
about what is CLEARLY visible. When unsure, answer false.
1. peace_sign: Is a hand raised with ONLY the index and middle fingers up, spread in a V?
   A smile, a wave, an open palm, a fist, a thumbs up or a hand holding something is NOT a peace sign.
   No hand visible = false.
2. frowning: Is the person clearly frowning, scowling or looking sad or angry?
   A neutral or smiling face = false.
Reply ONLY with JSON: {"peace_sign": true or false, "frowning": true or false}"""

def detect_gestures(jpg_bytes):
    """Separate, focused AI question at temperature 0: peace sign and frown only."""
    if USE_CLAUDE:
        return False, False
    try:
        r = requests.post(f"{OLLAMA_URL}/api/chat", timeout=60, json={
            "model": OLLAMA_MODEL, "stream": False, "format": "json",
            "options": {"temperature": 0, "num_predict": 40},
            "messages": [{"role": "user", "content": GESTURE_PROMPT,
                          "images": [base64.b64encode(jpg_bytes).decode()]}]})
        g = json.loads(r.json().get("message", {}).get("content", "{}") or "{}")
        return _yes(g.get("peace_sign")), _yes(g.get("frowning"))
    except Exception as e:
        print(f"[gesture check failed] {e}")
        return False, False

def check_ollama():
    """Fail early with a clear message if Ollama or the model is missing."""
    try:
        tags = requests.get(f"{OLLAMA_URL}/api/tags", timeout=3).json()
    except Exception:
        raise SystemExit("Ollama isn't running. Open the Ollama app (or run: ollama serve), then try again.")
    names = [m.get("name", "") for m in tags.get("models", [])]
    if not any(n == OLLAMA_MODEL or n.startswith(OLLAMA_MODEL + ":") for n in names):
        raise SystemExit(f"Model {OLLAMA_MODEL} not downloaded yet. Run:  ollama pull {OLLAMA_MODEL}")
    print(f"AI: {OLLAMA_MODEL} on this Mac (free)")

def judge_ollama(jpg_bytes):
    """Free path: a vision model running locally in Ollama. No account, no key, no limits."""
    import random
    r = requests.post(
        f"{OLLAMA_URL}/api/chat",
        json={"model": OLLAMA_MODEL, "stream": False, "format": "json",
              "options": {"temperature": 0.9},
              "messages": [
                  {"role": "system", "content": GAME_SYSTEM},
                  {"role": "user", "content": PROMPT,
                   "images": [base64.b64encode(jpg_bytes).decode()]},
              ]},
        timeout=120,
    )
    if r.status_code >= 400:
        raise RuntimeError(f"Ollama error {r.status_code}: {r.text[:300]}")
    try:
        text = r.json().get("message", {}).get("content", "") or ""
    except ValueError:
        text = r.text
    try:
        return parse_verdict(text)
    except Exception:
        print(f"[model said, not JSON] {text[:200]!r}  -> using a backup verdict")
        return random.choice(FALLBACKS)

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
        code = "N" if v["verdict"] == "NAUGHTY" else ("S" if v.get("tune") == "smile" else "G")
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
    global _last_verdict
    connect_arduino()
    if not USE_CLAUDE:
        check_ollama()
    cam_index = int(os.getenv("CAMERA", "0"))
    cam = cv2.VideoCapture(cam_index)
    ok = False
    for _ in range(30):                    # Mac cameras need a moment to warm up
        ok, _ = cam.read()
        if ok:
            break
        time.sleep(0.1)
    if not ok:
        raise SystemExit(f"Camera {cam_index} not working. Allow camera access for Terminal in "
                         "System Settings > Privacy & Security > Camera, quit Terminal fully (Cmd+Q), "
                         "reopen it, and try again. Or try another camera: CAMERA=1")
    print(f"Using camera {cam_index}")
    print(f"Judge ready. Outputs: {OUTPUTS}")
    while True:
        wait_for_trigger(cam)
        ok, still = cam.read()
        show(still if ok else None, "Santa is judging you...", ["Hold still. Checking the list twice."],
             (0, 215, 255))
        try:
            photo = snap_photo_in_memory(cam)
            if photo is None:
                print("nobody there, skipping"); continue
            peace, frowning = detect_gestures(photo)
            v = judge(photo); del photo
            print(f"[detected] peace sign: {peace}   smile: {LAST_SMILE}   frown: {frowning}")
            v = apply_house_rules(v, peace=peace, smiling=LAST_SMILE, frowning=frowning)
        except Exception as e:
            print(f"[judge error] {e}"); continue
        _last_verdict = (v, time.time())
        show(still if ok else None, *verdict_caption(v))
        del still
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
