"""横動画（約5分）の本編を、撮影素材7本から自動編集する。

使い方:
    python3 edit_main.py <素材フォルダ> <出力.mp4>

素材フォルダには撮影順の7本（ファイル名にIDを含むもの）を置く。
字幕・テロップ・ズーム・効果音・BGM（すべてこのスクリプト内で合成）を入れて書き出す。
"""
import glob
import math
import subprocess
import sys
import tempfile
import wave
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

W, H, FPS, SR = 1920, 1080, 30, 48000
FONT = next(p for p in [
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Black.ttc",
    "/usr/share/fonts/opentype/ipafont-gothic/ipag.ttf",
    "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
] if Path(p).exists())

CLIP_IDS = {
    "c1": "fdc0cff4", "c2": "27d49b71", "c3": "a6829d58", "c4": "2b12815f",
    "c5": "205182e3", "c6": "3885215b", "c7": "aee27b9a",
}

Y = "yuma"    # 主役（黄色字幕）
C = "cam"     # 撮影者（白字幕）

# ---------------------------------------------------------------- 字幕
SUBS = {
    "c1": [
        (1.7, 3.6, "行くしかない、もう全力で。", Y),
        (4.8, 6.2, "全回りだな。", Y),
        (6.3, 8.4, "え？福袋、これめっちゃあるの？", Y),
        (8.8, 11.2, "え、最高すぎるんだけど。", Y),
        (12.3, 13.8, "ポケカ巡りですか？", C),
        (14.1, 15.6, "当然だろ。", Y),
        (16.8, 18.3, "予算は50万くらいです。", Y),
        (18.4, 19.4, "予算50万！？", C),
        (19.5, 21.4, "撮ってるよ、この子。", Y),
        (21.8, 23.8, "撮ってるよ、この子。", Y),
        (24.3, 27.5, "えーと、今回の予算は50万くらいです。", Y),
        (27.5, 28.7, "50万くらいで。", Y),
        (28.7, 30.9, "正月はどれくらいですか？", C),
        (30.9, 32.9, "正月は33万使いました。", Y),
        (33.5, 37.3, "じゃあ、もう1ヶ月で約90万くらいですか？", C),
        (37.7, 38.9, "そうだね。", Y),
        (39.6, 42.0, "楽しいことはポケモンカードしかないからね、今。", Y),
        (42.3, 44.0, "ポケカ集めのみですか？", C),
        (44.0, 44.9, "そう。", Y),
        (45.0, 49.6, "じゃあ今回の四国ツアーは何店舗くらい行くんですか？", C),
        (49.6, 51.2, "ポケカ巡りで。", C),
        (51.4, 52.9, "時間の許す限り。", Y),
        (53.2, 54.3, "全部ですか？", C),
        (54.7, 56.2, "じゃあ、巡りましょう。", C),
        (56.4, 57.8, "行ける限り。", Y),
    ],
    "c2": [
        (1.2, 5.9, "はい、ちょっと今、緊急で寄り道します。", C),
        (6.5, 8.6, "高松の一番有名なカードショップ。", Y),
        (8.6, 10.5, "有名なカードショップですか？一番？", C),
        (11.1, 12.6, "俺、昨日調べてたんだよね。", Y),
        (12.6, 15.6, "調べてたんですか？ここが一番有名なんですね。", C),
        (15.6, 17.6, "一番目に出てきて。", Y),
        (18.2, 20.5, "じゃあちょっと今から、ここ寄りまーす。", C),
        (20.5, 21.5, "ありがとうございます、すみません。", Y),
    ],
    "c3": [
        (0.7, 1.8, "ありがとうございます。", Y),
        (5.7, 10.9, "一番有名なカードショップに着きました。", C),
        (15.4, 19.6, "香川で一番有名らしいです、ここが。", C),
        (21.0, 23.3, "置いてかれましたね、ユウマさんに。", C),
    ],
    "c4": [
        (11.3, 15.5, "ユウマさんを待ってます。", C),
        (15.5, 20.5, "まだ出てきません。", C),
        (21.3, 22.6, "どうでしたか？", C),
        (23.0, 23.8, "なかったです。", Y),
        (23.8, 24.5, "なかったですか？", C),
        (24.5, 25.6, "荒らされたあと。", Y),
        (25.6, 27.6, "荒らされたあと。じゃあ、次に行きましょう。", C),
    ],
    "c5": [
        (4.9, 8.5, "はい、今ホテルから出てきて", C),
        (8.5, 10.6, "一回、打ち合わせ前に", C),
        (11.6, 14.3, "どこ行くんですか、今から？", C),
        (15.0, 16.0, "ブックオフ。", Y),
        (16.6, 17.9, "香川のブックオフですか？", C),
        (17.9, 19.6, "香川のブックオフ、3軒回りたい。", Y),
        (19.6, 22.2, "3軒回りたい。何しに行くんですか？", C),
        (22.2, 23.4, "お宝を探して。", Y),
        (23.4, 26.2, "あ、お宝。ユウマさんの言うお宝は…", C),
        (26.2, 27.4, "ポケカ。", Y),
        (28.0, 29.8, "ポケカ巡りですね。", C),
        (30.7, 32.0, "ブックオフ1軒目。", C),
        (32.0, 35.0, "行けると思います。", Y),
        (37.6, 40.8, "ブックオフどれぐらいなんですか、距離は？", C),
        (40.8, 42.6, "あ、でもすぐ。3キロ。", Y),
        (42.6, 44.3, "あ、本当ですか。", C),
        (44.7, 47.2, "じゃあ、できる限り回りましょう。", C),
        (47.2, 48.4, "回ろう。", Y),
    ],
    "c6": [
        (0.5, 4.6, "はい、お待たせしました。着きましたね。", C),
        (6.5, 10.5, "ヤドン…ヤドンに会えました。", C),
        (10.5, 15.3, "やったー。ついに着きました。", C),
    ],
    "c7": [
        (1.2, 5.9, "はい、無事に着けたとのことで…買いました？", C),
        (8.5, 14.1, "2パック。でも、買いましたね。", Y),
        (16.3, 22.0, "ヤドン。去年の10月にリニューアルした…", Y),
        (22.0, 26.6, "あ、新しくできた。", Y),
        (27.4, 28.9, "これも良かったですね。", Y),
        (29.6, 30.6, "はい、帰ります。", Y),
    ],
}

