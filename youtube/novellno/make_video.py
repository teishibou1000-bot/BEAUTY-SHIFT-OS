import subprocess, sys, math, wave
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter

SRC, OUT_DIR = sys.argv[1], sys.argv[2]
W, H, FPS = 1920, 1080, 30
DUR = 40.0
SERIF = "/usr/share/fonts/truetype/freefont/FreeSerif.ttf"
MINCHO = "/usr/share/fonts/opentype/ipafont-mincho/ipam.ttf"
INK = (38, 56, 50)  # brand-like deep green

# ---------- source prep: remove "BRAND SITE" button ----------
img = Image.open(SRC).convert("RGB")
a = np.asarray(img).astype(np.float32)
y0, y1, x0, x1 = 86, 160, 905, 1222
top, bot = a[y0, x0:x1], a[y1, x0:x1]
for y in range(y0, y1):
    t = (y - y0) / (y1 - y0)
    a[y, x0:x1] = top * (1 - t) + bot * t
img = Image.fromarray(a.clip(0, 255).astype(np.uint8))
img = img.filter(ImageFilter.GaussianBlur(0))
S = 2
big = img.resize((img.width * S, img.height * S), Image.LANCZOS)

def crop_frame(cx, cy, cw):
    """cx,cy center and cw width in source px (16:9 box)."""
    ch = cw * 9 / 16
    box = tuple(int(v * S) for v in (cx - cw / 2, cy - ch / 2, cx + cw / 2, cy + ch / 2))
    return big.crop(box).resize((W, H), Image.BILINEAR)

def ease(t):
    t = max(0.0, min(1.0, t))
    return t * t * (3 - 2 * t)

def lerp(p, q, t):
    return tuple(a + (b - a) * t for a, b in zip(p, q))

# shots: (start, end, from(cx,cy,cw), to(cx,cy,cw))
SHOTS = [
    (3.0, 10.0, (640, 440, 1280), (640, 455, 1120)),
    (10.0, 17.0, (285, 470, 560), (305, 480, 520)),
    (17.0, 24.0, (735, 440, 620), (765, 440, 580)),
    (24.0, 30.5, (1115, 500, 400), (1125, 505, 360)),
    (30.5, 40.0, (640, 470, 760), (640, 440, 1280)),
]

def font(path, size):
    return ImageFont.truetype(path, size)

def spaced(draw, xy, text, f, fill, spacing, anchor_center=True):
    widths = [draw.textlength(c, font=f) for c in text]
    total = sum(widths) + spacing * (len(text) - 1)
    x, y = xy
    if anchor_center:
        x -= total / 2
    for c, w in zip(text, widths):
        draw.text((x, y), c, font=f, fill=fill)
        x += w + spacing
    return total

F_LOGO = font(SERIF, 150)
F_SUB = font(SERIF, 40)
F_JP = font(MINCHO, 54)
F_JPS = font(MINCHO, 34)
F_EN = font(SERIF, 46)

def text_layer(fn):
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    fn(ImageDraw.Draw(layer))
    return layer

def caption(en, jp):
    def f(d):
        d.rectangle([0, H - 250, W, H - 70], fill=(255, 255, 255, 170))
        spaced(d, (W / 2, H - 228), en, F_EN, INK + (255,), 8)
        d.text((W / 2, H - 125), jp, font=F_JPS, fill=INK + (255,), anchor="mm")
    return text_layer(f)

def headline(jp):
    return text_layer(lambda d: d.text((W / 2, 150), jp, font=F_JP, fill=INK + (255,), anchor="mm"))

def logo_card(color, sub):
    def f(d):
        spaced(d, (W / 2, H / 2 - 120), "NOVELLNO", F_LOGO, color + (255,), 18)
        d.line([W / 2 - 160, H / 2 + 75, W / 2 + 160, H / 2 + 75], fill=color + (200,), width=2)
        spaced(d, (W / 2, H / 2 + 100), sub, F_SUB, color + (255,), 10)
    return text_layer(f)

L_INTRO = logo_card((235, 230, 220), "Style Reshape System")
L_END = logo_card(INK, "MIAN  ·  MADE IN JAPAN")
L_END2 = text_layer(lambda d: d.text((W / 2, H / 2 + 210), "BEAUTY SHIFT  |  美容師 齋藤勇磨", font=F_JP, fill=INK + (255,), anchor="mm"))
OVERLAYS = [  # (start, end, layer)
    (0.4, 3.0, L_INTRO),
    (4.0, 9.6, headline("なりたい髪へ、再構築する。")),
    (10.6, 16.6, caption("SHAMPOO   SI / KE / CO", "3タイプのシャンプー")),
    (17.6, 23.6, caption("TREATMENT   SM / SL / MO", "3タイプのトリートメント")),
    (24.6, 30.2, caption("BOOST EMULSION / PROTECTION OIL", "エマルジョン ＆ オイル")),
    (31.0, 34.8, headline("全8アイテムのラインナップ")),
    (35.6, 40.0, L_END),
    (36.4, 40.0, L_END2),
]

