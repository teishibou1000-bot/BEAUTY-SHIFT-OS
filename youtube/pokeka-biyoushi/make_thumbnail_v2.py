"""インパクト強めのサムネ（人物切り抜き＋白フチ＋集中線）を作る。

使い方:
    python3 make_thumbnail_v2.py <素材フォルダ> <出力フォルダ>

人物の切り抜きには MediaPipe の selfie_multiclass モデルを使う（初回に自動ダウンロード）。
必要: pip install ai-edge-litert pillow numpy
"""
import math
import sys
import urllib.request
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter

from edit_main import font, text_img
from make_thumbnail import grab

W, H = 1280, 720
MODEL_URL = ("https://storage.googleapis.com/mediapipe-models/image_segmenter/"
             "selfie_multiclass_256x256/float32/latest/selfie_multiclass_256x256.tflite")
MODEL = Path(__file__).with_name(".selfie_multiclass.tflite")


def cutout(img):
    from ai_edge_litert.interpreter import Interpreter
    if not MODEL.exists():
        urllib.request.urlretrieve(MODEL_URL, MODEL)
    it = Interpreter(model_path=str(MODEL))
    it.allocate_tensors()
    i, o = it.get_input_details()[0], it.get_output_details()[0]
    x = np.asarray(img.resize((256, 256)), np.float32) / 255.0
    it.set_tensor(i["index"], x[None])
    it.invoke()
    person = (it.get_tensor(o["index"])[0].argmax(-1) != 0).astype(np.uint8) * 255
    mask = Image.fromarray(person).resize(img.size, Image.BILINEAR).filter(ImageFilter.GaussianBlur(2))
    out = img.convert("RGBA")
    out.putalpha(mask)
    return out


def beautify(img):
    img = ImageEnhance.Brightness(img).enhance(1.08)
    img = ImageEnhance.Contrast(img).enhance(1.12)
    img = ImageEnhance.Color(img).enhance(1.2)
    return ImageEnhance.Sharpness(img).enhance(1.6)


def burst(c1, c2, cx, cy, n=28):
    bg = Image.new("RGBA", (W, H), c1 + (255,))
    d = ImageDraw.Draw(bg)
    for k in range(n):
        a = k * 2 * math.pi / n
        d.polygon([(cx, cy), (cx + 2000 * math.cos(a), cy + 2000 * math.sin(a)),
                   (cx + 2000 * math.cos(a + math.pi / n), cy + 2000 * math.sin(a + math.pi / n))], fill=c2 + (255,))
    # 中心を明るく
    glow = Image.new("L", (W, H), 0)
    ImageDraw.Draw(glow).ellipse([cx - 380, cy - 380, cx + 380, cy + 380], fill=150)
    glow = glow.filter(ImageFilter.GaussianBlur(120))
    bg = Image.composite(Image.new("RGBA", (W, H), (255, 255, 230, 255)), bg, glow)
    return bg


def outlined(person, width=14, color=(255, 255, 255)):
    a = person.getchannel("A").point(lambda v: 255 if v > 100 else 0)
    big = a.filter(ImageFilter.MaxFilter(width * 2 + 1)).filter(ImageFilter.GaussianBlur(1))
    out = Image.new("RGBA", person.size, (0, 0, 0, 0))
    shadow = Image.new("RGBA", person.size, (0, 0, 0, 0))
    shadow.putalpha(big.point(lambda v: int(v * 0.55)).filter(ImageFilter.GaussianBlur(10)))
    out.alpha_composite(shadow, (0, 0))
    ring = Image.new("RGBA", person.size, color + (255,))
    ring.putalpha(big)
    out.alpha_composite(ring)
    out.alpha_composite(person)
    return out


def _dilate(mask, r):
    return mask.filter(ImageFilter.MaxFilter(r * 2 + 1)) if r > 0 else mask


