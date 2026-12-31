"""토스 모의고사 안내·질문 음성 만들기 (무료 음성 AI Kokoro + ffmpeg, 이 PC 안에서만 돎).
회차를 추가하거나 문장을 고치면 다시 실행 (이미 만든 문장은 ../tts/cache에서 가져와 금방 끝남):
  ../tts/.venv/Scripts/python -X utf8 tools/make_audio.py
준비: ../tts 폴더에 kokoro-v1.0.onnx, voices-v1.0.bin (github.com/thewh1teagle/kokoro-onnx 릴리스 model-files-v1.0), pip install kokoro-onnx soundfile
결과: audio/<회차>.mp3, audio/index.json  {"a": {문장: [파일, 시작초, 길이초]}, "c": {전화 건 사람 문장: …}}"""
import hashlib, json, os, re, subprocess, sys, tempfile
from concurrent.futures import ProcessPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
src = open(os.path.join(ROOT, "opic-practice.html"), encoding="utf-8").read().replace("\r\n", "\n")

def lit(js):
    parts = re.split(r'("(?:[^"\\]|\\.)*")', js)
    for i in range(0, len(parts), 2):
        parts[i] = re.sub(r"([A-Za-z]\w*)\s*:", r'"\1":', re.sub(r"/\*.*?\*/", "", parts[i], flags=re.S))
    return json.loads("".join(parts))

def block(name, end):
    a = src.index(f"const {name} = ") + len(f"const {name} = ")
    return lit(src[a:src.index(end, a) + 2].rstrip(";"))

sets, tdir = block("TSETS", "\n];"), block("TDIR", "\n};")
intro = json.loads(re.search(r'async function txIntro\(alive\) \{\s*const text = ("(?:[^"\\]|\\.)*")', src).group(1))
lines = [("common", "a", t) for t in [intro, *[v[1] for v in tdir.values()], "Begin preparing now.", "Begin reading aloud now.",
         "Begin speaking now.", "Now listen again.", "This is a sound check. Begin speaking now."]]
for s in sets:
    q, f = s["rq"], s["id"]
    tail = lambda o: " " + ", ".join(o) + "." if o else ""
    lines.append((f, "a", q["ctx"]))
    lines += [(f, "a", x + (tail(q.get("opts")) if i == 2 else "")) for i, x in enumerate(q["qs"])]
    lines += [(f, "c", x) for x in [s["info"]["intro"], *s["info"]["qs"]]]
    lines.append((f, "a", s["op"] + tail(s.get("opOpts"))))

TTS = os.path.join(os.path.dirname(ROOT), "tts")
VOICE, SPEED, SR, JOBS = {"a": "af_heart", "c": "am_michael"}, 0.95, 24000, 3
path = lambda k, t: os.path.join(TTS, "cache", hashlib.sha1(f"{VOICE[k]}|{SPEED}|{t}".encode()).hexdigest()[:16] + ".npy")

def make(part):
    import numpy as np, onnxruntime as rt
    from kokoro_onnx import Kokoro
    o = rt.SessionOptions(); o.intra_op_num_threads = max(1, (os.cpu_count() or 4) // JOBS - 1)
    ko = Kokoro.from_session(rt.InferenceSession(os.path.join(TTS, "kokoro-v1.0.onnx"), o, providers=["CPUExecutionProvider"]), os.path.join(TTS, "voices-v1.0.bin"))
    for k, t in part:
        a, sr = ko.create(t, voice=VOICE[k], speed=SPEED, lang="en-us"); assert sr == SR
        np.save(path(k, t), np.asarray(a, dtype=np.float32))
    return len(part)

if __name__ == "__main__":
    import numpy as np, soundfile as sf
    os.makedirs(os.path.join(TTS, "cache"), exist_ok=True); os.makedirs(os.path.join(ROOT, "audio"), exist_ok=True)
    todo = sorted({(k, t) for _, k, t in lines if not os.path.exists(path(k, t))}, key=lambda x: -len(x[1]))
    print(len(lines), "문장, 새로 만들 것", len(todo), flush=True)
    with ProcessPoolExecutor(JOBS) as ex: list(ex.map(make, [p for p in (todo[i::JOBS] for i in range(JOBS)) if p]))
    index, total = {"a": {}, "c": {}}, 0
    with tempfile.TemporaryDirectory() as tmp:
        for f in dict.fromkeys(x[0] for x in lines):
            out, pos = [], 0
            for g, k, t in lines:
                if g != f: continue
                b = np.load(path(k, t)); index[k][t] = [f, round(pos / SR, 3), round(len(b) / SR, 3)]
                out += [b, np.zeros(int(SR * .4), dtype=np.float32)]; pos += len(b) + int(SR * .4)
            a = np.concatenate(out); sf.write(f"{tmp}/{f}.wav", a * min(1, .98 / float(abs(a).max())), SR)
            mp3 = os.path.join(ROOT, "audio", f + ".mp3")
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", f"{tmp}/{f}.wav", "-af", "loudnorm=I=-16:TP=-1.5", "-ar", str(SR), "-ac", "1", "-b:a", "56k", mp3], check=True)
            total += os.path.getsize(mp3); print(f, round(pos / SR, 1), "s", os.path.getsize(mp3) // 1024, "KB")
    json.dump(index, open(os.path.join(ROOT, "audio", "index.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=0)
    print(total // 1024, "KB")
