"""BEAUTY SHIFT 毛髪科学クイズ動画ジェネレーター
usage: python3 make_quiz.py <product_image> <out_dir>
出力: quiz_main.mp4 (1920x1080) / quiz_short.mp4 (1080x1920) / thumbnail_quiz.jpg
"""
import subprocess, sys, wave
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter

SRC, OUT = sys.argv[1], sys.argv[2]
FPS = 30
SR = 44100
GOTHIC = "/usr/share/fonts/truetype/fonts-japanese-gothic.ttf"
MINCHO = "/usr/share/fonts/opentype/ipafont-mincho/ipam.ttf"
SERIF = "/usr/share/fonts/truetype/freefont/FreeSerifBold.ttf"
INK = (30, 48, 42)
GREEN = (46, 125, 90)
RED = (190, 70, 60)
GOLD = (184, 148, 82)
CARD = (255, 255, 255)

# ------------------------------------------------------------ quiz content
# 商品について断定するのは画像から確認できる事実のみ。毛髪科学は一般論として出題。
QUESTIONS = [
    dict(
        tag="ラインナップ",
        intro_look=True,
        q="この8本のラインナップ。\nシャンプーは何種類？",
        choices=["1種類", "2種類", "3種類", "4種類"],
        ans=2,
        exp_title="正解は 3種類（SI / KE / CO）",
        exp="シャンプー3・トリートメント3・\nエマルジョンとオイルで全8アイテム。\nプロはまず「何本で、どう組まれているか」\nを見て、使い分けの設計を読み取る。",
    ),
    dict(
        tag="毛髪科学",
        q="健康な髪の表面が水をはじく（疎水性）のは、\nキューティクル最表面にある何のおかげ？",
        qv="健康な髪が水をはじく\n（疎水性）のは、\nキューティクル最表面の\n何のおかげ？",
        choices=["ケラチン", "18-MEA", "メラニン", "コルテックス"],
        ans=1,
        exp_title="正解は 18-MEA",
        exp="18-メチルエイコサン酸。\nキューティクル最表面に結合した脂質。\nカラー・ブリーチ・熱・摩擦で失われると、\n髪は水を吸いやすい「親水性」に傾く。",
        diagram="cuticle",
    ),
    dict(
        tag="毛髪科学",
        q="キューティクル同士や毛髪内部の細胞をつなぎ、\n水分や成分の通り道にもなる構造は？",
        choices=["メデュラ", "毛乳頭", "CMC", "皮脂膜"],
        ans=2,
        exp_title="正解は CMC（細胞膜複合体）",
        exp="細胞と細胞のすき間を埋める“接着剤”。\nダメージで流出すると、内部の水分や\nタンパク質が抜けやすくなる。",
        diagram="cmc",
    ),
    dict(
        tag="薬剤知識",
        q="パーマや縮毛矯正で、還元剤で切断し\n酸化剤で再結合させる結合は？",
        qv="パーマや縮毛矯正で\n還元剤で切断し\n酸化剤で再結合させる\n結合は？",
        choices=["水素結合", "イオン結合", "S-S結合", "ペプチド結合"],
        ans=2,
        exp_title="正解は S-S結合（シスチン結合）",
        exp="水素結合は水で切れて乾くと戻る\n＝ブローでつくる一時的な形。\nS-S結合は薬剤でしか動かない\n＝パーマ・縮毛矯正の持続する形。",
    ),
    dict(
        tag="カウンセリング",
        q="○か✕か？\n「パサつく髪には、とにかく重めの\nトリートメントを選べばいい」",
        choices=["○", "✕"],
        ans=1,
        exp_title="正解は ✕",
        exp="ブリーチを重ねたダメージ毛と、\n毛径が細く乾燥しやすい髪では必要なケアが違う。\n毛径・硬さ・毛量・クセ・施術履歴を\n診てから選ぶのがプロの順番。",
    ),
]

# ------------------------------------------------------------ helpers
def F(path, size):
    return ImageFont.truetype(path, size)

def ease(t):
    t = max(0.0, min(1.0, t))
    return t * t * (3 - 2 * t)

