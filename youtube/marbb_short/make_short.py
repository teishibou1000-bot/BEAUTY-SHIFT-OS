"""マーブ体験 Shorts 編集スクリプト
usage: python3 make_short.py <IMG_3607.MOV> <IMG_3614.MOV> <work_dir>
"""
import subprocess, sys, os, wave
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter

V_BEFORE, V_AFTER, WK = sys.argv[1], sys.argv[2], sys.argv[3]
os.makedirs(WK, exist_ok=True)
W, H, FPS = 1080, 1920, 30
GOTHIC = "/usr/share/fonts/truetype/fonts-japanese-gothic.ttf"
SERIF = "/usr/share/fonts/truetype/freefont/FreeSerifBold.ttf"
MINCHO = "/usr/share/fonts/opentype/ipafont-mincho/ipam.ttf"
YELLOW = (255, 221, 60)
INK = (30, 48, 42)
RED = (225, 45, 45)

def run(cmd):
    subprocess.run(cmd, check=True)

# ---------------------------------------------------------------- edit decision list
# (name, source, src_in, src_out, video filter)
ZOOM_FACE = "scale=1620:2880,crop=1080:1920:270:180"     # 寄り（施術後の顔）
ZOOM_AFTER = "scale=1242:2208,crop=1080:1920:81:120"     # 施術後 全身をやや寄り
SEGS = [
    ("hook",   V_AFTER,  7.90, 10.30, ZOOM_FACE),
    ("before1", V_BEFORE, 4.20, 20.90, "scale=1080:1920"),
    ("before2", V_BEFORE, 24.60, 48.00, "scale=1080:1920"),   # 21.5-24.4 の数値表現はカット
    ("after",  V_AFTER,  0.80, 24.20, ZOOM_AFTER),
]
END_DUR = 3.0

starts = {}
t = 0.0
for name, src, a, b, vf in SEGS:
    starts[name] = (t, a)
    out = f"{WK}/{name}.mp4"
    run(["ffmpeg", "-v", "error", "-y", "-ss", str(a), "-to", str(b), "-i", src,
         "-vf", f"{vf},setsar=1,fps={FPS},format=yuv420p", "-af", "aresample=48000,aformat=channel_layouts=stereo",
         "-c:v", "libx264", "-crf", "16", "-preset", "fast", "-c:a", "aac", "-b:a", "256k", out])
    t += b - a
END_START = t
TOTAL = t + END_DUR

# end card base: last frame blurred
run(["ffmpeg", "-v", "error", "-y", "-sseof", "-0.1", "-i", f"{WK}/after.mp4", "-frames:v", "1", f"{WK}/last.png"])
last = Image.open(f"{WK}/last.png").convert("RGB").filter(ImageFilter.GaussianBlur(18))
last = Image.blend(last, Image.new("RGB", last.size, (245, 245, 243)), 0.55)
last.save(f"{WK}/endbg.png")
run(["ffmpeg", "-v", "error", "-y", "-loop", "1", "-t", str(END_DUR), "-i", f"{WK}/endbg.png",
     "-f", "lavfi", "-t", str(END_DUR), "-i", "anullsrc=r=48000:cl=stereo",
     "-vf", f"fps={FPS},format=yuv420p", "-c:v", "libx264", "-crf", "16", "-c:a", "aac", "-shortest", f"{WK}/end.mp4"])

def T(seg, src_t):
    """source time in a segment -> output time"""
    s0, a = starts[seg]
    return s0 + (src_t - a)

# ---------------------------------------------------------------- overlays (PNG + time range)
def F(p, s): return ImageFont.truetype(p, s)

def canvas():
    return Image.new("RGBA", (W, H), (0, 0, 0, 0))

def wrap(text, font, maxw):
    lines = []
    for para in text.split("\n"):
        cur = ""
        for ch in para:
            if cur and font.getlength(cur + ch) > maxw and ch not in "、。？！?!）」ー":
                lines.append(cur); cur = ch
            else:
                cur += ch
        lines.append(cur)
    return lines