def big_text(base, text, size, fill, x, y, angle=0, stroke=(0, 0, 0), sw=16, outer=(255, 255, 255), osw=12):
    """縁取りは PIL の stroke ではなく膨張処理で作る（文字の穴に点が出ないように）。"""
    f = font(size)
    l, t, r, b = f.getbbox(text)
    pad = sw + osw + 30
    glyph = Image.new("L", (r - l + pad * 2, b - t + pad * 2), 0)
    ImageDraw.Draw(glyph).text((pad - l, pad - t), text, font=f, fill=255)
    glyph = _dilate(glyph, 2)  # 太字化
    m_stroke = _dilate(glyph, sw)
    m_outer = _dilate(m_stroke, osw)
    lay = Image.new("RGBA", glyph.size, (0, 0, 0, 0))
    for m, c in ((m_outer, outer), (m_stroke, stroke), (glyph, fill)):
        layer = Image.new("RGBA", glyph.size, c + (255,))
        layer.putalpha(m)
        lay.alpha_composite(layer)
    shadow = Image.new("RGBA", glyph.size, (0, 0, 0, 0))
    shadow.putalpha(m_outer.point(lambda v: int(v * 0.6)).filter(ImageFilter.GaussianBlur(5)))
    out = Image.new("RGBA", (glyph.width + 20, glyph.height + 20), (0, 0, 0, 0))
    out.alpha_composite(shadow, (16, 16))
    out.alpha_composite(lay, (0, 0))
    out = out.crop(out.getbbox())
    if angle:
        out = out.rotate(angle, expand=True, resample=Image.BICUBIC)
    base.alpha_composite(out, (int(x - out.width / 2), int(y - out.height / 2)))
    return out.size


def band(base, y, h, color, angle=-4):
    b = Image.new("RGBA", (W + 400, h), color + (255,))
    d = ImageDraw.Draw(b)
    d.rectangle([0, 0, W + 399, 7], fill=(255, 255, 255, 255))
    d.rectangle([0, h - 8, W + 399, h - 1], fill=(255, 255, 255, 255))
    b = b.rotate(angle, expand=True, resample=Image.BICUBIC)
    base.alpha_composite(b, (int(W / 2 - b.width / 2), int(y - b.height / 2)))


def person_layer(src, ident, t, crop, height):
    frame = beautify(grab(src, ident, t))
    p = cutout(frame).crop(crop)
    scale = height / p.height
    p = p.resize((int(p.width * scale), int(p.height * scale)), Image.LANCZOS)
    pad = 40
    canvas = Image.new("RGBA", (p.width + pad * 2, p.height + pad), (0, 0, 0, 0))
    canvas.alpha_composite(p, (pad, pad))
    return outlined(canvas)


def thumb_c(src):
    """赤×黄の集中線、切り抜き顔ドーン、予算50万→2パック"""
    base = burst((210, 0, 30), (255, 40, 60), 330, 360)
    person = person_layer(src, "27d49b71", 7.0, (0, 0, 820, 720), 700)
    big_text(base, "予算", 90, (255, 255, 255), 930, 80, angle=-4, sw=12, osw=8)
    big_text(base, "50万", 240, (255, 230, 0), 940, 265, angle=-4, stroke=(170, 0, 20))
    band(base, 470, 110, (15, 15, 15))
    big_text(base, "↓ 結果", 64, (255, 255, 255), 930, 468, angle=-4, sw=8, osw=0)
    base.alpha_composite(person, (-60, H - person.height + 60))
    big_text(base, "2パック", 190, (255, 255, 255), 940, 625, angle=-4, stroke=(0, 0, 0), outer=(255, 214, 0))
    tag = text_img("ポケカ投資美容師", 46, (20, 20, 20), stroke=(255, 214, 0), sw=0, bold=2)
    box = Image.new("RGBA", (tag.width + 40, tag.height + 20), (255, 214, 0, 255))
    box.alpha_composite(tag, (20, 10))
    ImageDraw.Draw(box).rectangle([0, 0, box.width - 1, box.height - 1], outline=(0, 0, 0), width=5)
    base.alpha_composite(box.rotate(4, expand=True, resample=Image.BICUBIC), (24, 18))
    return base.convert("RGB")


def thumb_d(src):
    """黒×金の集中線、正月33万・月90万、ポケカに全ツッパ"""
    base = burst((15, 15, 25), (45, 40, 20), 950, 360)
    person = person_layer(src, "27d49b71", 7.0, (0, 0, 820, 720), 800)
    person = person.transpose(Image.FLIP_LEFT_RIGHT)
    base.alpha_composite(person, (W - person.width + 130, H - person.height + 40))
    big_text(base, "正月だけで", 84, (255, 255, 255), 330, 90, angle=-3)
    big_text(base, "33万", 230, (255, 214, 0), 340, 250, angle=-3, stroke=(90, 60, 0))
    big_text(base, "今月は90万", 110, (255, 50, 70), 345, 440, angle=-3)
    band(base, 600, 150, (230, 30, 40), angle=-3)
    big_text(base, "ポケカに全ツッパ", 100, (255, 255, 255), 420, 598, angle=-3, sw=10, osw=0)
    return base.convert("RGB")


if __name__ == "__main__":
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    out = Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    thumb_c(sys.argv[1]).save(out / "thumbnail_C.jpg", quality=93)
    thumb_d(sys.argv[1]).save(out / "thumbnail_D.jpg", quality=93)
    print(out / "thumbnail_C.jpg", out / "thumbnail_D.jpg")