def back_out(t):
    t = max(0.0, min(1.0, t))
    c = 1.70158
    return 1 + (c + 1) * (t - 1) ** 3 + c * (t - 1) ** 2

def with_alpha(layer, a):
    if a >= 0.999:
        return layer
    l = layer.copy()
    l.putalpha(l.getchannel("A").point(lambda v: int(v * a)))
    return l

def paste(frame, layer, a=1.0, dx=0, dy=0):
    if a <= 0.001:
        return
    l = with_alpha(layer, a)
    if dx or dy:
        frame.alpha_composite(l, (int(dx), int(dy)) if dx >= 0 and dy >= 0 else (0, 0))
        if dx < 0 or dy < 0:
            pass
    else:
        frame.alpha_composite(l)

def shift(layer, dx, dy):
    if not dx and not dy:
        return layer
    out = Image.new("RGBA", layer.size, (0, 0, 0, 0))
    out.alpha_composite(layer, (0, 0), (max(0, -int(dx)), max(0, -int(dy))))
    if dx > 0 or dy > 0:
        out = Image.new("RGBA", layer.size, (0, 0, 0, 0))
        out.paste(layer, (int(dx), int(dy)), layer)
    return out

KINSOKU = "、。，．・：；？！）」』ー々ぁぃぅぇぉっゃゅょァィゥェォッャュョ"

def wrap(text, font, maxw):
    out = []
    for para in text.split("\n"):
        cur = ""
        for ch in para:
            if cur and font.getlength(cur + ch) > maxw and ch not in KINSOKU:
                out.append(cur); cur = ch
            else:
                cur += ch
        out.append(cur)
    return out

def mtext(d, xy, text, font, fill, spacing=1.35, anchor="m", stroke=0, maxw=None):
    lines = wrap(text, font, maxw) if maxw else text.split("\n")
    lh = font.size * spacing
    x, y = xy
    y0 = y - lh * (len(lines) - 1) / 2 if anchor == "m" else y
    for i, ln in enumerate(lines):
        d.text((x, y0 + i * lh), ln, font=font, fill=fill, anchor="mm" if anchor == "m" else "lm",
               stroke_width=stroke, stroke_fill=fill)

def layer(size):
    return Image.new("RGBA", size, (0, 0, 0, 0))

# ------------------------------------------------------------ product image (BRAND SITE button removed)
src = Image.open(SRC).convert("RGB")
a = np.asarray(src).astype(np.float32)
y0, y1, x0, x1 = 86, 160, 905, 1222
for y in range(y0, y1):
    t = (y - y0) / (y1 - y0)
    a[y, x0:x1] = a[y0, x0:x1] * (1 - t) + a[y1, x0:x1] * t
src = Image.fromarray(a.clip(0, 255).astype(np.uint8))
BIG = src.resize((src.width * 2, src.height * 2), Image.LANCZOS)

def product_crop(cx, cy, cw, W, H):
    ch = cw * H / W
    box = tuple(int(v * 2) for v in (cx - cw / 2, cy - ch / 2, cx + cw / 2, cy + ch / 2))
    return BIG.crop(box).resize((W, H), Image.BILINEAR)