def sub_png(text, kind="normal"):
    im = canvas(); d = ImageDraw.Draw(im)
    if kind == "big":
        f = F(GOTHIC, 96); fill, stroke, sw = YELLOW, (0, 0, 0), 10; y = 1180
    else:
        f = F(GOTHIC, 70); fill, stroke, sw = (255, 255, 255), (0, 0, 0), 9; y = 1300
    if "\n" not in text:
        size = f.size
        while size > 54 and f.getlength(text) > 980:
            size -= 2; f = F(GOTHIC, size)
    lines = wrap(text, f, 980)
    lh = f.size * 1.25
    y0 = y - lh * (len(lines) - 1) / 2
    for i, ln in enumerate(lines):
        d.text((W / 2, y0 + i * lh), ln, font=f, fill=fill, anchor="mm", stroke_width=sw, stroke_fill=stroke)
    return im

def title_bar():
    im = canvas(); d = ImageDraw.Draw(im)
    d.rectangle([0, 150, W, 400], fill=(0, 0, 0, 165))
    d.text((W / 2, 215), "【マーブ体験】", font=F(GOTHIC, 58), fill=YELLOW, anchor="mm", stroke_width=2, stroke_fill=YELLOW)
    d.text((W / 2, 320), "小学生からのつむじ割れ、どうなる？", font=F(GOTHIC, 62), fill=(255, 255, 255), anchor="mm",
           stroke_width=2, stroke_fill=(255, 255, 255))
    return im

def tag(text, color):
    im = canvas(); d = ImageDraw.Draw(im)
    d.rounded_rectangle([40, 440, 340, 540], 18, fill=color + (235,))
    d.text((190, 490), text, font=F(SERIF, 64), fill=(255, 255, 255), anchor="mm")
    return im

def note(text):
    im = canvas(); d = ImageDraw.Draw(im)
    d.text((W / 2, 1530), text, font=F(GOTHIC, 38), fill=(255, 255, 255), anchor="mm", stroke_width=5, stroke_fill=(0, 0, 0))
    return im

def hook_png():
    im = canvas(); d = ImageDraw.Draw(im)
    d.text((W / 2, 640), "小学生からの", font=F(GOTHIC, 100), fill=(255, 255, 255), anchor="mm", stroke_width=10, stroke_fill=(0, 0, 0))
    d.text((W / 2, 780), "つむじ割れが…", font=F(GOTHIC, 120), fill=YELLOW, anchor="mm", stroke_width=12, stroke_fill=(0, 0, 0))
    return im

def intro_png():
    im = canvas(); d = ImageDraw.Draw(im)
    d.rounded_rectangle([90, 820, W - 90, 1100], 30, fill=(255, 255, 255, 235))
    d.text((W / 2, 900), "美容師・齋藤勇磨が", font=F(GOTHIC, 66), fill=INK, anchor="mm", stroke_width=1, stroke_fill=INK)
    d.text((W / 2, 1010), "マーブを受けてみた", font=F(GOTHIC, 80), fill=RED, anchor="mm", stroke_width=2, stroke_fill=RED)
    return im

def after_card():
    im = canvas(); d = ImageDraw.Draw(im)
    d.rectangle([0, 860, W, 1060], fill=(255, 255, 255, 235))
    d.text((W / 2, 960), "― 施術後 ―", font=F(GOTHIC, 96), fill=INK, anchor="mm", stroke_width=2, stroke_fill=INK)
    return im

def end_png():
    im = canvas(); d = ImageDraw.Draw(im)
    d.text((W / 2, 760), "B E A U T Y", font=F(SERIF, 110), fill=INK, anchor="mm")
    d.text((W / 2, 900), "S H I F T", font=F(SERIF, 110), fill=INK, anchor="mm")
    d.line([W / 2 - 220, 990, W / 2 + 220, 990], fill=INK, width=3)
    d.text((W / 2, 1070), "美容師 齋藤勇磨", font=F(MINCHO, 64), fill=INK, anchor="mm")
    d.rounded_rectangle([W / 2 - 280, 1180, W / 2 + 280, 1300], 60, fill=RED)
    d.text((W / 2, 1240), "チャンネル登録", font=F(GOTHIC, 60), fill=(255, 255, 255), anchor="mm", stroke_width=1, stroke_fill=(255, 255, 255))
    return im

