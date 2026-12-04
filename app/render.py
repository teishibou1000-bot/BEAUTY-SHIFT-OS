"""クラウド側の自動編集(FFmpeg)。

入力: 台本(セクション)、各セクションの録音、素材(動画・写真)
出力: 長尺(16:9 1920x1080)、ショート3本(9:16 1080x1920)、サムネイル(1280x720)

編集の方針(ドキュメンタリー調・装飾は控えめ):
  - 縦のiPhone素材は、ぼかした同じ映像を背景に敷いて16:9に収める
  - 写真はゆっくり寄る(ケン・バーンズ)
  - 素材の元の音は使わず、本人のナレーションを主音声にする
  - 字幕は台本の文章を、録音の長さに合わせて区切って表示する
  - 冒頭にタイトル、最後にエンディング
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
from dataclasses import dataclass, field
from typing import Callable

from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

from . import analysis as A
from . import materials as M
from . import script_gen as S
from .storage import Storage

FPS = 30
LONG = (1920, 1080)
SHORT = (1080, 1920)
THUMB = (1280, 720)
LEAD, TAIL = 0.25, 0.45          # セクション前後の間(秒)
SHORT_MAX = 59.0
TITLE_SEC, END_SEC = 3.5, 4.0
MIN_SEG = 2.5
BRAND = "BEAUTY SHIFT"
TAGLINE = "美容師の仕事と美容業界の未来を変える。"

WHITE = (245, 245, 244)
SILVER = (201, 201, 206)
GRAY = (138, 138, 144)
BLACK = (11, 11, 12)

FONT_CANDIDATES = [
    os.environ.get("FONT_PATH", ""),
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/noto-cjk/NotoSansCJK-Bold.ttc",
    "/System/Library/Fonts/ヒラギノ角ゴシック W6.ttc",
]
ASS_FONT = os.environ.get("ASS_FONT", "Noto Sans CJK JP")


class RenderError(RuntimeError):
    pass


def font_path() -> str:
    for p in FONT_CANDIDATES:
        if p and os.path.exists(p):
            return p
    raise RenderError("日本語フォントが見つかりません(FONT_PATH を設定してください)")


def font(size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(font_path(), size, index=0)


def run(cmd: list[str], timeout: int = 1800) -> None:
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    if r.returncode != 0:
        raise RenderError("FFmpegでエラー: " + (r.stderr or "")[-600:])


def media_duration(path: str) -> float:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                        "-of", "csv=p=0", path], capture_output=True, text=True, timeout=60)
    try:
        d = float(r.stdout.strip())
        if d > 0:
            return d
    except ValueError:
        pass
    # ブラウザ録音のwebmなど、長さが書かれていないファイルは最後まで読んで測る
    r = subprocess.run(["ffmpeg", "-v", "info", "-i", path, "-f", "null", "-"],
                       capture_output=True, text=True, timeout=300)
    times = re.findall(r"time=(\d+):(\d+):(\d+\.\d+)", r.stderr or "")
    if times:
        h, m, s = times[-1]
        return int(h) * 3600 + int(m) * 60 + float(s)
    return 0.0


# ---------------- 素材の準備 ----------------

@dataclass
class Source:
    material: dict
    path: str                 # 動画ファイル、または向きを直した画像
    kind: str                 # video / image
    duration: float = 0.0
    size: tuple[int, int] = (0, 0)
    focus_t: float | None = None   # 動画で一番状態がわかる時刻


def prepare_source(store: Storage, m: dict, workdir: str) -> Source:
    raw = store.fetch_to_file(m["key"], os.path.join(workdir, f"raw_{m['id']}{m['ext']}"))
    if m["kind"] == "video":
        dur = (m.get("probe") or {}).get("duration") or media_duration(raw)
        frames = m.get("frames") or []
        best = (m.get("ai") or {}).get("best_frame", 0)
        focus = frames[min(best, len(frames) - 1)].get("t") if frames else None
        return Source(m, raw, "video", float(dur or 0), focus_t=focus)

    out = os.path.join(workdir, f"img_{m['id']}.jpg")
    try:
        with Image.open(raw) as im:
            im = ImageOps.exif_transpose(im).convert("RGB")
            im.thumbnail((3000, 3000))
            im.save(out, "JPEG", quality=92)
    except Exception:
        r = subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", raw, "-frames:v", "1", out],
                           capture_output=True)
        if r.returncode != 0 or not os.path.exists(out):
            frames = m.get("frames") or []
            data = store.get_bytes(frames[0]["key"]) if frames else None
            if not data:
                raise RenderError(f"{m['original_name']} を読み込めませんでした")
            with open(out, "wb") as f:
                f.write(data)
    with Image.open(out) as im:
        size = im.size
    return Source(m, out, "image", size=size)


# ---------------- 映像の部品 ----------------

def _bg_fg(W: int, H: int) -> str:
    """ぼかし背景+中央に収めた映像。ぼかしは縮小してから掛けて軽くする。"""
    return (f"split[a][b];"
            f"[a]scale={W // 8}:{H // 8}:force_original_aspect_ratio=increase,crop={W // 8}:{H // 8},"
            f"gblur=sigma=6,scale={W}:{H},eq=brightness=-0.18:saturation=0.6[bg];"
            f"[b]scale={W}:{H}:force_original_aspect_ratio=decrease,setsar=1[fg];"
            f"[bg][fg]overlay=(W-w)/2:(H-h)/2")


def _finish(dur: float) -> str:
    fo = max(0.0, dur - 0.3)
    return (f",setsar=1,fps={FPS},format=yuv420p,"
            f"fade=t=in:st=0:d=0.3,fade=t=out:st={fo:.2f}:d=0.3")


def make_segment(src: Source, out: str, W: int, H: int, dur: float, offset: float = 0.0) -> None:
    enc = ["-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-r", str(FPS), out]
    if src.kind == "video":
        sd = src.duration or 0
        if sd >= dur + 0.1:
            center = src.focus_t if src.focus_t is not None else sd / 2
            start = min(max(0.0, center - dur / 2 + offset), sd - dur)
            inp = ["-ss", f"{start:.2f}", "-t", f"{dur:.2f}", "-i", src.path]
        else:
            inp = ["-stream_loop", "-1", "-i", src.path, "-t", f"{dur:.2f}"]
        fc = f"[0:v]{_bg_fg(W, H)}{_finish(dur)}[v]"
    else:
        iw, ih = src.size
        scale = min(W / iw, H / ih)
        fw, fh = int(iw * scale) // 2 * 2, int(ih * scale) // 2 * 2
        z = f"(1+0.06*t/{dur:.2f})"
        fc = (f"[0:v]split[a][b];"
              f"[a]scale={W // 8}:{H // 8}:force_original_aspect_ratio=increase,crop={W // 8}:{H // 8},"
              f"gblur=sigma=6,scale={W}:{H},eq=brightness=-0.18:saturation=0.6[bg];"
              f"[b]scale=w='trunc({fw}*{z}/2)*2':h='trunc({fh}*{z}/2)*2':eval=frame,"
              f"crop={fw}:{fh},setsar=1[fg];"
              f"[bg][fg]overlay=(W-w)/2:(H-h)/2{_finish(dur)}[v]")
        inp = ["-loop", "1", "-framerate", str(FPS), "-t", f"{dur:.2f}", "-i", src.path]
    run(["ffmpeg", "-v", "error", "-y", *inp, "-filter_complex", fc, "-map", "[v]",
         "-t", f"{dur:.2f}", *enc])


def make_card(png: str, out: str, dur: float) -> None:
    run(["ffmpeg", "-v", "error", "-y", "-loop", "1", "-framerate", str(FPS), "-t", f"{dur:.2f}",
         "-i", png, "-vf", f"format=yuv420p{_finish(dur)}", "-an", "-c:v", "libx264",
         "-preset", "veryfast", "-crf", "18", "-r", str(FPS), out])


def _center_text(d: ImageDraw.ImageDraw, W: int, y: int, text: str, f, fill, spacing=0):
    w = d.textlength(text, font=f) + spacing * max(0, len(text) - 1)
    x = (W - w) / 2
    if spacing:
        for ch in text:
            d.text((x, y), ch, font=f, fill=fill)
            x += d.textlength(ch, font=f) + spacing
    else:
        d.text((x, y), text, font=f, fill=fill)


def _wrap(d, text: str, f, max_w: int) -> list[str]:
    lines, cur = [], ""
    for ch in text:
        if ch == "\n":
            lines.append(cur)
            cur = ""
            continue
        if d.textlength(cur + ch, font=f) > max_w and cur:
            lines.append(cur)
            cur = ch
        else:
            cur += ch
    if cur:
        lines.append(cur)
    return lines


def title_card(path: str, W: int, H: int, title: str) -> None:
    im = Image.new("RGB", (W, H), BLACK)
    d = ImageDraw.Draw(im)
    u = H / 1080
    _center_text(d, W, int(H * 0.36), BRAND, font(int(30 * u)), SILVER, spacing=int(14 * u))
    d.line([(W / 2 - 40 * u, H * 0.36 + 62 * u), (W / 2 + 40 * u, H * 0.36 + 62 * u)], fill=GRAY, width=2)
    f = font(int(68 * u))
    lines = _wrap(d, title, f, int(W * 0.8))[:3]
    y = int(H * 0.36 + 110 * u)
    for ln in lines:
        _center_text(d, W, y, ln, f, WHITE)
        y += int(96 * u)
    im.save(path)


def end_card(path: str, W: int, H: int) -> None:
    im = Image.new("RGB", (W, H), BLACK)
    d = ImageDraw.Draw(im)
    u = H / 1080
    _center_text(d, W, int(H * 0.42), BRAND, font(int(64 * u)), WHITE, spacing=int(22 * u))
    _center_text(d, W, int(H * 0.42 + 110 * u), TAGLINE, font(int(32 * u)), SILVER)
    im.save(path)


# ---------------- 字幕(ASS) ----------------

def _best_cut(s: str, target: int, window: int) -> int:
    """target付近で、読点の直後を優先して区切る位置を返す。"""
    best = None
    for i, ch in enumerate(s):
        if ch in "、，," and abs(i + 1 - target) <= window:
            if best is None or abs(i + 1 - target) < abs(best - target):
                best = i + 1
    if best:
        return best
    # 読点がなければ、漢字/カタカナからひらがなに変わる手前は避け、ひらがな→漢字の境目を探す
    for d in range(0, window + 1):
        for i in (target + d, target - d):
            if (0 < i < len(s) and _is_kana(s[i - 1]) and not _is_kana(s[i])
                    and s[i - 1] not in "おご" and s[i] not in "。、ー"):
                return i
    return target


def _is_kana(ch: str) -> bool:
    return "぀" <= ch <= "ゟ"


def chunk_text(text: str, max_chars: int) -> list[str]:
    """1画面に出す塊に分ける(文の終わりで区切り、長い文は均等に割る)。"""
    text = re.sub(r"\s+", "", text or "")
    parts = [p for p in re.split(r"(?<=[。！？!?])", text) if p]
    out = []
    for p in parts:
        n = -(-len(p) // max_chars)
        while n > 1:
            cut = _best_cut(p, len(p) // n, max(3, max_chars // 4))
            out.append(p[:cut])
            p = p[cut:]
            n = -(-len(p) // max_chars)
        if p:
            out.append(p)
    return out


def two_lines(c: str, per: int) -> str:
    if len(c) <= per:
        return c
    cut = _best_cut(c, (len(c) + 1) // 2, max(3, per // 3))
    return c[:cut] + "\n" + c[cut:]


def _ts(t: float) -> str:
    t = max(0.0, t)
    h, rem = divmod(t, 3600)
    m, s = divmod(rem, 60)
    return f"{int(h)}:{int(m):02d}:{s:05.2f}"


def _esc(s: str) -> str:
    return (s.replace("\\", "＼").replace("{", "｛").replace("}", "｝")
            .replace("\n", "\\N"))


def ass_header(W: int, H: int, vertical: bool) -> str:
    if vertical:
        styles = [
            f"Style: Sub,{ASS_FONT},66,&H00F4F5F5,&H00F4F5F5,&H000C0B0B,&H64000000,1,0,0,0,100,100,0,0,1,5,0,2,70,70,430,1",
            f"Style: Hook,{ASS_FONT},96,&H00F4F5F5,&H00F4F5F5,&H000C0B0B,&H96000000,1,0,0,0,100,100,2,0,1,7,0,8,60,60,300,1",
            f"Style: Label,{ASS_FONT},38,&H00CEC9C9,&H00CEC9C9,&H000C0B0B,&H00000000,0,0,0,0,100,100,6,0,1,3,0,8,60,60,170,1",
        ]
    else:
        styles = [
            f"Style: Sub,{ASS_FONT},56,&H00F4F5F5,&H00F4F5F5,&H000C0B0B,&H64000000,1,0,0,0,100,100,0,0,1,4,0,2,120,120,70,1",
            f"Style: Label,{ASS_FONT},40,&H00CEC9C9,&H00CEC9C9,&H000C0B0B,&H00000000,0,0,0,0,100,100,4,0,1,2,0,7,90,90,70,1",
        ]
    return "\n".join([
        "[Script Info]", "ScriptType: v4.00+", f"PlayResX: {W}", f"PlayResY: {H}",
        "WrapStyle: 0", "ScaledBorderAndShadow: yes", "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
        "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, "
        "Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
        *styles, "",
        "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]) + "\n"


def ass_event(start: float, end: float, style: str, text: str) -> str:
    return f"Dialogue: 0,{_ts(start)},{_ts(end)},{style},,0,0,0,,{_esc(text)}\n"


def subtitle_events(text: str, start: float, speech: float, vertical: bool) -> list[str]:
    per = 13 if vertical else 24
    chunks = chunk_text(text, per * 2)
    total = sum(len(c) for c in chunks) or 1
    t = start
    ev = []
    for c in chunks:
        d = speech * len(c) / total
        ev.append(ass_event(t, t + d - 0.05, "Sub", two_lines(c, per)))
        t += d
    return ev


# ---------------- 組み立て ----------------

@dataclass
class Part:
    section: dict
    audio: str | None       # 録音ファイル(なければ無音)
    speech: float           # 話している秒数
    dur: float              # セクション全体の秒数
    sources: list[Source] = field(default_factory=list)


def plan_parts(script: dict, narr_files: dict[str, str], sources: dict[str, Source],
               fallback: list[Source]) -> list[Part]:
    parts = []
    fb = 0
    for s in script["sections"]:
        audio = narr_files.get(s["id"])
        speech = media_duration(audio) if audio else S.est_seconds(s["narration"])
        speech = max(speech, 1.5)
        srcs = [sources[x] for x in s.get("material_ids", []) if x in sources]
        if not srcs and fallback:
            srcs = [fallback[fb % len(fallback)]]
            fb += 1
        parts.append(Part(s, audio, speech, LEAD + speech + TAIL, srcs))
    return parts


def build_video(parts: list[Part], W: int, H: int, workdir: str, name: str, *,
                title: str | None, ending: bool, hook: str | None, label: str | None,
                max_total: float | None, bgm: str | None, progress: Callable[[str], None]) -> str:
    vertical = H > W
    segs: list[str] = []
    audio_parts: list[str] = []
    events: list[str] = []
    t = 0.0

    def silence(d: float) -> str:
        p = os.path.join(workdir, f"{name}_sil_{len(audio_parts)}.wav")
        run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "anullsrc=r=48000:cl=mono",
             "-t", f"{d:.3f}", p])
        return p

    if title:
        png = os.path.join(workdir, f"{name}_title.png")
        title_card(png, W, H, title)
        seg = os.path.join(workdir, f"{name}_title.mp4")
        make_card(png, seg, TITLE_SEC)
        segs.append(seg)
        audio_parts.append(silence(TITLE_SEC))
        t += TITLE_SEC

    for i, p in enumerate(parts):
        dur = p.dur
        if max_total is not None and t + dur > max_total:
            dur = max_total - t
            if dur < 1.0:
                break
        progress(f"{name}: {i + 1}/{len(parts)} 「{p.section.get('heading') or p.section['id']}」")
        n = max(1, min(len(p.sources), int(dur // MIN_SEG))) if p.sources else 0
        if n == 0:
            raise RenderError("使える素材がありません")
        each = dur / n
        for j in range(n):
            seg = os.path.join(workdir, f"{name}_{i:02d}_{j}.mp4")
            # 同じ素材が続くときは少しずらして別の場面を使う
            make_segment(p.sources[j], seg, W, H, each, offset=0.0)
            segs.append(seg)

        ap = os.path.join(workdir, f"{name}_a{i:02d}.wav")
        if p.audio:
            run(["ffmpeg", "-v", "error", "-y", "-i", p.audio, "-af",
                 f"aresample=48000,highpass=f=70,adelay={int(LEAD * 1000)},apad",
                 "-ac", "1", "-t", f"{dur:.3f}", ap])
        else:
            ap = silence(dur)
        audio_parts.append(ap)

        speech = min(p.speech, max(0.5, dur - LEAD - 0.1))
        if p.section.get("narration"):
            text = p.section["narration"]
            if speech < p.speech:   # 途中で切れる場合は字幕も比例して切る
                text = text[: max(1, int(len(text) * speech / p.speech))]
            events += subtitle_events(text, t + LEAD, speech, vertical)
        if label is None and p.section.get("heading") and not vertical:
            events.append(ass_event(t + 0.3, t + min(dur, 4.0), "Label", p.section["heading"]))
        t += dur
        if max_total is not None and t >= max_total - 0.01:
            break

    if hook:
        events.append(ass_event(0.0, 3.2, "Hook", hook))
    if label and vertical:
        events.append(ass_event(3.2, t, "Label", label))

    if ending:
        png = os.path.join(workdir, f"{name}_end.png")
        end_card(png, W, H)
        seg = os.path.join(workdir, f"{name}_end.mp4")
        make_card(png, seg, END_SEC)
        segs.append(seg)
        audio_parts.append(silence(END_SEC))
        t += END_SEC

    progress(f"{name}: 仕上げ(字幕・音声)")
    vlist = os.path.join(workdir, f"{name}_v.txt")
    with open(vlist, "w") as f:
        f.writelines(f"file '{s}'\n" for s in segs)
    vcat = os.path.join(workdir, f"{name}_v.mp4")
    run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", vlist, "-c", "copy", vcat])

    alist = os.path.join(workdir, f"{name}_a.txt")
    with open(alist, "w") as f:
        f.writelines(f"file '{a}'\n" for a in audio_parts)
    acat = os.path.join(workdir, f"{name}_a.wav")
    run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", alist, "-c", "copy", acat])

    ass = os.path.join(workdir, f"{name}.ass")
    with open(ass, "w", encoding="utf-8") as f:
        f.write(ass_header(W, H, vertical))
        f.writelines(events)

    out = os.path.join(workdir, f"{name}.mp4")
    fdir = os.path.dirname(font_path())
    inputs = ["-i", vcat, "-i", acat]
    voice = "[1:a]loudnorm=I=-16:TP=-1.5:LRA=11,aformat=channel_layouts=stereo[voice]"
    if bgm:
        inputs += ["-stream_loop", "-1", "-i", bgm]
        afc = (f"{voice};[2:a]aformat=channel_layouts=stereo,volume=0.08,"
               f"afade=t=in:d=1.5,afade=t=out:st={max(0, t - 2):.2f}:d=2[m];"
               f"[voice][m]amix=inputs=2:duration=first:normalize=0[a]")
    else:
        afc = voice.replace("[voice]", "[a]")
    fc = f"[0:v]ass={ass}:fontsdir={fdir}[v];{afc}"
    run(["ffmpeg", "-v", "error", "-y", *inputs, "-filter_complex", fc, "-map", "[v]", "-map", "[a]",
         "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
         "-c:a", "aac", "-b:a", "192k", "-t", f"{t:.3f}", "-movflags", "+faststart", out],
        timeout=3600)
    return out


# ---------------- サムネイル ----------------

def _frame_image(src: Source, workdir: str) -> Image.Image:
    if src.kind == "image":
        return Image.open(src.path).convert("RGB")
    t = src.focus_t if src.focus_t is not None else src.duration / 2
    p = os.path.join(workdir, f"thumbsrc_{src.material['id']}.png")
    run(["ffmpeg", "-v", "error", "-y", "-ss", f"{t:.2f}", "-i", src.path, "-frames:v", "1", p])
    return Image.open(p).convert("RGB")


def _cover(im: Image.Image, w: int, h: int, focus_y: float = 0.4) -> Image.Image:
    s = max(w / im.width, h / im.height)
    im = im.resize((max(w, int(im.width * s)), max(h, int(im.height * s))), Image.LANCZOS)
    x = (im.width - w) // 2
    y = int((im.height - h) * focus_y)
    return im.crop((x, y, x + w, y + h))


def make_thumbnail(before: Source | None, after: Source | None, text: str, out: str, workdir: str) -> None:
    W, H = THUMB
    canvas = Image.new("RGB", (W, H), BLACK)
    if before and after:
        canvas.paste(_cover(_frame_image(before, workdir), W // 2, H), (0, 0))
        canvas.paste(_cover(_frame_image(after, workdir), W // 2, H), (W // 2, 0))
    elif after or before:
        canvas.paste(_cover(_frame_image(after or before, workdir), W, H), (0, 0))

    # 文字を読ませるため上部と下部を暗く
    shade = Image.new("L", (W, H), 0)
    sd = ImageDraw.Draw(shade)
    for y in range(H):
        a = 0
        if y < H * 0.55:
            a = int(190 * (1 - y / (H * 0.55)))
        if y > H * 0.8:
            a = max(a, int(160 * (y - H * 0.8) / (H * 0.2)))
        sd.line([(0, y), (W, y)], fill=a)
    canvas = Image.composite(Image.new("RGB", (W, H), (0, 0, 0)), canvas, shade)
    d = ImageDraw.Draw(canvas)

    if before and after:
        d.line([(W // 2, 0), (W // 2, H)], fill=SILVER, width=4)
        lf = font(26)
        for x0, lab in ((24, "BEFORE"), (W // 2 + 24, "AFTER")):
            d.text((x0, H - 52), lab, font=lf, fill=WHITE)

    lines = [ln for ln in (text or "").split("\n") if ln.strip()][:2] or [""]
    size = 128
    while size > 60:
        f = font(size)
        if all(d.textlength(ln, font=f) <= W - 100 for ln in lines):
            break
        size -= 6
    f = font(size)
    y = 40
    for ln in lines:
        d.text((50, y), ln, font=f, fill=WHITE, stroke_width=max(4, size // 18), stroke_fill=BLACK)
        y += int(size * 1.18)
    bf = font(22)
    bx = W - 50 - d.textlength(BRAND, font=bf) - 6 * (len(BRAND) - 1)
    for ch in BRAND:
        d.text((bx, H - 50), ch, font=bf, fill=SILVER)
        bx += d.textlength(ch, font=bf) + 6
    canvas.save(out, "JPEG", quality=92)


# ---------------- ジョブ全体 ----------------

def status_key(pid: str) -> str:
    return f"projects/{pid}/render.json"


def get_status(store: Storage, pid: str) -> dict | None:
    return store.get_json(status_key(pid))


def render_project(store: Storage, pid: str, progress: Callable[[str], None]) -> dict:
    project = M.get_project(store, pid)
    script = S.get_script(store, pid)
    if not project or not script:
        raise RenderError("台本がありません")
    org = A.organize(M.list_materials(store, pid))
    usable = org["timeline"]
    if not usable:
        raise RenderError("使える素材がありません")

    workdir = tempfile.mkdtemp(prefix=f"render_{pid}_")
    try:
        progress("素材を準備中")
        sources = {m["id"]: prepare_source(store, m, workdir) for m in usable}
        fallback = [sources[m["id"]] for m in usable if A.final_category(m) in ("before", "during", "after")] \
            or list(sources.values())

        narr = {}
        for s in script["sections"]:
            a = s.get("audio")
            if a and a.get("key"):
                narr[s["id"]] = store.fetch_to_file(a["key"], os.path.join(workdir, f"narr_{s['id']}{a.get('ext', '.m4a')}"))
        missing = [s["id"] for s in script["sections"] if s["id"] not in narr]

        bgm = None
        if project.get("bgm_key"):
            bgm = store.fetch_to_file(project["bgm_key"], os.path.join(workdir, "bgm" + os.path.splitext(project["bgm_key"])[1]))

        parts = plan_parts(script, narr, sources, fallback)
        version = (get_status(store, pid) or {}).get("version", 0) + 1
        base = f"projects/{pid}/output/v{version}"
        outputs = {"version": version, "draft": bool(missing), "missing_narration": missing}

        long_path = build_video(parts, *LONG, workdir, "long",
                                title=script.get("youtube_title") or project["title"], ending=True,
                                hook=None, label=None, max_total=None, bgm=bgm, progress=progress)
        outputs["long"] = {"key": f"{base}/long.mp4", "duration": round(media_duration(long_path), 1)}

        by_id = {p.section["id"]: p for p in parts}
        outputs["shorts"] = []
        for i, sh in enumerate(script.get("shorts", [])[:3], 1):
            sp = [by_id[x] for x in sh["section_ids"] if x in by_id]
            if not sp:
                continue
            path = build_video(sp, *SHORT, workdir, f"short{i}", title=None, ending=False,
                               hook=sh.get("hook") or None, label=sh.get("title") or None,
                               max_total=SHORT_MAX, bgm=bgm, progress=progress)
            outputs["shorts"].append({"key": f"{base}/short{i}.mp4", "title": sh.get("title"),
                                      "duration": round(media_duration(path), 1), "local": path})

        progress("サムネイルを作成中")
        def pick(cat):
            for m in usable:
                if A.final_category(m) == cat:
                    return sources[m["id"]]
            return None
        thumb = os.path.join(workdir, "thumbnail.jpg")
        make_thumbnail(pick("before"), pick("after"), script.get("thumbnail_text") or project["title"],
                       thumb, workdir)

        progress("保存中")
        store.put_bytes(outputs["long"]["key"], open(long_path, "rb").read(), "video/mp4")
        for sh in outputs["shorts"]:
            store.put_bytes(sh["key"], open(sh.pop("local"), "rb").read(), "video/mp4")
        outputs["thumbnail"] = {"key": f"{base}/thumbnail.jpg"}
        store.put_bytes(outputs["thumbnail"]["key"], open(thumb, "rb").read(), "image/jpeg")
        return outputs
    finally:
        shutil.rmtree(workdir, ignore_errors=True)


_lock = threading.Lock()
_running: set[str] = set()


def start_render(store: Storage, pid: str, *, sync: bool = False) -> dict:
    """バックグラウンドで編集を始める。同じ動画の編集は同時に1つだけ。"""
    with _lock:
        if pid in _running:
            raise RenderError("編集中です。終わるまでお待ちください")
        _running.add(pid)
    prev = get_status(store, pid) or {}
    status = {"state": "running", "step": "開始", "started_at": M.now_iso(), "finished_at": None,
              "error": None, "version": prev.get("version", 0), "outputs": prev.get("outputs"),
              "log": []}
    store.put_json(status_key(pid), status)

    def progress(msg: str):
        status["step"] = msg
        status["log"] = (status["log"] + [f"{time.strftime('%H:%M:%S')} {msg}"])[-30:]
        store.put_json(status_key(pid), status)

    def job():
        try:
            out = render_project(store, pid, progress)
            status.update(state="done", step="完了", outputs=out, version=out["version"],
                          finished_at=M.now_iso())
            S.set_status(store, pid, "確認待ち")
        except Exception as e:  # noqa: BLE001
            status.update(state="error", error=str(e)[:800], finished_at=M.now_iso())
        finally:
            store.put_json(status_key(pid), status)
            with _lock:
                _running.discard(pid)

    if sync:
        job()
    else:
        threading.Thread(target=job, daemon=True).start()
    return status


def is_running(pid: str) -> bool:
    with _lock:
        return pid in _running
