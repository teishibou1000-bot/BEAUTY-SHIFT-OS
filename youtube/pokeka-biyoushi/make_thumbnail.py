"""YouTubeサムネイル（1280x720）を2パターン作る。

使い方:
    python3 make_thumbnail.py <素材フォルダ> <出力フォルダ>
"""
import glob
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter

from edit_main import text_img

W, H = 1280, 720


def grab(src, ident, t):
    path = glob.glob(str(Path(src) / f"*{ident}*"))[0]
    raw = subprocess.run(["ffmpeg", "-loglevel", "error", "-ss", str(t), "-i", path, "-frames:v", "1",
                          "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True).stdout
    return Image.frombytes("RGB", (1280, 720), raw)


def punch(img):
    img = ImageEnhance.Contrast(img).enhance(1.15)
    img = ImageEnhance.Color(img).enhance(1.25)
    return ImageEnhance.Brightness(img).enhance(1.05)


def glow_text(base, text, size, fill, stroke, x, y, sw=14, angle=0, anchor="mm"):
    t = text_img(text, size, fill, stroke=stroke, sw=sw, bold=4)
    # 外側にもう一段白フチ＋影
    outer = text_img(text, size, (255, 255, 255), stroke=(255, 255, 255), sw=sw + 10, bold=4)
    shadow = Image.new("RGBA", outer.size, (0, 0, 0, 0))
    shadow.putalpha(outer.getchannel("A").point(lambda v: int(v * 0.6)))
    shadow = shadow.filter(ImageFilter.GaussianBlur(6))
    layer = Image.new("RGBA", (outer.width + 20, outer.height + 20), (0, 0, 0, 0))
    layer.alpha_composite(shadow, (16, 16))
    layer.alpha_composite(outer, (0, 0))
    layer.alpha_composite(t, ((outer.width - t.width) // 2, (outer.height - t.height) // 2))
    if angle:
        layer = layer.rotate(angle, expand=True, resample=Image.BICUBIC)
    if anchor == "mm":
        x, y = x - layer.width // 2, y - layer.height // 2
    base.alpha_composite(layer, (int(x), int(y)))


def badge(base, text, x, y, bg, fg, size=44, angle=-4):
    t = text_img(text, size, fg, stroke=fg, sw=0, bold=2)
    box = Image.new("RGBA", (t.width + 50, t.height + 26), (0, 0, 0, 0))
    d = ImageDraw.Draw(box)
    d.rounded_rectangle([0, 0, box.width - 1, box.height - 1], 16, fill=bg, outline=(255, 255, 255), width=6)
    box.alpha_composite(t, (25, 13))
    box = box.rotate(angle, expand=True, resample=Image.BICUBIC)
    base.alpha_composite(box, (int(x - box.width / 2), int(y - box.height / 2)))


def arrow(base, x0, y, x1, color):
    d = ImageDraw.Draw(base)
    d.polygon([(x0, y - 22), (x1 - 50, y - 22), (x1 - 50, y - 52), (x1, y), (x1 - 50, y + 52),
               (x1 - 50, y + 22), (x0, y + 22)], fill=color, outline=(255, 255, 255), width=6)


def side_panel(base, x0, color):
    """右側を斜めにカラー帯で覆う。"""
    panel = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(panel)
    d.polygon([(x0 + 120, 0), (W, 0), (W, H), (x0, H)], fill=color)
    d.line([(x0 + 120, 0), (x0, H)], fill=(255, 255, 255, 255), width=12)
    base.alpha_composite(panel)


def thumb_a(src):
    """タクシーで頬に手 × 予算50万→2パック"""
    img = punch(grab(src, "fdc0cff4", 31.5)).crop((120, 40, 1080, 580)).resize((W, H), Image.LANCZOS)
    base = img.convert("RGBA")
    side_panel(base, 690, (15, 15, 25, 235))
    glow_text(base, "予算", 92, (255, 255, 255), (0, 0, 0), 1010, 95)
    glow_text(base, "50万", 200, (255, 30, 50), (0, 0, 0), 1015, 250, angle=3)
    arrow(base, 820, 405, 1210, (255, 214, 0))
    glow_text(base, "2パック", 150, (255, 214, 0), (0, 0, 0), 1000, 555, angle=-3)
    badge(base, "香川ポケカ巡り", 250, 70, (230, 30, 40), (255, 255, 255))
    badge(base, "※本人は大満足", 1110, 680, (255, 255, 255), (20, 20, 20), size=32, angle=0)
    return base.convert("RGB")


def thumb_b(src):
    """店の前で苦笑い × 荒らされたあと"""
    img = punch(grab(src, "2b12815f", 25.6)).crop((280, 0, 1080, 450)).resize((W, H), Image.LANCZOS)
    base = img.convert("RGBA")
    side_panel(base, 700, (230, 30, 40, 230))
    glow_text(base, "香川No.1", 96, (255, 255, 255), (0, 0, 0), 1010, 110)
    glow_text(base, "ショップ", 96, (255, 255, 255), (0, 0, 0), 1010, 230)
    glow_text(base, "荒らされ", 150, (255, 214, 0), (0, 0, 0), 980, 420, angle=-4)
    glow_text(base, "たあと", 150, (255, 214, 0), (0, 0, 0), 1010, 580, angle=-4)
    badge(base, "予算50万の美容師", 270, 70, (20, 20, 20), (255, 214, 0))
    return base.convert("RGB")


if __name__ == "__main__":
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    out = Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    thumb_a(sys.argv[1]).save(out / "thumbnail_A.jpg", quality=92)
    thumb_b(sys.argv[1]).save(out / "thumbnail_B.jpg", quality=92)
    print(out / "thumbnail_A.jpg", out / "thumbnail_B.jpg")