# ---------------------------------------------------------------- ツッコミテロップ
# (開始, 終了, 文字, スタイル)
TELOPS = {
    "c1": [
        (1.8, 4.6, "朝からテンションMAX", "yellow"),
        (6.4, 9.0, "福袋に食いつく男", "pink"),
        (14.1, 16.4, "即答", "red"),
        (17.0, 20.5, "予算 50万円", "big"),
        (19.6, 24.0, "照れ隠し", "blue"),
        (31.0, 33.5, "正月だけで 33万円", "big"),
        (33.6, 38.9, "月 約90万円ペース", "red"),
        (39.7, 42.8, "名言いただきました", "yellow"),
        (51.4, 58.5, "全店制覇の構え", "pink"),
    ],
    "c2": [
        (1.2, 5.9, "緊急寄り道", "red"),
        (11.1, 15.0, "前日に下調べ済み", "yellow"),
        (15.6, 18.0, "検索1位", "blue"),
    ],
    "c3": [
        (2.0, 5.6, "ダッシュ", "pink"),
        (5.8, 11.0, "香川No.1 カードショップ", "yellow"),
        (21.0, 23.6, "撮影者、置いていかれる", "blue"),
    ],
    "c4": [
        (0.0, 11.2, "待機中… ×4", "gray"),
        (23.0, 24.4, "収穫ゼロ", "big"),
        (24.5, 27.6, "荒らされたあと", "sad"),
    ],
    "c5": [
        (4.9, 10.6, "夜の部、スタート", "yellow"),
        (15.0, 16.4, "即答", "red"),
        (17.9, 21.5, "3軒ハシゴ予定", "pink"),
        (26.2, 28.0, "知ってた", "blue"),
        (40.8, 43.0, "3キロは“すぐ”", "yellow"),
        (47.2, 49.7, "回ろう（キリッ）", "pink"),
    ],
    "c6": [
        (6.5, 10.5, "香川のアイドル", "pink"),
        (10.5, 15.5, "ついに到着", "yellow"),
    ],
    "c7": [
        (8.5, 14.1, "予算50万 → 2パック", "big"),
        (16.3, 22.0, "解説が始まる", "blue"),
        (27.4, 29.2, "満足そう", "yellow"),
        (29.6, 30.9, "撤収", "red"),
    ],
}