# ------------------------------------------------------------ video builder
class Builder:
    def __init__(self, W, H, questions, name, timing):
        self.W, self.H, self.V = W, H, H > W
        self.qs, self.name, self.T = questions, name, timing
        self.s = W / 1920 if not self.V else 1080 / 1080
        self.events = []  # (time, kind)
        g = np.linspace(0, 1, H)[:, None]
        bg = np.zeros((H, W, 3))
        top, bot = np.array([238, 238, 236]), np.array([214, 216, 214])
        bg[:] = (top * (1 - g) + bot * g)[:, None, :][:, :, 0, :] if False else (top * (1 - g[:, :, None]) + bot * g[:, :, None])
        self.BG = Image.fromarray(bg.astype(np.uint8)).convert("RGBA")
        self.build_segments()

    # ---- layouts
    def L(self):
        W, H, V = self.W, self.H, self.V
        if V:
            return dict(brand_y=210, tag_y=380, q_y=600, q_font=62, choice_top=920, choice_h=140, choice_gap=30,
                        choice_w=920, cols=1, exp_top=900, exp_h=700, timer_y=820, exp_font=48, exp_title=56, qmax=960)
        return dict(brand_y=60, tag_y=150, q_y=300, q_font=58, choice_top=560, choice_h=170, choice_gap=40,
                    choice_w=760, cols=2, exp_top=520, exp_h=480, timer_y=470, exp_font=40, exp_title=56, qmax=1720)

    def brand_layer(self):
        l = layer((self.W, self.H)); d = ImageDraw.Draw(l)
        L = self.L()
        d.text((self.W / 2, L["brand_y"]), "B E A U T Y   S H I F T", font=F(SERIF, 34), fill=INK + (255,), anchor="mm")
        return l

    def question_layers(self, i, q):
        W, H, L = self.W, self.H, self.L()
        n = len(self.qs)
        head = layer((W, H)); d = ImageDraw.Draw(head)
        lab = f"Q{i + 1}"
        d.rounded_rectangle([W / 2 - 230, L["tag_y"] - 44, W / 2 + 230, L["tag_y"] + 44], 44, fill=INK + (255,))
        d.text((W / 2, L["tag_y"]), f"{lab} / {n}　{q['tag']}", font=F(GOTHIC, 40), fill=(255, 255, 255, 255), anchor="mm")
        qt = layer((W, H)); d = ImageDraw.Draw(qt)
        mtext(d, (W / 2, L["q_y"]), q.get("qv", q["q"]) if self.V else q["q"], F(GOTHIC, L["q_font"]), INK + (255,), stroke=1, maxw=L["qmax"])
        # choices
        boxes = []
        nc = len(q["choices"])
        cols = L["cols"] if nc > 2 else (1 if self.V else 2)
        rows = (nc + cols - 1) // cols
        cw, ch, gap = L["choice_w"], L["choice_h"], L["choice_gap"]
        if nc == 2 and not self.V:
            cw = 600; ch = 240
        if nc == 2 and self.V:
            ch = 230
        total_w = cols * cw + (cols - 1) * gap
        for k in range(nc):
            r, c = divmod(k, cols)
            x = (W - total_w) / 2 + c * (cw + gap)
            y = L["choice_top"] + r * (ch + gap)
            boxes.append((x, y, x + cw, y + ch))
        letters = "ABCD"
        def choice_img(k, state):
            l = layer((W, H)); d = ImageDraw.Draw(l)
            x0, y0, x1, y1 = boxes[k]
            fill = {"normal": CARD + (240,), "correct": GREEN + (255,), "dim": (255, 255, 255, 110)}[state]
            txt = {"normal": INK + (255,), "correct": (255, 255, 255, 255), "dim": (120, 128, 124, 255)}[state]
            d.rounded_rectangle([x0 + 6, y0 + 8, x1 + 6, y1 + 8], 28, fill=(0, 0, 0, 30 if state != "dim" else 10))
            d.rounded_rectangle([x0, y0, x1, y1], 28, fill=fill, outline=(INK + (60,)) if state == "normal" else None, width=2)
            big = nc == 2
            if not big:
                cx = x0 + 70
                circ = (INK if state == "normal" else (255, 255, 255) if state == "correct" else (170, 175, 172))
                d.ellipse([cx - 38, (y0 + y1) / 2 - 38, cx + 38, (y0 + y1) / 2 + 38], fill=circ + (255,))
                d.text((cx, (y0 + y1) / 2), letters[k], font=F(SERIF, 44),
                       fill=(GREEN if state == "correct" else (255, 255, 255)) + (255,), anchor="mm")
                d.text((x0 + 140, (y0 + y1) / 2), q["choices"][k], font=F(GOTHIC, 54), fill=txt, anchor="lm",
                       stroke_width=1, stroke_fill=txt)
            else:
                col = txt if state != "normal" else ((GREEN if k == 0 else RED) + (255,))
                d.text(((x0 + x1) / 2, (y0 + y1) / 2), q["choices"][k], font=F(GOTHIC, 150), fill=col, anchor="mm",
                       stroke_width=3, stroke_fill=col)
            return l
        normal = [choice_img(k, "normal") for k in range(nc)]
        final = [choice_img(k, "correct" if k == q["ans"] else "dim") for k in range(nc)]
        # explanation card
        ex = layer((W, H)); d = ImageDraw.Draw(ex)
        top, eh = L["exp_top"], L["exp_h"]
        mx = 60 if self.V else 140
        d.rounded_rectangle([mx + 8, top + 10, W - mx + 8, top + eh + 10], 36, fill=(0, 0, 0, 35))
        d.rounded_rectangle([mx, top, W - mx, top + eh], 36, fill=CARD + (250,))
        d.rounded_rectangle([mx, top, W - mx, top + 18], 9, fill=GREEN + (255,))
        has_diag = q.get("diagram") and not self.V
        tx = (mx + (W - mx)) / 2 if not has_diag else mx + (W - 2 * mx) * 0.36
        inner = (W - 2 * mx - 80) if not has_diag else (W - 2 * mx) * 0.66
        mtext(d, (tx, top + (110 if not self.V else 130)), q["exp_title"], F(GOTHIC, L["exp_title"]),
              GREEN + (255,), stroke=2, maxw=inner)
        mtext(d, (tx, top + eh / 2 + (60 if not self.V else 90)), q["exp"], F(GOTHIC, L["exp_font"]), INK + (255,),
              spacing=1.6, maxw=inner)
        if q.get("diagram"):
            if has_diag:
                self.draw_diagram(d, q["diagram"], (W - mx - 330, top + eh / 2 + 10), 190)
        # correct mark
        mark = layer((W, H)); d = ImageDraw.Draw(mark)
        return head, qt, boxes, normal, final, ex

    def draw_diagram(self, d, kind, c, r):
        cx, cy = c
        # 毛髪断面（模式図）
        d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(196, 160, 110, 255))          # cuticle
        rc = r * 0.84
        d.ellipse([cx - rc, cy - rc, cx + rc, cy + rc], fill=(130, 92, 60, 255))         # cortex
        for k in range(9):  # cortex cells
            ang = k / 9 * 2 * np.pi
            px, py = cx + np.cos(ang) * rc * 0.55, cy + np.sin(ang) * rc * 0.55
            d.ellipse([px - rc * 0.22, py - rc * 0.22, px + rc * 0.22, py + rc * 0.22], outline=(255, 230, 170, 255) if kind == "cmc" else (110, 76, 48, 255), width=4 if kind == "cmc" else 2)
        rm = r * 0.22
        d.ellipse([cx - rm, cy - rm, cx + rm, cy + rm], fill=(80, 56, 38, 255))           # medulla
        f = F(GOTHIC, 26)
        if kind == "cuticle":
            d.ellipse([cx - r - 8, cy - r - 8, cx + r + 8, cy + r + 8], outline=GREEN + (255,), width=8)
            d.text((cx, cy + r + 44), "最表面：18-MEA（疎水性）", font=f, fill=GREEN + (255,), anchor="mm")
        else:
            d.text((cx, cy + r + 44), "細胞のすき間：CMC", font=f, fill=GREEN + (255,), anchor="mm")
        d.text((cx, cy - r - 30), "毛髪断面（模式図）", font=F(GOTHIC, 24), fill=(110, 115, 112, 255), anchor="mm")

    # ---- segments
    def build_segments(self):
        T = self.T
        segs = []
        segs.append(("intro", T["intro"], None))
        for i, q in enumerate(self.qs):
            if q.get("intro_look"):
                segs.append(("look", T["look"], None))
            segs.append(("q", T["q_read"] + T["count"] + T["reveal"] + T["exp"], (i, q, self.question_layers(i, q))))
        segs.append(("outro", T["outro"], None))
        self.segs = segs
        self.dur = sum(s[1] for s in segs)
        self.brand = self.brand_layer()
        self.make_static()

    def make_static(self):
        W, H, V = self.W, self.H, self.V
        # intro
        l = layer((W, H)); d = ImageDraw.Draw(l)
        if V:
            d.rectangle([0, H * 0.52, W, H * 0.86], fill=(255, 255, 255, 215))
            d.text((W / 2, H * 0.58), "美容師なら", font=F(GOTHIC, 80), fill=INK + (255,), anchor="mm", stroke_width=2, stroke_fill=INK + (255,))
            d.text((W / 2, H * 0.66), "全問正解できる？", font=F(GOTHIC, 104), fill=GREEN + (255,), anchor="mm", stroke_width=3, stroke_fill=GREEN + (255,))
            d.text((W / 2, H * 0.75), f"毛髪科学クイズ {len(self.qs)}問", font=F(MINCHO, 60), fill=INK + (255,), anchor="mm")
            d.text((W / 2, H * 0.81), "B E A U T Y   S H I F T", font=F(SERIF, 38), fill=INK + (255,), anchor="mm")
        else:
            d.rectangle([0, H - 400, W, H - 60], fill=(255, 255, 255, 215))
            d.text((W / 2, H - 320), "美容師なら全問正解できる？", font=F(GOTHIC, 100), fill=GREEN + (255,), anchor="mm", stroke_width=3, stroke_fill=GREEN + (255,))
            d.text((W / 2, H - 200), f"毛髪科学クイズ {len(self.qs)}問", font=F(MINCHO, 62), fill=INK + (255,), anchor="mm")
            d.text((W / 2, H - 112), "B E A U T Y   S H I F T", font=F(SERIF, 38), fill=INK + (255,), anchor="mm")
        self.L_intro = l
        # look
        l = layer((W, H)); d = ImageDraw.Draw(l)
        y = H * 0.2 if V else 120
        d.rounded_rectangle([W / 2 - 360, y - 60, W / 2 + 360, y + 60], 60, fill=INK + (235,))
        d.text((W / 2, y), "この8本をよく見て！", font=F(GOTHIC, 60), fill=(255, 255, 255, 255), anchor="mm", stroke_width=1, stroke_fill=(255, 255, 255, 255))
        self.L_look = l
        # outro
        l = layer((W, H)); d = ImageDraw.Draw(l)
        cy = H / 2 - (120 if V else 60)
        d.text((W / 2, cy - 140), "何問正解できた？", font=F(GOTHIC, 96), fill=GREEN + (255,), anchor="mm", stroke_width=3, stroke_fill=GREEN + (255,))
        d.text((W / 2, cy - 20), "コメントで教えてください", font=F(GOTHIC, 56), fill=INK + (255,), anchor="mm")
        d.line([W / 2 - 220, cy + 70, W / 2 + 220, cy + 70], fill=INK + (160,), width=2)
        d.text((W / 2, cy + 150), "B E A U T Y   S H I F T", font=F(SERIF, 64), fill=INK + (255,), anchor="mm")
        d.text((W / 2, cy + 240), "美容師 齋藤勇磨", font=F(MINCHO, 50), fill=INK + (255,), anchor="mm")
        d.rounded_rectangle([W / 2 - 230, cy + 320, W / 2 + 230, cy + 420], 50, fill=RED + (255,))
        d.text((W / 2, cy + 370), "チャンネル登録", font=F(GOTHIC, 48), fill=(255, 255, 255, 255), anchor="mm", stroke_width=1, stroke_fill=(255, 255, 255, 255))
        self.L_outro = l

    def render(self, t):
        acc = 0
        for kind, dur, data in self.segs:
            if t < acc + dur or (kind == "outro"):
                return self.render_seg(kind, t - acc, dur, data, acc)
            acc += dur

    def product_bg(self, lt, dur, z0, z1, veil=0.0):
        W, H = self.W, self.H
        k = ease(lt / dur)
        if self.V:
            cw = 560 * (1 - k) + 470 * k
            img = product_crop(640 + (-140 + 280 * k), 470, cw, W, H) if False else product_crop(300 + 680 * k, 470, cw * 0.6, W, H)
        else:
            cw = z0 * (1 - k) + z1 * k
            img = product_crop(640, 450, cw, W, H)
        img = img.convert("RGBA")
        if veil:
            img = Image.blend(img, self.BG, veil)
        return img

    def render_seg(self, kind, lt, dur, data, start):
        W, H, T = self.W, self.H, self.T
        if kind == "intro":
            fr = self.product_bg(lt, dur, 1280, 1100)
            a = ease((lt - 0.5) / 0.6)
            paste(fr, shift(self.L_intro, 0, int((1 - a) * 40)), a)
            if lt < 0.6:
                fr = Image.blend(Image.new("RGBA", (W, H), (0, 0, 0, 255)), fr, ease(lt / 0.6))
            return fr
        if kind == "look":
            fr = self.product_bg(lt, dur, 1280, 1000)
            paste(fr, self.L_look, ease(lt / 0.4))
            return fr
        if kind == "outro":
            fr = self.BG.copy()
            paste(fr, self.L_outro, ease(lt / 0.6))
            if lt > dur - 0.8:
                fr = Image.blend(fr, Image.new("RGBA", (W, H), (0, 0, 0, 255)), ease((lt - (dur - 0.8)) / 0.8))
            return fr
        i, q, (head, qt, boxes, normal, final, ex) = data
        fr = self.BG.copy()
        if q.get("intro_look") and not self.V:
            # 右上に商品の小窓
            pass
        paste(fr, self.brand)
        tq, tc, tr = T["q_read"], T["count"], T["reveal"]
        paste(fr, shift(head, int((1 - back_out(lt / 0.5)) * -W * 0.3), 0) if lt < 0.5 else head, ease(lt / 0.3))
        paste(fr, shift(qt, 0, int((1 - ease((lt - 0.3) / 0.5)) * 30)), ease((lt - 0.3) / 0.5))
        reveal = tq + tc
        exp_start = reveal + tr
        # choices
        for k in range(len(normal)):
            ap = 1.0 + k * 0.18
            a = ease((lt - ap) / 0.35)
            if lt < reveal:
                paste(fr, shift(normal[k], 0, int((1 - back_out((lt - ap) / 0.4)) * 40)) if lt < ap + 0.4 else normal[k], a)
            else:
                fade = 1 - ease((lt - exp_start) / 0.4)
                b = ease((lt - reveal) / 0.25)
                paste(fr, normal[k], fade * (1 - b))
                paste(fr, final[k], fade * b)
        # timer
        d = ImageDraw.Draw(fr)
        L = self.L()
        if tq <= lt < reveal:
            rem = reveal - lt
            frac = rem / tc
            mg = 80 if self.V else 360
            bw = W - 2 * mg - 140
            x0 = mg
            y = L["timer_y"]
            d.rounded_rectangle([x0, y - 9, x0 + bw, y + 9], 9, fill=(200, 202, 200, 255))
            col = GOLD if rem > 2 else RED
            d.rounded_rectangle([x0, y - 9, x0 + max(18, bw * frac), y + 9], 9, fill=col + (255,))
            num = int(np.ceil(rem))
            r = 46
            cx, cyy = x0 + bw + 90, y
            pulse = 1 + 0.15 * max(0, 1 - ((rem % 1) / 0.25)) if rem % 1 > 0.75 else 1
            rr = r * pulse
            d.ellipse([cx - rr, cyy - rr, cx + rr, cyy + rr], fill=col + (255,))
            d.text((cx, cyy), str(num), font=F(SERIF, int(54 * pulse)), fill=(255, 255, 255, 255), anchor="mm")
        if reveal <= lt < exp_start + 0.4:
            a = ease((lt - reveal) / 0.2) * (1 - ease((lt - exp_start) / 0.4))
            mk = layer((W, H)); md = ImageDraw.Draw(mk)
            x0, y0, x1, y1 = boxes[q["ans"]]
            s = back_out((lt - reveal) / 0.35)
            cx, cy, rr = x1 - 40, y0, 70 * s
            md.ellipse([cx - rr, cy - rr, cx + rr, cy + rr], outline=RED + (255,), width=max(1, int(14 * s)))
            paste(fr, mk, a)
        if lt >= exp_start:
            a = ease((lt - exp_start - 0.2) / 0.45)
            paste(fr, shift(ex, 0, int((1 - back_out((lt - exp_start - 0.2) / 0.5)) * 60)), a)
        # segment fade
        if lt < 0.25:
            fr = Image.blend(self.BG, fr, ease(lt / 0.25))
        if lt > dur - 0.3:
            fr = Image.blend(fr, self.BG, ease((lt - (dur - 0.3)) / 0.3))
        return fr

    def sfx_events(self):
        ev = []
        acc = 0
        T = self.T
        for kind, dur, data in self.segs:
            if kind == "q":
                ev.append((acc + 0.05, "whoosh"))
                for k in range(len(data[1]["choices"])):
                    ev.append((acc + 1.0 + k * 0.18, "pop"))
                rv = acc + T["q_read"] + T["count"]
                for s in range(int(T["count"])):
                    ev.append((rv - T["count"] + s, "tick_hi" if T["count"] - s <= 3 else "tick"))
                ev.append((rv, "chime"))
            if kind == "look":
                ev.append((acc + 0.05, "whoosh"))
            if kind == "outro":
                ev.append((acc + 0.1, "chime"))
            acc += dur
        return ev