# subtitles: (segment, src_start, src_end, text, kind)
SUBS = [
    ("hook", 8.05, 10.30, "あ！つむじ割れてない！", "big"),
    ("before1", 4.30, 5.40, "今日何やるんですか？", "normal"),
    ("before1", 5.70, 6.60, "今日、マーブ。", "normal"),
    ("before1", 6.70, 7.50, "マーブですか？", "normal"),
    ("before1", 7.75, 10.95, "頭皮がすごい汚れてるって\n言われたから、マーブやります", "normal"),
    ("before1", 11.75, 13.30, "マーブやったら、どんな効果？", "normal"),
    ("before1", 13.60, 18.30, "頭皮の汚れが\nきれいに落ちます", "normal"),
    ("before1", 19.05, 20.90, "で、ボリュームもアップします", "normal"),
    ("before2", 24.75, 27.05, "髪の毛がすごい\nふさふさになって", "normal"),
    ("before2", 27.05, 30.20, "ボリュームも\nめちゃめちゃいい感じになります", "normal"),
    ("before2", 30.45, 31.35, "セットしやすくなる？", "normal"),
    ("before2", 31.80, 34.80, "ここ割れるの気になるの？", "normal"),
    ("before2", 35.40, 38.30, "ここは、きれいに改善しますよ", "normal"),
    ("before2", 38.80, 40.75, "つむじ割れ…", "normal"),
    ("before2", 40.75, 41.80, "そうなんだよ", "normal"),
    ("before2", 41.95, 44.40, "小学生ぐらいの時から\nつむじ割れしてるから", "normal"),
    ("before2", 45.35, 46.95, "小学生でつむじ割れ", "normal"),
    ("before2", 47.05, 48.00, "かわいそう", "big"),
    ("after", 1.00, 3.60, "ゆうまさん、仕上がりどうですか？", "normal"),
    ("after", 4.15, 5.80, "なんかふんわりした気がする", "normal"),
    ("after", 5.90, 7.70, "めっちゃボリュームアップしてますね", "normal"),
    ("after", 8.00, 10.30, "あ！つむじ割れてない！", "big"),
    ("after", 10.45, 11.10, "本当？", "normal"),
    ("after", 11.15, 13.60, "すごい！割れてないですよ！", "big"),
    ("after", 15.75, 18.90, "めっちゃ自然です\nボリュームもすごい出てるし", "normal"),
    ("after", 19.20, 20.40, "じゃあこれ続ければいいってこと？", "normal"),
    ("after", 20.40, 21.30, "毎日やってください", "normal"),
    ("after", 21.45, 22.60, "わかりました", "normal"),
    ("after", 23.00, 24.20, "わかりマーブ。", "big"),
]

overlays = []  # (png_path, t0, t1)
def add(img, t0, t1, name):
    p = f"{WK}/ov_{len(overlays):03d}_{name}.png"
    img.save(p)
    overlays.append((p, max(0, t0), min(TOTAL, t1)))

add(hook_png(), 0.0, T("hook", 10.30), "hook")
add(title_bar(), T("before1", 4.20), END_START, "title")
add(intro_png(), T("before1", 4.25), T("before1", 6.60), "intro")
add_after_start = T("after", 0.80)
add(tag("BEFORE", (60, 60, 60)), T("before1", 4.20), add_after_start, "before_tag")
add(tag("AFTER", RED), add_after_start, END_START, "after_tag")
add(after_card(), add_after_start, add_after_start + 1.0, "after_card")
add(note("※施術スタッフのコメントです。感じ方には個人差があります。"), T("before1", 13.60), T("before2", 38.30), "note")
for seg, a, b, txt, kind in SUBS:
    add(sub_png(txt, kind), T(seg, a), T(seg, b), "sub")
add(end_png(), END_START + 0.2, TOTAL, "end")