# ズーム（開始, 終了, 倍率）
ZOOMS = {
    "c1": [(14.1, 15.6, 1.3), (16.8, 18.4, 1.2), (18.4, 19.4, 1.45), (19.5, 23.8, 1.25),
           (30.9, 33.0, 1.35), (39.6, 42.0, 1.2), (56.4, 58.0, 1.3)],
    "c2": [(11.1, 12.6, 1.25)],
    "c4": [(23.0, 23.8, 1.5), (24.5, 25.6, 1.7)],
    "c5": [(15.0, 16.0, 1.4), (26.2, 27.4, 1.4), (47.2, 48.4, 1.3)],
    "c7": [(8.5, 14.1, 1.35), (27.4, 28.9, 1.25)],
}

# ---------------------------------------------------------------- 構成
# ("clip", id, 開始, 終了, {speed, fx, gain})  /  ("card", 名前, 秒)
TIMELINE = [
    ("clip", "c1", 16.6, 18.4, {}),
    ("clip", "c1", 30.8, 32.9, {}),
    ("card", "tease", 2.0),
    ("clip", "c7", 8.2, 14.3, {}),
    ("card", "title", 5.0),
    ("card", "profile", 8.0),
    ("card", "ch1", 3.0),
    ("clip", "c1", 0.0, 58.9, {}),
    ("card", "ch2", 3.0),
    ("clip", "c2", 0.0, 21.8, {}),
    ("clip", "c3", 0.0, 23.8, {}),
    ("clip", "c4", 0.0, 11.2, {"speed": 4.0}),
    ("clip", "c4", 11.2, 29.4, {}),
    ("card", "replay", 1.5),
    ("clip", "c4", 22.8, 25.7, {"speed": 0.5, "fx": "mono"}),
    ("card", "recap", 5.0),
    ("card", "ch3", 3.0),
    ("clip", "c5", 0.0, 50.0, {}),
    ("card", "replay", 1.5),
    ("clip", "c5", 14.8, 16.3, {"speed": 0.4}),
    ("card", "ch4", 3.0),
    ("clip", "c6", 0.0, 15.9, {}),
    ("clip", "c7", 0.0, 30.9, {}),
    ("card", "result", 11.0),
    ("card", "ending", 8.0),
]

STYLES = {  # 背景色, 文字色
    "yellow": ((255, 214, 0), (20, 20, 20)),
    "pink": ((255, 70, 150), (255, 255, 255)),
    "red": ((230, 30, 40), (255, 255, 255)),
    "blue": ((30, 110, 255), (255, 255, 255)),
    "gray": ((60, 60, 60), (255, 255, 255)),
    "sad": ((40, 60, 110), (200, 220, 255)),
}


# ================================================================ 文字描画
@lru_cache(maxsize=None)
def font(size):
    return ImageFont.truetype(FONT, size)