# ------------------------------------------------------------ audio
def synth_audio(dur, events, path):
    n = int(dur * SR)
    t = np.arange(n) / SR
    mus = np.zeros(n)
    bpm = 104
    beat = 60 / bpm
    def hz(m): return 440 * 2 ** ((m - 69) / 12)
    prog = [[57, 60, 64, 67], [53, 57, 60, 64], [48, 52, 55, 59], [55, 59, 62, 65]]  # Am7 Fmaj7 Cmaj7 G7
    bass = [45, 41, 48, 43]
    nb = int(dur / beat) + 1
    rng = np.random.default_rng(1)
    for b in range(nb):
        st = b * beat
        ch = prog[(b // 4) % 4]
        # bass on beats 1 and 3
        if b % 2 == 0:
            s = int(st * SR); e = min(n, s + int(beat * 1.8 * SR))
            lt = t[s:e] - st
            f = hz(bass[(b // 4) % 4])
            mus[s:e] += 0.22 * np.exp(-lt * 2.0) * (np.sin(2 * np.pi * f * lt) + 0.25 * np.sin(4 * np.pi * f * lt))
        # chord stab on offbeat
        s = int((st + beat / 2) * SR); e = min(n, s + int(0.35 * SR))
        if s < n:
            lt = t[s:e] - (st + beat / 2)
            env = np.exp(-lt * 9)
            for m in ch:
                f = hz(m + 12)
                mus[s:e] += 0.035 * env * (np.sin(2 * np.pi * f * lt) + 0.4 * np.sin(4 * np.pi * f * lt))
        # hat
        for off in (0, beat / 2):
            s = int((st + off) * SR); e = min(n, s + int(0.04 * SR))
            if s < n:
                mus[s:e] += 0.025 * rng.standard_normal(e - s) * np.exp(-np.arange(e - s) / SR * 120)
        # kick
        s = int(st * SR); e = min(n, s + int(0.18 * SR))
        lt = t[s:e] - st
        mus[s:e] += 0.18 * np.sin(2 * np.pi * (50 + 90 * np.exp(-lt * 30)) * lt) * np.exp(-lt * 18)
        # simple melody
        if b % 2 == 0:
            m = ch[(b // 2) % 4] + 24
            s = int(st * SR); e = min(n, s + int(beat * 1.5 * SR))
            lt = t[s:e] - st
            mus[s:e] += 0.03 * np.exp(-lt * 3) * np.sin(2 * np.pi * hz(m) * lt)
    sfx = np.zeros(n)
    def add(at, sig):
        s = int(at * SR)
        e = min(n, s + len(sig))
        if s < n:
            sfx[s:e] += sig[: e - s]
    for at, kind in events:
        if kind in ("tick", "tick_hi"):
            ln = int(0.07 * SR); lt = np.arange(ln) / SR
            f = 1500 if kind == "tick" else 2000
            add(at, 0.28 * np.sin(2 * np.pi * f * lt) * np.exp(-lt * 60))
        elif kind == "chime":
            ln = int(1.2 * SR); lt = np.arange(ln) / SR
            sig = np.zeros(ln)
            for k, m in enumerate([76, 79, 84]):
                d0 = int(k * 0.09 * SR)
                ll = lt[: ln - d0]
                sig[d0:] += 0.22 * np.exp(-ll * 3.5) * (np.sin(2 * np.pi * hz(m) * ll) + 0.3 * np.sin(4 * np.pi * hz(m) * ll))
            add(at, sig)
        elif kind == "pop":
            ln = int(0.08 * SR); lt = np.arange(ln) / SR
            add(at, 0.18 * np.sin(2 * np.pi * (400 + 900 * lt / 0.08) * lt) * np.exp(-lt * 40))
        elif kind == "whoosh":
            ln = int(0.45 * SR)
            noise = rng.standard_normal(ln)
            k = np.ones(40) / 40
            noise = np.convolve(noise, k, "same")
            env = np.sin(np.linspace(0, np.pi, ln)) ** 2
            add(at, 0.5 * noise * env)
    # duck music under ticks? keep simple: music at constant level
    fade = np.minimum(np.minimum(t / 1.0, 1), np.minimum((dur - t) / 1.5, 1))
    mix = mus * fade * 0.7 + sfx
    mix = mix / max(1e-9, np.abs(mix).max()) * 0.85
    st = np.stack([mix, mix], 1)
    with wave.open(path, "wb") as w:
        w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR)
        w.writeframes((st * 32767).astype(np.int16).tobytes())

def build(W, H, qs, name, timing, checks=()):
    b = Builder(W, H, qs, name, timing)
    wav = f"{OUT}/{name}.wav"
    synth_audio(b.dur, b.sfx_events(), wav)
    p = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
                          "-r", str(FPS), "-i", "-", "-i", wav, "-c:v", "libx264", "-preset", "medium", "-crf", "19",
                          "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags", "+faststart",
                          f"{OUT}/{name}.mp4"], stdin=subprocess.PIPE)
    nf = int(b.dur * FPS)
    for i in range(nf):
        fr = b.render(i / FPS).convert("RGB")
        p.stdin.write(fr.tobytes())
        if any(abs(i / FPS - c) < 0.5 / FPS for c in checks):
            fr.save(f"{OUT}/chk_{name}_{i:05d}.jpg", quality=80)
    p.stdin.close(); p.wait()
    print(name, f"{b.dur:.1f}s")
    return b

MAIN_T = dict(intro=4.5, look=3.0, q_read=3.5, count=5.0, reveal=1.2, exp=6.5, outro=6.0)
SHORT_T = dict(intro=2.5, look=2.0, q_read=3.0, count=4.0, reveal=1.0, exp=5.0, outro=4.0)

if __name__ == "__main__":
    mode = sys.argv[3] if len(sys.argv) > 3 else "all"
    if mode in ("all", "main"):
        build(1920, 1080, QUESTIONS, "quiz_main", MAIN_T, checks=(2.5, 6, 11, 16.5, 22, 30, 50, 90, 130, 134))
    if mode in ("all", "short"):
        build(1080, 1920, [QUESTIONS[3], QUESTIONS[1]], "quiz_short", SHORT_T, checks=(1.5, 5, 8.5, 11, 18, 33))
    if mode in ("all", "thumb"):
        b = Builder(1920, 1080, QUESTIONS, "x", MAIN_T)
        th = product_crop(640, 470, 1180, 1920, 1080).convert("RGBA")
        l = layer((1920, 1080)); d = ImageDraw.Draw(l)
        d.rectangle([0, 0, 1920, 430], fill=(255, 255, 255, 225))
        d.text((960, 140), "美容師なら全問正解できる？", font=F(GOTHIC, 120), fill=GREEN + (255,), anchor="mm", stroke_width=5, stroke_fill=GREEN + (255,))
        d.text((960, 300), "毛髪科学クイズ5問", font=F(GOTHIC, 110), fill=INK + (255,), anchor="mm", stroke_width=4, stroke_fill=INK + (255,))
        d.rounded_rectangle([1460, 880, 1880, 1020], 30, fill=INK + (235,))
        d.text((1670, 950), "BEAUTY SHIFT", font=F(SERIF, 56), fill=(255, 255, 255, 255), anchor="mm")
        th.alpha_composite(l)
        th.convert("RGB").resize((1280, 720), Image.LANCZOS).save(f"{OUT}/thumbnail_quiz.jpg", quality=92)
        print("thumb")