def alpha_at(t, s, e, fade=0.6, hold_end=False):
    if t < s or t > e:
        return 0.0
    a = ease((t - s) / fade)
    if not (hold_end and e >= DUR):
        a = min(a, ease((e - t) / fade))
    return a

DARK = Image.new("RGB", (W, H), (22, 24, 26))
WHITE_VEIL = Image.new("RGB", (W, H), (240, 240, 240))

def render(t):
    shot = next((s for s in SHOTS if s[0] <= t < s[1]), None)
    if shot is None and t >= SHOTS[-1][1] - 1e-6:
        shot = SHOTS[-1]
    if shot is None:
        frame = DARK.copy()
    else:
        s, e, p, q = shot
        frame = crop_frame(*lerp(p, q, ease((t - s) / (e - s))))
        # cross-dip at shot boundaries
        d = min(t - s, e - t)
        if s == 3.0 and t - s < 1.0:
            frame = Image.blend(DARK, frame, ease(t - s))
        elif d < 0.35 and not (e == DUR and e - t < 0.35):
            frame = Image.blend(WHITE_VEIL, frame, 0.4 + 0.6 * ease(d / 0.35))
    if t >= 35.0:  # fade toward bright end card
        frame = Image.blend(frame, WHITE_VEIL, 0.82 * ease((t - 35.0) / 1.0))
    frame = frame.convert("RGBA")
    for s, e, layer in OVERLAYS:
        a = alpha_at(t, s, e, hold_end=True)
        if a > 0:
            l = layer.copy()
            l.putalpha(l.getchannel("A").point(lambda v: int(v * a)))
            frame.alpha_composite(l)
    out = frame.convert("RGB")
    if t > DUR - 0.8:
        out = Image.blend(out, Image.new("RGB", (W, H), (0, 0, 0)), ease((t - (DUR - 0.8)) / 0.8))
    return out

# ---------- music: soft ambient chords ----------
SR = 44100
n = int(DUR * SR)
tt = np.arange(n) / SR
audio = np.zeros(n)
def note(f):
    return 440 * 2 ** ((f - 69) / 12)
chords = [[48, 55, 64, 71], [45, 52, 60, 67], [41, 48, 57, 64], [43, 50, 59, 62]]  # Cmaj7 Am7 Fmaj7 G
bar = 5.0
for i in range(int(DUR / bar) + 1):
    ch = chords[i % 4]
    st = i * bar
    seg = (tt >= st) & (tt < st + bar + 1.5)
    lt = tt[seg] - st
    env = np.minimum(lt / 1.2, 1) * np.exp(-np.maximum(lt - bar, 0) * 2.5)
    for m in ch:
        f = note(m)
        audio[seg] += 0.05 * env * (np.sin(2 * np.pi * f * lt) + 0.3 * np.sin(2 * np.pi * 2 * f * lt + 0.5))
    # gentle plucks (arpeggio)
    for k, m in enumerate(ch + [ch[2] + 12]):
        ps = st + k * 0.9 + 0.2
        pseg = (tt >= ps) & (tt < ps + 2.5)
        pt = tt[pseg] - ps
        f = note(m + 12)
        audio[pseg] += 0.06 * np.exp(-pt * 2.2) * np.sin(2 * np.pi * f * pt) * np.minimum(pt / 0.005, 1)
fade = np.minimum(np.minimum(tt / 1.5, 1), np.minimum((DUR - tt) / 2.5, 1))
audio *= fade
# simple stereo widening via delay
d = int(0.012 * SR)
left, right = audio, np.concatenate([np.zeros(d), audio[:-d]])
st = np.stack([left, right], 1)
st = st / np.abs(st).max() * 0.6
with wave.open(f"{OUT_DIR}/music.wav", "wb") as w:
    w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR)
    w.writeframes((st * 32767).astype(np.int16).tobytes())

# ---------- encode ----------
p = subprocess.Popen([
    "ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
    "-i", f"{OUT_DIR}/music.wav", "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p",
    "-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags", "+faststart", f"{OUT_DIR}/novellno_youtube.mp4"],
    stdin=subprocess.PIPE)
for i in range(int(DUR * FPS)):
    t = i / FPS
    fr = render(t)
    p.stdin.write(fr.tobytes())
    if i in (60, 200, 400, 600, 800, 1000, 1140):
        fr.save(f"{OUT_DIR}/check_{i:04d}.jpg", quality=80)
p.stdin.close(); p.wait()

# ---------- thumbnail 1280x720 ----------
th = crop_frame(640, 450, 1180).convert("RGBA")
def thf(d):
    d.rectangle([0, 0, W, 300], fill=(255, 255, 255, 200))
    spaced(d, (W / 2, 40), "NOVELLNO", font(SERIF, 170), INK + (255,), 20)
    d.text((W / 2, 250), "全8アイテム ラインナップ紹介", font=font(MINCHO, 60), fill=INK + (255,), anchor="mm")
th.alpha_composite(text_layer(thf))
th.convert("RGB").resize((1280, 720), Image.LANCZOS).save(f"{OUT_DIR}/thumbnail.jpg", quality=92)
print("done")