def text_img(text, size, fill, stroke=(0, 0, 0), sw=8, bold=3):
    f = font(size)
    l, t, r, b = f.getbbox(text)
    pad = sw + bold + 6
    im = Image.new("RGBA", (r - l + pad * 2, b - t + pad * 2), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    if sw:
        d.text((pad - l, pad - t), text, font=f, fill=stroke, stroke_width=sw + bold, stroke_fill=stroke)
    d.text((pad - l, pad - t), text, font=f, fill=fill, stroke_width=bold, stroke_fill=fill)
    return im


def wrap(text, size, max_w):
    if font(size).getlength(text) <= max_w:
        return [text]
    best, cut = 1e9, len(text) // 2
    for i in range(1, len(text)):
        if text[i - 1] in "、。？！…　 ":
            if abs(i - len(text) / 2) < best:
                best, cut = abs(i - len(text) / 2), i
    return [text[:cut].strip(), text[cut:].strip()]


@lru_cache(maxsize=None)
def subtitle_img(text, who):
    fill = (255, 230, 60) if who == Y else (255, 255, 255)
    lines = [text_img(s, 62, fill, sw=7) for s in wrap(text, 62, W - 240)]
    w = max(i.width for i in lines)
    h = sum(i.height for i in lines) - 10 * (len(lines) - 1)
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    y = 0
    for li in lines:
        im.alpha_composite(li, ((w - li.width) // 2, y))
        y += li.height - 10
    return im


@lru_cache(maxsize=None)
def telop_img(text, style):
    if style == "big":
        im = text_img(text, 150, (255, 40, 60), stroke=(255, 255, 255), sw=12)
        out = Image.new("RGBA", (im.width + 20, im.height + 20), (0, 0, 0, 0))
        shadow = Image.new("RGBA", im.size, (0, 0, 0, 0))
        shadow.putalpha(im.getchannel("A"))
        out.alpha_composite(shadow, (14, 14))
        out.alpha_composite(im, (0, 0))
        return out
    bg, fg = STYLES[style]
    t = text_img(text, 72, fg, stroke=fg, sw=0, bold=2)
    box = Image.new("RGBA", (t.width + 60, t.height + 30), (0, 0, 0, 0))
    d = ImageDraw.Draw(box)
    d.rounded_rectangle([6, 6, box.width - 1, box.height - 1], 18, fill=(0, 0, 0, 160))
    d.rounded_rectangle([0, 0, box.width - 7, box.height - 7], 18, fill=bg + (255,), outline=(255, 255, 255), width=5)
    box.alpha_composite(t, (27, 12))
    return box.rotate(-3, expand=True, resample=Image.BICUBIC)


def pop_scale(dt):
    if dt >= 0.2:
        return 1.0
    p = dt / 0.2
    return 1.0 + 0.5 * (1 - p) ** 2 * math.cos(p * 3)


def paste(frame, im, cx, cy, scale=1.0):
    if scale != 1.0:
        im = im.resize((max(1, int(im.width * scale)), max(1, int(im.height * scale))), Image.BILINEAR)
    frame.alpha_composite(im, (int(cx - im.width / 2), int(cy - im.height / 2)))


# ================================================================ カード
def stripes(bg, t, color=None):
    im = Image.new("RGBA", (W, H), bg + (255,))
    d = ImageDraw.Draw(im)
    c = color or tuple(min(255, v + 22) for v in bg)
    off = int(t * 120) % 160
    for x in range(-H - 160, W + 160, 160):
        d.polygon([(x + off, 0), (x + off + 70, 0), (x + off + 70 + H, H), (x + off + H, H)], fill=c + (255,))
    return im


def centered(frame, im, cy, t, appear, cx=W // 2):
    if t >= appear:
        paste(frame, im, cx, cy, pop_scale(t - appear))


def render_card(name, t, dur):
    if name == "tease":
        f = Image.new("RGBA", (W, H), (0, 0, 0, 255))
        centered(f, text_img("そして迎えた結末は――", 100, (255, 255, 255)), H / 2, t, 0.1)
        return f
    if name == "replay":
        f = Image.new("RGBA", (W, H), (0, 0, 0, 255))
        centered(f, text_img("もう一度ご覧ください", 110, (255, 230, 60)), H / 2, t, 0.05)
        return f
    if name == "title":
        f = stripes((25, 25, 40), t, (40, 40, 70))
        centered(f, text_img("予算50万の美容師", 120, (255, 255, 255)), 300, t, 0.1)
        centered(f, text_img("香川でポケカ巡り", 170, (255, 214, 0)), 520, t, 0.5)
        centered(f, text_img("したら、結果がヤバかった", 120, (255, 70, 150)), 740, t, 1.0)
        centered(f, text_img("BEAUTY SHIFT", 56, (200, 200, 200), sw=5), 960, t, 1.6)
        return f
    if name == "profile":
        f = stripes((255, 214, 0), t, (255, 228, 80))
        centered(f, telop_img("今回の主役", "red"), 140, t, 0.0)
        centered(f, text_img("ユウマさん", 140, (20, 20, 20), stroke=(255, 255, 255), sw=10), 300, t, 0.3)
        rows = [("本業", "美容師"), ("趣味", "ポケカ（というか人生）"),
                ("正月の出費", "33万円"), ("今月のペース", "約90万円"), ("今回の予算", "50万円")]
        for i, (k, v) in enumerate(rows):
            if t >= 1.0 + i * 0.6:
                row = Image.new("RGBA", (1300, 104), (0, 0, 0, 0))
                d = ImageDraw.Draw(row)
                d.rounded_rectangle([0, 0, 1299, 103], 20, fill=(20, 20, 20, 235))
                row.alpha_composite(text_img(k, 52, (255, 214, 0), sw=0, bold=1), (30, 22))
                vi = text_img(v, 58, (255, 255, 255), sw=0, bold=2)
                row.alpha_composite(vi, (1270 - vi.width, 18))
                paste(f, row, W / 2, 470 + i * 120, pop_scale(t - 1.0 - i * 0.6))
        return f
    if name.startswith("ch"):
        n = int(name[2:])
        titles = {1: ("出発", "行くしかない、全力で"), 2: ("香川No.1カードショップ", "検索1位に突撃"),
                  3: ("夜のブックオフ巡り", "お宝を探して"), 4: ("ポケモンセンター カガワ", "ついに聖地へ")}
        main, sub = titles[n]
        f = stripes((20, 20, 20), t, (35, 35, 35))
        slide = min(1.0, t / 0.35)
        bar = Image.new("RGBA", (W, 300), (255, 214, 0, 255))
        f.alpha_composite(bar, (int(-W + W * slide), H // 2 - 150))
        centered(f, text_img(f"第{n}章", 80, (255, 255, 255)), 300, t, 0.2)
        centered(f, text_img(main, 120, (20, 20, 20), stroke=(255, 255, 255), sw=8), H / 2, t, 0.4)
        centered(f, text_img(f"〜{sub}〜", 64, (255, 255, 255)), 780, t, 0.8)
        return f
    if name == "recap":
        f = stripes((40, 60, 110), t)
        centered(f, telop_img("ここまでの戦果", "gray"), 200, t, 0.0)
        centered(f, text_img("ゲットしたカード：0枚", 110, (255, 255, 255)), 450, t, 0.6)
        centered(f, text_img("残り予算：500,000円", 110, (255, 214, 0)), 650, t, 1.6)
        centered(f, text_img("（まだ1円も減ってない）", 64, (200, 220, 255)), 820, t, 2.6)
        return f
    if name == "result":
        f = stripes((120, 0, 30), t, (150, 10, 45))
        centered(f, text_img("最終結果発表", 130, (255, 214, 0)), 150, t, 0.0)
        items = [(2.2, "予算", "500,000円"), (3.4, "回った店", "カードショップ・ブックオフ・ポケセン"),
                 (4.6, "買ったもの", "2パック")]
        for i, (a, k, v) in enumerate(items):
            if t >= a:
                row = Image.new("RGBA", (1600, 120), (0, 0, 0, 0))
                d = ImageDraw.Draw(row)
                d.rounded_rectangle([0, 0, 1599, 119], 22, fill=(255, 255, 255, 240))
                row.alpha_composite(text_img(k, 56, (120, 0, 30), sw=0, bold=1), (36, 28))
                vi = text_img(v, 66 if i < 2 else 80, (20, 20, 20), sw=0, bold=2)
                row.alpha_composite(vi, (1564 - vi.width, (120 - vi.height) // 2))
                paste(f, row, W / 2, 360 + i * 150, pop_scale(t - a))
        centered(f, text_img("でも本人は大満足", 120, (255, 255, 255), stroke=(255, 40, 60), sw=10), 900, t, 7.0)
        return f
    if name == "ending":
        f = stripes((255, 214, 0), t, (255, 228, 80))
        centered(f, text_img("残り予算の行方は…", 110, (20, 20, 20), stroke=(255, 255, 255), sw=8), 260, t, 0.2)
        centered(f, text_img("次回へ続く！", 170, (230, 30, 40), stroke=(255, 255, 255), sw=12), 480, t, 1.0)
        centered(f, telop_img("チャンネル登録・高評価よろしくお願いします", "red"), 760, t, 2.2)
        centered(f, text_img("※投資・売買は自己責任で。本動画は投資を推奨するものではありません", 34, (40, 40, 40), sw=0, bold=1), 1010, t, 0.0)
        return f
    raise ValueError(name)


# ================================================================ 素材
def find_clips(src):
    out = {}
    for k, ident in CLIP_IDS.items():
        hits = glob.glob(str(Path(src) / f"*{ident}*"))
        if not hits:
            sys.exit(f"素材が見つかりません: {ident}")
        out[k] = hits[0]
    return out


def read_audio(path, a, b):
    raw = subprocess.run(["ffmpeg", "-loglevel", "error", "-ss", str(a), "-t", str(b - a), "-i", path,
                          "-ac", "1", "-ar", str(SR), "-f", "f32le", "-"], capture_output=True).stdout
    return np.frombuffer(raw, np.float32).astype(np.float64)


def clip_gain(path):
    x = read_audio(path, 0, 9999)
    rms = np.sqrt(np.mean(x ** 2)) + 1e-9
    return min(8.0, 0.09 / rms)


def frames_of(path, a, b, speed):
    vf = f"setpts=PTS/{speed},fps={FPS},scale={W}:{H}" if speed != 1 else f"fps={FPS},scale={W}:{H}"
    p = subprocess.Popen(["ffmpeg", "-loglevel", "error", "-ss", str(a), "-t", str(b - a), "-i", path,
                          "-vf", vf, "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], stdout=subprocess.PIPE)
    n = int(round((b - a) / speed * FPS))
    last = None
    for _ in range(n):
        buf = p.stdout.read(W * H * 3)
        if len(buf) == W * H * 3:
            last = np.frombuffer(buf, np.uint8).reshape(H, W, 3)
        yield last
    p.stdout.close()
    p.wait()


def zoom_at(cid, t):
    for s, e, z in ZOOMS.get(cid, []):
        if s <= t < e:
            return z
    return 1.0


# ================================================================ 効果音・BGM
def env(n, k):
    return np.exp(-np.arange(n) / SR * k)


def se(kind):
    rng = np.random.default_rng(len(kind))
    if kind == "pop":
        n = int(0.09 * SR); t = np.arange(n) / SR
        return 0.35 * np.sin(2 * np.pi * (700 + 900 * t / t[-1]) * t) * env(n, 30)
    if kind == "don":
        n = int(0.7 * SR); t = np.arange(n) / SR
        return 0.9 * np.sin(2 * np.pi * (45 + 120 * np.exp(-t * 18)) * t) * env(n, 5) + 0.2 * rng.standard_normal(n) * env(n, 30)
    if kind == "whoosh":
        n = int(0.45 * SR)
        x = np.cumsum(rng.standard_normal(n)); x -= np.convolve(x, np.ones(40) / 40, "same")
        return 0.25 * x / np.abs(x).max() * np.sin(np.linspace(0, np.pi, n))
    if kind == "sad":
        out = []
        for f, d in [(392, .45), (370, .45), (349, .45), (330, 1.3)]:
            n = int(d * SR); t = np.arange(n) / SR
            ph = 2 * np.pi * f * t + (2 * np.sin(2 * np.pi * 6 * t) if d > 1 else 0)
            w = sum(np.sin(k * ph) / k for k in range(1, 7))
            out.append(0.25 * w * np.minimum(1, t * 30) * np.minimum(1, (d - t) * 8))
        return np.concatenate(out)
    if kind == "drumroll":
        n = int(2.0 * SR); t = np.arange(n) / SR
        roll = rng.standard_normal(n) * (0.5 + 0.5 * np.sin(2 * np.pi * 18 * t) ** 2) * (0.2 + 0.4 * t / 2)
        m = int(1.4 * SR)
        crash = rng.standard_normal(m) * env(m, 3) * 0.6
        return np.concatenate([roll * 0.5, crash])
    if kind == "kira":
        n = int(1.2 * SR); t = np.arange(n) / SR
        return 0.25 * sum(np.sin(2 * np.pi * f * t) * env(n, 3 + i) for i, f in enumerate((1568, 2093, 2637, 3136)))
    raise ValueError(kind)


def bgm(total):
    bpm = 118
    beat = 60 / bpm
    n = int(total * SR) + SR
    out = np.zeros(n)
    chords = [(261.6, 329.6, 392.0), (196.0, 246.9, 293.7), (220.0, 261.6, 329.6), (174.6, 220.0, 261.6)]
    rng = np.random.default_rng(3)
    nb = int(total / beat) + 1
    for b in range(nb):
        s = int(b * beat * SR)
        L = min(int(beat * SR), n - s)
        if L <= 0:
            break
        t = np.arange(L) / SR
        ch = chords[(b // 4) % 4]
        out[s:s + L] += 0.5 * np.sin(2 * np.pi * (50 + 90 * np.exp(-t * 35)) * t) * np.exp(-t * 10)  # kick
        if b % 2 == 1:
            out[s:s + L] += 0.12 * rng.standard_normal(L) * np.exp(-t * 25)  # snare
        out[s:s + L] += 0.10 * np.sign(np.sin(2 * np.pi * ch[0] / 2 * t)) * np.exp(-t * 4)  # bass
        for k in range(4):  # 8分アルペジオ
            ss = s + int(k * beat / 4 * SR)
            LL = min(int(beat / 4 * SR), n - ss)
            tt = np.arange(LL) / SR
            f = ch[[0, 1, 2, 1][k]] * 2
            out[ss:ss + LL] += 0.06 * (2 * ((tt * f) % 1) - 1) * np.exp(-tt * 14)
            hs = ss + LL // 2
            out[hs:hs + LL // 3] += 0.03 * rng.standard_normal(len(out[hs:hs + LL // 3])) * np.exp(-np.arange(len(out[hs:hs + LL // 3])) / SR * 60)
    return out / np.abs(out).max()


# ================================================================ 書き出し
def main(src, out_path):
    clips = find_clips(src)
    gains = {k: clip_gain(p) for k, p in clips.items()}

    # 尺の計算
    spans = []
    cur = 0.0
    for item in TIMELINE:
        if item[0] == "card":
            d = item[2]
        else:
            _, cid, a, b, o = item
            d = (b - a) / o.get("speed", 1.0)
        spans.append((cur, d))
        cur += d
    total = cur
    print(f"総尺 {total:.1f}秒 ({int(total // 60)}分{int(total % 60)}秒)")

    voice = np.zeros(int(total * SR) + SR)
    sfx = np.zeros_like(voice)
    bgm_level = np.full_like(voice, 0.10)

    def add(buf, x, at):
        s = int(at * SR)
        e = min(len(buf), s + len(x))
        buf[s:e] += x[:e - s]

    with tempfile.TemporaryDirectory() as tmp:
        vid = Path(tmp) / "v.mp4"
        enc = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
                                "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "veryfast",
                                "-crf", "20", "-pix_fmt", "yuv420p", str(vid)], stdin=subprocess.PIPE)
        for item, (t0, dur) in zip(TIMELINE, spans):
            print(f"  {t0:6.1f}s  {item[:4]}", flush=True)
            if item[0] == "card":
                name = item[1]
                bgm_level[int(t0 * SR):int((t0 + dur) * SR)] = 0.22
                add(sfx, se("whoosh"), t0)
                if name == "result":
                    add(sfx, se("drumroll"), t0 + 0.2)
                    for a in (3.4, 4.6):
                        add(sfx, se("pop"), t0 + a)
                    add(sfx, se("kira"), t0 + 7.0)
                if name in ("recap",):
                    add(sfx, se("don"), t0 + 0.6)
                if name in ("title", "ending"):
                    add(sfx, se("kira"), t0 + 1.0)
                for i in range(int(round(dur * FPS))):
                    enc.stdin.write(render_card(name, i / FPS, dur).convert("RGB").tobytes())
                continue

            _, cid, a, b, o = item
            speed = o.get("speed", 1.0)
            fx = o.get("fx")
            # 音声：早回し・スローはピッチごと変える
            x = read_audio(clips[cid], a, b) * gains[cid]
            if speed != 1.0:
                idx = np.arange(0, len(x), speed)
                x = np.interp(idx, np.arange(len(x)), x)
            add(voice, x, t0)
            if fx == "mono" or speed < 1:
                bgm_level[int(t0 * SR):int((t0 + dur) * SR)] = 0.0
            # 効果音
            for s, e, text, style in TELOPS.get(cid, []):
                if a <= s < b and speed == 1.0:
                    at = t0 + (s - a)
                    add(sfx, se({"big": "don", "sad": "sad"}.get(style, "pop")), at)
                    if style == "sad":
                        bgm_level[int(at * SR):int((at + 3.0) * SR)] = 0.0
            # 映像
            for i, arr in enumerate(frames_of(clips[cid], a, b, speed)):
                ct = a + i / FPS * speed
                img = Image.fromarray(arr if arr is not None else np.zeros((H, W, 3), np.uint8))
                z = zoom_at(cid, ct) if speed == 1.0 else (1.25 if speed < 1 else 1.0)
                if z != 1.0:
                    cw, chh = W / z, H / z
                    img = img.resize((W, H), Image.BILINEAR, box=((W - cw) / 2, (H - chh) / 2 - (H - chh) * 0.15,
                                                                  (W + cw) / 2, (H + chh) / 2 - (H - chh) * 0.15))
                if fx == "mono":
                    img = ImageOps.grayscale(img).convert("RGB")
                frame = img.convert("RGBA")
                if speed != 1.0:
                    label = "スロー再生" if speed < 1 else f"早送り ×{speed:g}"
                    paste(frame, telop_img(label, "gray"), 260, 110)
                for s, e, text, style in TELOPS.get(cid, []):
                    if s <= ct < e:
                        dt = (ct - s) / speed
                        if style == "big":
                            sh = 8 * math.sin(dt * 60) if dt < 0.4 else 0
                            paste(frame, telop_img(text, style), W / 2 + sh, H / 2 - 60, pop_scale(dt))
                        else:
                            paste(frame, telop_img(text, style), W - 60 - telop_img(text, style).width / 2, 130, pop_scale(dt))
                for s, e, text, who in SUBS.get(cid, []):
                    if s <= ct < e:
                        si = subtitle_img(text, who)
                        paste(frame, si, W / 2, H - 70 - si.height / 2)
                enc.stdin.write(frame.convert("RGB").tobytes())
        enc.stdin.close()
        enc.wait()

        # 音声ミックス
        music = bgm(total)[:len(voice)]
        k = int(0.3 * SR)  # レベル変化をなめらかに
        lvl = np.convolve(bgm_level, np.ones(k) / k, "same")
        mix = voice + sfx + music * lvl
        mix = np.tanh(mix * 1.2) * 0.9
        wav = Path(tmp) / "a.wav"
        with wave.open(str(wav), "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR)
            w.writeframes((mix * 32767).astype(np.int16).tobytes())
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(vid), "-i", str(wav), "-c:v", "copy",
                        "-c:a", "aac", "-b:a", "192k", "-af", "loudnorm=I=-14:TP=-1.5", "-shortest",
                        "-movflags", "+faststart", str(out_path)], check=True)
    print(out_path)


def logo():
    return text_img("BEAUTY SHIFT", 30, (255, 255, 255), sw=4)


if __name__ == "__main__":
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    main(sys.argv[1], sys.argv[2])
