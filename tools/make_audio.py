"""토스 모의고사 안내·질문 음성 만들기 (윈도우 영어 음성 Zira + ffmpeg).
영어 음성이 없는 화면(Claude 데스크톱 앱 등)에서 마이크를 켜 둔 채 읽어 주려고 씀.
회차를 추가하거나 문장을 고치면 다시 실행: python -X utf8 tools/make_audio.py
결과: audio/<회차>.mp3, audio/index.json  {"a": {문장: [파일, 시작초, 길이초]}, "c": {전화 건 사람 문장: …}}"""
import json, os, re, subprocess, tempfile, wave
from xml.sax.saxutils import escape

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

PS = r'''param($list,$out)
Add-Type -AssemblyName System.Speech
$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; $s.SelectVoice("Microsoft Zira Desktop")
$fmt = New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo(22050,[System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen,[System.Speech.AudioFormat.AudioChannel]::Mono)
$i = 0
foreach ($x in [IO.File]::ReadAllLines($list,[Text.Encoding]::UTF8)) { $s.SetOutputToWaveFile((Join-Path $out ("{0}.wav" -f $i)),$fmt); $s.SpeakSsml($x); $i++ }
$s.SetOutputToNull(); $s.Dispose()'''
index, total = {"a": {}, "c": {}}, 0
os.makedirs(os.path.join(ROOT, "audio"), exist_ok=True)
with tempfile.TemporaryDirectory() as tmp:
    ssml = lambda k, t: ('<speak version="1.0" xmlns="http://www.w3.org/2001/10/synthesis" xml:lang="en-US"><prosody rate="-6%"'
                         + (' pitch="-18%"' if k == "c" else "") + ">" + escape(t) + "</prosody></speak>")
    open(f"{tmp}/list.txt", "w", encoding="utf-8").write("\n".join(ssml(k, t) for _, k, t in lines))
    open(f"{tmp}/say.ps1", "w", encoding="utf-8").write(PS)
    subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", f"{tmp}/say.ps1", f"{tmp}/list.txt", tmp], check=True)
    for f in dict.fromkeys(x[0] for x in lines):
        pcm, pos = b"", 0
        for i, (g, k, t) in enumerate(lines):
            if g != f: continue
            w = wave.open(f"{tmp}/{i}.wav"); b = w.readframes(w.getnframes()); w.close()
            index[k][t] = [f, round(pos / 44100, 3), round(len(b) / 44100, 3)]
            gap = b"\0" * 17640; pcm += b + gap; pos = len(pcm)
        o = wave.open(f"{tmp}/{f}.wav", "wb"); o.setparams((1, 2, 22050, 0, "NONE", "")); o.writeframes(pcm); o.close()
        mp3 = os.path.join(ROOT, "audio", f + ".mp3")
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", f"{tmp}/{f}.wav", "-af", "loudnorm=I=-16:TP=-1.5", "-ar", "22050", "-ac", "1", "-b:a", "40k", mp3], check=True)
        total += os.path.getsize(mp3); print(f, round(pos / 44100, 1), "s", os.path.getsize(mp3) // 1024, "KB")
json.dump(index, open(os.path.join(ROOT, "audio", "index.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=0)
print(len(lines), "문장", total // 1024, "KB")