# ---------------------------------------------------------------- music + sfx
SR = 48000
n = int(TOTAL * SR); tt = np.arange(n) / SR
def hz(m): return 440 * 2 ** ((m - 69) / 12)
mus = np.zeros(n)
beat = 60 / 100
prog = [[60, 64, 67, 71], [57, 60, 64, 67], [53, 57, 60, 64], [55, 59, 62, 65]]
rng = np.random.default_rng(3)
for b in range(int(TOTAL / beat) + 1):
    st = b * beat; ch = prog[(b // 4) % 4]
    s = int((st + beat / 2) * SR); e = min(n, s + int(0.3 * SR))
    if s < n:
        lt = tt[s:e] - (st + beat / 2)
        for m in ch:
            mus[s:e] += 0.03 * np.exp(-lt * 10) * np.sin(2 * np.pi * hz(m + 12) * lt)
    if b % 2 == 0:
        s = int(st * SR); e = min(n, s + int(beat * 1.6 * SR)); lt = tt[s:e] - st
        mus[s:e] += 0.12 * np.exp(-lt * 2.5) * np.sin(2 * np.pi * hz([48, 45, 41, 43][(b // 4) % 4]) * lt)
    s = int(st * SR); e = min(n, s + int(0.03 * SR))
    if s < n:
        mus[s:e] += 0.02 * rng.standard_normal(e - s)
sfx = np.zeros(n)
def put(at, sig):
    s = int(at * SR); e = min(n, s + len(sig))
    if 0 <= s < n: sfx[s:e] += sig[: e - s]
def chime(at):
    ln = int(1.2 * SR); lt = np.arange(ln) / SR; sig = np.zeros(ln)
    for k, m in enumerate([76, 79, 84]):
        d0 = int(k * 0.08 * SR); ll = lt[: ln - d0]
        sig[d0:] += 0.25 * np.exp(-ll * 3.5) * np.sin(2 * np.pi * hz(m) * ll)
    put(at, sig)
def whoosh(at):
    ln = int(0.5 * SR); x = np.convolve(rng.standard_normal(ln), np.ones(30) / 30, "same")
    put(at, 0.6 * x * np.sin(np.linspace(0, np.pi, ln)) ** 2)
def boing(at):
    ln = int(0.35 * SR); lt = np.arange(ln) / SR
    put(at, 0.3 * np.sin(2 * np.pi * (300 + 200 * np.sin(lt * 40)) * lt) * np.exp(-lt * 8))
whoosh(0.0); chime(T("hook", 8.05))
whoosh(T("before1", 4.20) - 0.1)
boing(T("before2", 47.05))
whoosh(add_after_start - 0.1)
chime(T("after", 8.00)); chime(T("after", 11.15))
boing(T("after", 23.00))
chime(END_START + 0.2)
# music level: duck to quiet under speech, louder on end card
lvl = np.full(n, 0.18)
lvl[int(END_START * SR):] = 0.6
fade = np.minimum(np.minimum(tt / 0.5, 1), np.minimum((TOTAL - tt) / 1.0, 1))
mix = mus * lvl * fade + sfx * 0.55
st = np.stack([mix, mix], 1).clip(-1, 1)
with wave.open(f"{WK}/bed.wav", "wb") as w:
    w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR)
    w.writeframes((st * 32767).astype(np.int16).tobytes())

# ---------------------------------------------------------------- final assembly
parts = [f"{WK}/{s[0]}.mp4" for s in SEGS] + [f"{WK}/end.mp4"]
cmd = ["ffmpeg", "-v", "error", "-y"]
for p in parts:
    cmd += ["-i", p]
cmd += ["-i", f"{WK}/bed.wav"]
for p, _, _ in overlays:
    cmd += ["-i", p]
k = len(parts)
fc = "".join(f"[{i}:v][{i}:a]" for i in range(k)) + f"concat=n={k}:v=1:a=1[v0][a0];"
last = "v0"
for j, (p, t0, t1) in enumerate(overlays):
    idx = k + 1 + j
    fc += f"[{last}][{idx}:v]overlay=0:0:enable='between(t,{t0:.3f},{t1:.3f})'[v{j + 1}];"
    last = f"v{j + 1}"
fc += f"[{last}]fade=t=out:st={TOTAL - 0.6:.2f}:d=0.6[vout];"
fc += f"[a0]loudnorm=I=-15:TP=-1.5:LRA=11[voice];[voice][{k}:a]amix=inputs=2:duration=first:normalize=0[aout]"
cmd += ["-filter_complex", fc, "-map", "[vout]", "-map", "[aout]", "-c:v", "libx264", "-crf", "18", "-preset", "medium",
        "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", "-r", str(FPS),
        f"{WK}/marbb_short.mp4"]
run(cmd)
print(f"total {TOTAL:.1f}s, overlays {len(overlays)}")
