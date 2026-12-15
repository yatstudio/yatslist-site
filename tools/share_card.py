#!/usr/bin/env python3
"""Yat's List 分享海报生成器 v3（已移植，build_share.py 调用） · 白天（light）风格统一原型（白色版 logo）。

支持四类分享卡同一版式统一生成（`kind` 参数区分）：
- `sz`       : 深圳活动（默认，完全兼容 `build_share.py` 的 `make_card(e, out_png)` 签名）
- `hk`       : 香港活動（`yatslist.com/hkevents/e/<id>`）
- `hackathon`: 黑客松（`yatslist.com/hackathons/`）
- `topic`    : 专题（`yatslist.com/<slug>/`）

输出 1080×1350 不透明 RGB PNG。仅依赖 Pillow 与 qrcode（零新依赖，白色版 logo 图标
按 `assets/logo-icon-light.svg` 几何与纯色配色在 PIL 内 4× 超采样矢量重绘）。

运行生成 4 张 v3 样张到 `samples/`：
    python3 make_card_light.py
"""

from __future__ import annotations

import glob
import math
import os
import re
from datetime import date, datetime
from pathlib import Path
from typing import Any, Mapping, Sequence
from urllib.parse import urlparse

import qrcode
from PIL import Image, ImageDraw, ImageFilter, ImageFont

# ---------------------------------------------------------------------------
# 画布与网站白天（light）风格 tokens（对应 events.css）
# ---------------------------------------------------------------------------
CARD_W = 1080
CARD_H = 1350
MARGIN_X = 60
CONTENT_W = CARD_W - MARGIN_X * 2  # 960

SITE_HOST = "yatslist.com"
BASE_URL = f"https://{SITE_HOST}"

C_BG = (246, 248, 247)                 # --bg #f6f8f7
C_PANEL = (255, 255, 255)              # --panel #ffffff
C_PANEL_HOVER = (237, 242, 240)        # --panel-hover #edf2f0
C_GREEN = (10, 125, 85)                # --green #0a7d55
C_GREEN_HOVER = (14, 146, 99)          # --green-hover #0e9263
C_INK = (21, 33, 28)                   # --ink #15211c
C_INK_SEC = (66, 83, 75)               # --ink-sec #42534b
C_INK_TER = (103, 118, 110)            # --ink-ter #67766e

C_BORDER = (16, 42, 32, 33)            # --border rgba(16,42,32,.13)
C_BORDER_SUBTLE = (16, 42, 32, 20)     # 内部分割线 rgba(16,42,32,.08)
C_BORDER_STRONG = (16, 42, 32, 56)     # --border-hover 附近 rgba(16,42,32,.22)
C_GREEN_BORDER = (10, 125, 85, 56)     # 浅绿描边
C_GREEN_BORDER_SOFT = (10, 125, 85, 38)
C_TAG_BG = (46, 230, 168, 36)          # tag 浅绿底 rgba(46,230,168,.14)
C_ICON_MINT = (46, 230, 168, 34)       # 主信息行图标浅绿底
C_DEADLINE_BG = (46, 230, 168, 38)     # 截止日期柔和浅绿高亮底
C_SHADOW = (16, 42, 32)                # 阴影基色 rgb(16,42,32)

WEEKDAYS_ZH = ("周一", "周二", "周三", "周四", "周五", "周六", "周日")

# 避头尾标点（基础中文禁则）
NO_LINE_START = set("，。、：；！？）》」』】…—·,.:;!?)]}")
NO_LINE_END = set("（《「『【([{¥$￥")

# ---------------------------------------------------------------------------
# 字体加载：仅使用 Regular / Bold 两档字重，便于平滑移植到 Linux Noto Sans CJK
# ---------------------------------------------------------------------------
_FONT_CACHE: dict[tuple[str, int], ImageFont.FreeTypeFont] = {}
_RESOLVED_PATHS: dict[str, tuple[str, int]] = {}


def _iter_existing_paths(patterns: Sequence[str]) -> list[str]:
    out: list[str] = []
    for pat in patterns:
        if any(ch in pat for ch in "*?[]"):
            out.extend(sorted(glob.glob(pat, recursive="**" in pat)))
        elif os.path.isfile(pat):
            out.append(pat)
    return out


def _pick_ttc_face(
    path: str,
    family_keywords: Sequence[str],
    style_keywords: Sequence[str],
    fallback_index: int = 0,
) -> int:
    """在 .ttc 字体集合中按 family/style 名称匹配索引，避免硬编码在不同系统版本漂移。"""
    if not path.lower().endswith(".ttc"):
        return 0
    best_idx = None
    best_score = -1
    for idx in range(32):
        try:
            f = ImageFont.truetype(path, 24, index=idx)
            fam, sty = f.getname()
        except Exception:
            break
        fam_l = (fam or "").lower()
        sty_l = (sty or "").lower()
        if family_keywords and not any(k in fam_l for k in family_keywords):
            continue
        if style_keywords and not any(k in sty_l for k in style_keywords):
            continue
        score = 0
        # 优先精确匹配 style
        if sty_l in style_keywords:
            score += 10
        # 跳过带前导点的 macOS UI 内部别名
        if not fam_l.startswith("."):
            score += 5
        if score > best_score:
            best_score = score
            best_idx = idx
    return fallback_index if best_idx is None else best_idx


def _resolve_font_spec(role: str) -> tuple[str, int]:
    """返回 (font_path, face_index)。Linux Noto Sans CJK 优先，其次 macOS 系统字体。"""
    if role in _RESOLVED_PATHS:
        return _RESOLVED_PATHS[role]

    if role == "sans_reg":
        candidates = [
            # Linux (Noto Sans CJK SC / Source Han Sans SC / WenQuanYi)
            (
                [
                    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
                    "/usr/share/fonts/noto-cjk/NotoSansCJK-Regular.ttc",
                    "/usr/share/fonts/google-noto-cjk/NotoSansCJK-Regular.ttc",
                ],
                ("sc",),
                ("regular",),
                2,
            ),
            (
                [
                    "/usr/share/fonts/**/NotoSansCJKsc-Regular.otf",
                    "/usr/share/fonts/opentype/noto/NotoSansCJKsc-Regular.otf",
                    "/usr/share/fonts/truetype/noto/NotoSansCJKsc-Regular.ttf",
                    "/usr/share/fonts/opentype/adobe-source-han-sans/SourceHanSansSC-Regular.otf",
                    "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
                ],
                (),
                (),
                0,
            ),
            # macOS (PingFang SC Regular -> Hiragino Sans GB W3 -> Heiti SC Light)
            (
                [
                    "/System/Library/Fonts/PingFang.ttc",
                    "/System/Library/AssetsV2/com_apple_MobileAsset_Font*/"
                    "*/AssetData/PingFang.ttc",
                ],
                ("pingfang sc",),
                ("regular",),
                3,
            ),
            (
                ["/System/Library/Fonts/Hiragino Sans GB.ttc"],
                ("hiragino sans gb",),
                ("w3", "regular"),
                0,
            ),
            (
                ["/System/Library/Fonts/STHeiti Light.ttc"],
                ("heiti sc",),
                ("light", "regular"),
                1,
            ),
        ]
    elif role == "sans_bold":
        candidates = [
            # Linux
            (
                [
                    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
                    "/usr/share/fonts/noto-cjk/NotoSansCJK-Bold.ttc",
                    "/usr/share/fonts/google-noto-cjk/NotoSansCJK-Bold.ttc",
                ],
                ("sc",),
                ("bold",),
                2,
            ),
            (
                [
                    "/usr/share/fonts/opentype/noto/NotoSansCJKsc-Bold.otf",
                    "/usr/share/fonts/truetype/noto/NotoSansCJKsc-Bold.ttf",
                    "/usr/share/fonts/opentype/adobe-source-han-sans/SourceHanSansSC-Bold.otf",
                ],
                (),
                (),
                0,
            ),
            # macOS (PingFang SC Semibold 对应最接近 Noto Bold 的单档粗体)
            (
                [
                    "/System/Library/Fonts/PingFang.ttc",
                    "/System/Library/AssetsV2/com_apple_MobileAsset_Font*/"
                    "*/AssetData/PingFang.ttc",
                ],
                ("pingfang sc",),
                ("semibold", "bold"),
                11,
            ),
            (
                ["/System/Library/Fonts/Hiragino Sans GB.ttc"],
                ("hiragino sans gb",),
                ("w6", "bold"),
                2,
            ),
            (
                ["/System/Library/Fonts/STHeiti Medium.ttc"],
                ("heiti sc",),
                ("medium", "bold"),
                1,
            ),
        ]
    elif role == "mono_reg":
        candidates = [
            # Linux
            (
                [
                    "/usr/share/fonts/truetype/jetbrains-mono/JetBrainsMono-Regular.ttf",
                    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
                    "/usr/share/fonts/truetype/liberation/LiberationMono-Regular.ttf",
                    "/usr/share/fonts/truetype/noto/NotoSansMono-Regular.ttf",
                ],
                (),
                (),
                0,
            ),
            # macOS
            (
                ["/System/Library/Fonts/Menlo.ttc"],
                ("menlo",),
                ("regular",),
                0,
            ),
            (
                ["/System/Library/Fonts/Monaco.ttf"],
                (),
                (),
                0,
            ),
        ]
    elif role == "mono_bold":
        candidates = [
            # Linux
            (
                [
                    "/usr/share/fonts/truetype/jetbrains-mono/JetBrainsMono-Bold.ttf",
                    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf",
                    "/usr/share/fonts/truetype/liberation/LiberationMono-Bold.ttf",
                    "/usr/share/fonts/truetype/noto/NotoSansMono-Bold.ttf",
                ],
                (),
                (),
                0,
            ),
            # macOS
            (
                ["/System/Library/Fonts/Menlo.ttc"],
                ("menlo",),
                ("bold",),
                1,
            ),
            (
                ["/System/Library/Fonts/Monaco.ttf"],
                (),
                (),
                0,
            ),
        ]
    else:
        raise ValueError(f"Unknown font role: {role}")

    for patterns, fam_kw, sty_kw, fb_idx in candidates:
        for path in _iter_existing_paths(patterns):
            idx = _pick_ttc_face(path, fam_kw, sty_kw, fb_idx)
            try:
                ImageFont.truetype(path, 24, index=idx)
                _RESOLVED_PATHS[role] = (path, idx)
                return path, idx
            except Exception:
                continue

    raise FileNotFoundError(
        f"No usable font found for role={role!r}. "
        "Please install Noto Sans CJK SC and DejaVu Sans Mono on Linux."
    )


def get_font(role: str, size: int) -> ImageFont.FreeTypeFont:
    key = (role, size)
    if key not in _FONT_CACHE:
        path, idx = _resolve_font_spec(role)
        _FONT_CACHE[key] = ImageFont.truetype(path, size, index=idx)
    return _FONT_CACHE[key]


def resolved_fonts_info() -> dict[str, str]:
    """返回当前解析到的字体文件与字面名，方便日志与自检。"""
    info: dict[str, str] = {}
    for role in ("sans_reg", "sans_bold", "mono_reg", "mono_bold"):
        path, idx = _resolve_font_spec(role)
        f = get_font(role, 24)
        fam, sty = f.getname()
        info[role] = f"{fam} {sty} ({path}#{idx})"
    return info


# ---------------------------------------------------------------------------
# 字段解析与格式化
# ---------------------------------------------------------------------------
def _parse_iso_dt(raw: str | None) -> tuple[datetime | None, bool, str]:
    """解析日期/时间字符串。

    返回 `(dt, has_time, suffix)`：
    - `2026-12-17 09:00` / `2026-12-17T09:00:00+08:00` -> (dt, True, "")
    - `2026-12-17` -> (dt, False, "")
    - `2026-12-17 晚` -> (dt, False, "晚")
    - 无法解析 -> (None, False, raw)
    """
    if not raw:
        return None, False, ""
    s = str(raw).strip()
    if not s:
        return None, False, ""

    # 带中文时段后缀的日期，如 "2026-12-17 晚" / "2026-12-17 下午"
    m_period = re.fullmatch(
        r"(\d{4}-\d{1,2}-\d{1,2})\s*(上午|下午|中午|傍晚|晚上|夜间|凌晨|早|午|晚|夜)",
        s,
    )
    if m_period:
        d = date.fromisoformat(m_period.group(1))
        period = m_period.group(2)
        if period == "晚上":
            period = "晚"
        return datetime(d.year, d.month, d.day), False, period

    # 去掉末尾 Z 或时区偏移以便兼容 Python 3.9 fromisoformat
    iso_s = re.sub(r"(Z|[+-]\d{2}:?\d{2})$", "", s)
    has_time = bool(re.search(r"[T ]\d{1,2}:\d{2}", iso_s))
    try:
        dt = datetime.fromisoformat(iso_s)
        return dt, has_time, ""
    except ValueError:
        pass

    for fmt, ht in (
        ("%Y-%m-%d %H:%M:%S", True),
        ("%Y-%m-%d %H:%M", True),
        ("%Y/%m/%d %H:%M", True),
        ("%Y-%m-%d", False),
        ("%Y/%m/%d", False),
    ):
        try:
            return datetime.strptime(iso_s, fmt), ht, ""
        except ValueError:
            continue

    return None, False, s


def format_time(
    start: Any,
    end: Any = None,
    *,
    reference_year: int | None = None,
) -> str:
    """将 start/end 格式化为易扫的时间行（跨年自动带年份）。"""
    s_str = "" if start is None else str(start).strip()
    e_str = "" if end is None else str(end).strip()
    if not s_str:
        return ""

    dt_s, has_t_s, suffix = _parse_iso_dt(s_str)
    if dt_s is None:
        return s_str if not e_str else f"{s_str}–{e_str}"

    ref_year = reference_year if reference_year is not None else date.today().year
    wd_s = WEEKDAYS_ZH[dt_s.weekday()]
    s_year_prefix = f"{dt_s.year}年" if dt_s.year != ref_year else ""
    date_part = f"{s_year_prefix}{dt_s.month}月{dt_s.day}日 {wd_s}"

    if not has_t_s:
        if suffix:
            return f"{date_part}{suffix}（钟点见官方页）"
        if e_str:
            dt_e, has_t_e, _ = _parse_iso_dt(e_str)
            if dt_e and not has_t_e and dt_e.date() != dt_s.date():
                wd_e = WEEKDAYS_ZH[dt_e.weekday()]
                e_year_prefix = f"{dt_e.year}年" if dt_e.year != dt_s.year else ""
                return f"{date_part} – {e_year_prefix}{dt_e.month}月{dt_e.day}日 {wd_e}"
        return f"{date_part}（钟点见官方页）"

    t_s = dt_s.strftime("%H:%M")
    if not e_str:
        return f"{date_part} {t_s}"

    # 兼容仅传 "12:00" 的 end
    if re.fullmatch(r"\d{1,2}:\d{2}(:\d{2})?", e_str):
        hh, mm = e_str.split(":")[:2]
        return f"{date_part} {t_s}–{int(hh):02d}:{mm}"

    dt_e, has_t_e, _ = _parse_iso_dt(e_str)
    if dt_e is None:
        return f"{date_part} {t_s}–{e_str}"
    if dt_e.date() == dt_s.date() and has_t_e:
        return f"{date_part} {t_s}–{dt_e.strftime('%H:%M')}"
    if has_t_e:
        wd_e = WEEKDAYS_ZH[dt_e.weekday()]
        e_year_prefix = f"{dt_e.year}年" if dt_e.year != dt_s.year else ""
        return (
            f"{date_part} {t_s} – "
            f"{e_year_prefix}{dt_e.month}月{dt_e.day}日 {wd_e} {dt_e.strftime('%H:%M')}"
        )
    return f"{date_part} {t_s}"


def format_deadline(
    raw: Any,
    *,
    reference_date: date | None = None,
    event_year: int | None = None,
) -> tuple[str, bool]:
    """格式化报名截止日期，返回 `(显示文案, 是否已截止)`。

    - 如实显示原日期，绝不篡改日期。
    - 若截止日期早于 `reference_date`，自动标注「已截止」并返回 `expired=True` 供样式降级。
    - 当截止年份与当前年或活动开始年份不同时，显式补全年份避免跨年歧义。
    """
    if not raw:
        return "", False
    s = str(raw).strip()
    if not s:
        return "", False
    dt, has_t, _ = _parse_iso_dt(s)
    if dt is None:
        return s, False

    ref = reference_date if reference_date is not None else date.today()
    expired = dt.date() < ref
    show_year = (dt.year != ref.year) or (event_year is not None and dt.year != event_year)
    y_prefix = f"{dt.year}年" if show_year else ""
    base = (
        f"{y_prefix}{dt.month}月{dt.day}日 {dt.strftime('%H:%M')}"
        if has_t
        else f"{y_prefix}{dt.month}月{dt.day}日"
    )
    if expired:
        return f"{base} · 已截止", True
    return base, False


def normalize_categories(raw: Any) -> list[str]:
    if not raw:
        return []
    if isinstance(raw, str):
        parts = re.split(r"[/,，、|]+", raw)
        return [p.strip() for p in parts if p.strip()]
    return [str(x).strip() for x in raw if str(x).strip()]


def split_bilingual_title(title: str) -> tuple[str, str]:
    """若标题为「中文标题 / English Title」双语格式，则拆为主/副标题以提升层级。"""
    t = " ".join(title.strip().split())
    if " / " not in t:
        return t, ""
    left, right = t.split(" / ", 1)
    left, right = left.strip(), right.strip()
    if not left or not right or len(right) < 12:
        return t, ""

    cjk_re = re.compile(r"[\u4e00-\u9fff\u3400-\u4dbf]")
    latin_re = re.compile(r"[A-Za-z]")
    left_cjk = len(cjk_re.findall(left))
    right_cjk = len(cjk_re.findall(right))
    right_latin = len(latin_re.findall(right))

    # 左侧含中文，右侧以英文为主 -> 视为双语标题
    if left_cjk >= 3 and right_latin >= 8 and right_cjk <= 2:
        return left, right
    return t, ""


# ---------------------------------------------------------------------------
# 文本度量与中英混排换行（不断英文单词 + 基础避头尾）
# ---------------------------------------------------------------------------
def _text_width(font: ImageFont.FreeTypeFont, text: str) -> float:
    if not text:
        return 0.0
    return float(font.getlength(text))


def _is_cjk_or_fullwidth(ch: str) -> bool:
    code = ord(ch)
    return (
        0x2E80 <= code <= 0x9FFF
        or 0xF900 <= code <= 0xFAFF
        or 0xFE30 <= code <= 0xFE4F
        or 0xFF00 <= code <= 0xFFEF
        or 0x20000 <= code <= 0x2FA1F
    )


def blend_rgba(bg_rgb: tuple[int, int, int], fg_rgba: tuple[int, int, int, int]) -> tuple[int, int, int, int]:
    """将半透明前景色预混到不透明背景色上，避免 PIL ImageDraw.line 覆盖 alpha。"""
    a = fg_rgba[3] / 255.0
    return (
        round(fg_rgba[0] * a + bg_rgb[0] * (1.0 - a)),
        round(fg_rgba[1] * a + bg_rgb[1] * (1.0 - a)),
        round(fg_rgba[2] * a + bg_rgb[2] * (1.0 - a)),
        255,
    )


def _tokenize_bilingual(text: str) -> list[str]:
    """拆分为可换行原子：连续 ASCII 词块、短引号词组、空白、单个 CJK/符号。"""
    quote_pairs = {"「": "」", "『": "』", "《": "》"}
    tokens: list[str] = []
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if ch.isspace():
            j = i + 1
            while j < n and text[j].isspace():
                j += 1
            tokens.append(" ")
            i = j
        elif ch in quote_pairs:
            # 将短引号/书名号词组（如「隐秘城堡」）视作整体，避免被硬腰斩
            close_ch = quote_pairs[ch]
            end_idx = text.find(close_ch, i + 1, min(n, i + 10))
            if end_idx != -1:
                tokens.append(text[i : end_idx + 1])
                i = end_idx + 1
            else:
                tokens.append(ch)
                i += 1
        elif _is_cjk_or_fullwidth(ch) or ch in "·–—×/":
            tokens.append(ch)
            i += 1
        elif ch.isascii() and (ch.isalnum() or ch in "'-_+&#@"):
            j = i + 1
            while j < n and text[j].isascii() and (
                text[j].isalnum() or text[j] in "'-_+&#@."
            ):
                j += 1
            tokens.append(text[i:j])
            i = j
        else:
            tokens.append(ch)
            i += 1
    return tokens


def wrap_text(
    text: str,
    font: ImageFont.FreeTypeFont,
    max_width: float,
    balanced: bool = False,
) -> list[str]:
    """按像素宽度中英混排换行；balanced=True 时尽量避免末行孤字或头重脚轻。"""
    clean = " ".join(text.strip().split())
    if not clean:
        return []
    if _text_width(font, clean) <= max_width:
        return [clean]

    raw_lines = _greedy_wrap(clean, font, max_width)
    if not balanced or len(raw_lines) < 2 or len(raw_lines) > 4:
        return raw_lines

    target_count = len(raw_lines)
    # 若本身已较均衡（最窄行 >= 最宽行 62%），保持自然排布
    widths = [_text_width(font, ln) for ln in raw_lines]
    if min(widths) >= max(widths) * 0.62:
        return raw_lines

    # 候选 1：二分收紧行宽以在不增加行数的前提下让各行更均衡
    lo = max_width * 0.56
    hi = max_width
    best = raw_lines
    best_score = _balance_score(raw_lines, font)
    for _ in range(10):
        mid = (lo + hi) / 2.0
        cand = _greedy_wrap(clean, font, mid)
        if len(cand) <= target_count:
            sc = _balance_score(cand, font)
            if sc < best_score:
                best = cand
                best_score = sc
            hi = mid
        else:
            lo = mid

    # 候选 2：2 行标题优先考虑在「 · / ： / — / 」 / 》 / 空格」等语义断点处切分
    if target_count == 2:
        for i in range(1, len(clean) - 1):
            ch = clean[i]
            if ch in "·：:—，、」》）】":
                left = clean[: i + 1].strip()
                right = clean[i + 1 :].strip()
            elif ch == " " and clean[i - 1] not in NO_LINE_END:
                left = clean[:i].strip()
                right = clean[i + 1 :].strip()
            else:
                continue
            if not left or not right:
                continue
            if _text_width(font, left) <= max_width and _text_width(font, right) <= max_width:
                cand = [left, right]
                sc = _balance_score(cand, font)
                if sc < best_score:
                    best = cand
                    best_score = sc
    return best


def _balance_score(lines: Sequence[str], font: ImageFont.FreeTypeFont) -> float:
    ws = [_text_width(font, ln) for ln in lines]
    avg = sum(ws) / len(ws)
    var = sum((w - avg) ** 2 for w in ws) / len(ws)
    penalty = 0.0
    for ln in lines[:-1]:
        # 鼓励在语义分隔符或闭引号处自然断行
        if ln.endswith(("·", "：", ":", "—", "，", "、")):
            penalty -= 12000.0
        elif ln.endswith(("」", "》", "』", "）")):
            penalty -= 6000.0
        elif ln and ln[-1] in NO_LINE_END:
            penalty += 20000.0
    for ln in lines[1:]:
        # 严禁间隔号/斜杠/闭标点出现在行首
        if ln and ln[0] in NO_LINE_START:
            penalty += 30000.0
        elif ln and ln[0] in ("「", "《", "『", "（", "("):
            penalty -= 10000.0
    return var + penalty


def _greedy_wrap(text: str, font: ImageFont.FreeTypeFont, max_width: float) -> list[str]:
    tokens = _tokenize_bilingual(text)
    lines: list[str] = []
    cur = ""

    def flush(line: str) -> None:
        s = line.strip()
        if s:
            lines.append(s)

    # 将 " ·" / " /" 与前文粘连（避免空白被丢弃后让中圆点掉到下一行行首）
    merged: list[str] = []
    for tok in tokens:
        if tok in NO_LINE_START and merged:
            if merged[-1] == " " and len(merged) >= 2:
                merged.pop()
                merged[-1] = merged[-1] + " " + tok
            else:
                merged[-1] = merged[-1] + tok
        else:
            merged.append(tok)

    for tok in merged:
        if not cur and tok == " ":
            continue
        trial = cur + tok
        if _text_width(font, trial.rstrip()) <= max_width:
            cur = trial
            continue

        if not cur:
            # 单个超长词（如 URL）不得已按字符硬切
            chunk = ""
            for ch in tok:
                if chunk and _text_width(font, chunk + ch) > max_width:
                    flush(chunk)
                    chunk = ch
                else:
                    chunk += ch
            cur = chunk
            continue

        # 避头：若当前 token 是禁止放行首的标点，直接粘到行尾（小幅容忍）
        if len(tok) == 1 and tok in NO_LINE_START and _text_width(font, trial) <= max_width + 24:
            cur = trial
            continue

        # 避尾：若行尾是禁止留行尾的开引号/开括号，把它移到下一行开头
        cur_s = cur.rstrip()
        if len(cur_s) >= 2 and cur_s[-1] in NO_LINE_END:
            carry = cur_s[-1]
            flush(cur_s[:-1])
            cur = carry + ("" if tok == " " else tok)
            continue

        flush(cur_s)
        cur = "" if tok == " " else tok

    flush(cur)
    return lines


def fit_text_block(
    text: str,
    role: str,
    sizes: Sequence[int],
    max_width: float,
    max_lines: int,
    balanced: bool = True,
) -> tuple[ImageFont.FreeTypeFont, list[str], int]:
    """从大到小选择第一个能在 max_lines 内完整放下的字号。"""
    for sz in sizes:
        f = get_font(role, sz)
        lines = wrap_text(text, f, max_width, balanced=balanced)
        if len(lines) <= max_lines:
            return f, lines, sz
    sz = sizes[-1]
    f = get_font(role, sz)
    return f, wrap_text(text, f, max_width, balanced=False), sz


# ---------------------------------------------------------------------------
# PIL 绘制辅助（柔和阴影、圆角面板、超采样矢量小图标、文字垂直居中）
# ---------------------------------------------------------------------------
_SHADOW_CACHE: dict = {}


def draw_rounded_shadow(
    base: Image.Image,
    box: tuple[int, int, int, int],
    radius: int,
    offset: tuple[int, int] = (0, 8),
    blur: int = 16,
    alpha: int = 24,
) -> None:
    """在 RGBA 画布上绘制平滑圆角柔和阴影（仅局部裁剪，速度极快）。"""
    x0, y0, x1, y1 = box
    ox, oy = offset
    pad = blur * 3 + max(abs(ox), abs(oy)) + 4
    w = (x1 - x0) + pad * 2
    h = (y1 - y0) + pad * 2

    # 阴影层按几何缓存：批量生成时面板尺寸高度重复，避免重复高斯模糊
    key = (x1 - x0, y1 - y0, radius, ox, oy, blur, alpha)
    layer = _SHADOW_CACHE.get(key)
    if layer is None:
        layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        d = ImageDraw.Draw(layer)
        d.rounded_rectangle(
            (pad + ox, pad + oy, pad + (x1 - x0) + ox, pad + (y1 - y0) + oy),
            radius=radius,
            fill=(*C_SHADOW, alpha),
        )
        layer = layer.filter(ImageFilter.GaussianBlur(radius=blur))
        if len(_SHADOW_CACHE) < 64:
            _SHADOW_CACHE[key] = layer
    base.alpha_composite(layer, dest=(x0 - pad, y0 - pad))


def draw_panel(
    base: Image.Image,
    box: tuple[int, int, int, int],
    radius: int,
    fill: tuple[int, ...],
    outline: tuple[int, ...] | None = C_BORDER,
    outline_width: int = 2,
    shadow: str = "lg",
) -> None:
    """绘制带双层柔和阴影与半透明描边的圆角卡片。"""
    if shadow == "lg":
        # 对应 CSS: 0 8px 24px rgba(16,42,32,.13) + 0 2px 8px rgba(16,42,32,.08)
        draw_rounded_shadow(base, box, radius, offset=(0, 10), blur=22, alpha=14)
        draw_rounded_shadow(base, box, radius, offset=(0, 2), blur=6, alpha=11)
    elif shadow == "md":
        draw_rounded_shadow(base, box, radius, offset=(0, 6), blur=16, alpha=11)
        draw_rounded_shadow(base, box, radius, offset=(0, 2), blur=4, alpha=9)
    elif shadow == "sm":
        draw_rounded_shadow(base, box, radius, offset=(0, 2), blur=6, alpha=9)

    overlay = Image.new("RGBA", base.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(overlay)
    fill_rgba = fill if len(fill) == 4 else (*fill, 255)
    out_rgba = None if outline is None else (outline if len(outline) == 4 else (*outline, 255))
    d.rounded_rectangle(box, radius=radius, fill=fill_rgba, outline=out_rgba, width=outline_width)
    base.alpha_composite(overlay)


_NUDGE_CACHE: dict[tuple[int, str], float] = {}


def _optical_left_nudge(font: ImageFont.FreeTypeFont, text: str) -> float:
    """对行首全角开引号/括号计算真实墨迹左偏移，实现跨字体视觉左对齐。"""
    if not text or text[0] not in ("「", "『", "《", "（"):
        return 0.0
    ch = text[0]
    key = (id(font), ch)
    if key in _NUDGE_CACHE:
        return _NUDGE_CACHE[key]
    sz = int(getattr(font, "size", 32))
    box = sz * 2

    def ink_left(glyph: str) -> int:
        im = Image.new("L", (box, box), 0)
        ImageDraw.Draw(im).text((0, 0), glyph, font=font, fill=255)
        bb = im.getbbox()
        return bb[0] if bb else 0

    delta = max(0, ink_left(ch) - ink_left("与"))
    nudge = min(float(delta) * 0.88, sz * 0.52)
    _NUDGE_CACHE[key] = nudge
    return nudge


def draw_text_vc(
    draw: ImageDraw.ImageDraw,
    x: float,
    cy: float,
    text: str,
    font: ImageFont.FreeTypeFont,
    fill: tuple[int, ...],
    anchor_x: str = "l",
) -> None:
    """使用 getbbox 视觉包围盒精确垂直居中绘制单行文字（跨字体一致）。"""
    if not text:
        return
    # 用带典型升降部的参考字形稳定基线，避免不同行因无降部而上下微跳
    ref_bbox = font.getbbox("Ag中")
    ref_mid = (ref_bbox[1] + ref_bbox[3]) / 2.0
    w = _text_width(font, text)
    if anchor_x == "m":
        tx = x - w / 2.0
    elif anchor_x == "r":
        tx = x - w
    else:
        tx = x
    draw.text((tx, cy - ref_mid), text, font=font, fill=fill)


def _render_icon(kind: str, size: int, color: tuple[int, int, int]) -> Image.Image:
    """使用 4× 超采样绘制极简矢量线性图标（无 emoji，跨 Mac/Linux 零差异）。"""
    scale = 4
    s = size * scale
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    col = (*color, 255)
    sw = max(6, round(size * 0.088 * scale))
    u = s / 24.0  # 以 24×24 网格设计

    def p(x: float, y: float) -> tuple[float, float]:
        return (x * u, y * u)

    if kind == "time":
        d.ellipse((*p(3, 3), *p(21, 21)), outline=col, width=sw)
        d.line([p(12, 7.2), p(12, 12.2)], fill=col, width=sw)
        d.line([p(12, 12.2), p(15.6, 14.3)], fill=col, width=sw)
        r = sw * 0.5
        d.ellipse((12 * u - r, 12.2 * u - r, 12 * u + r, 12.2 * u + r), fill=col)
    elif kind == "venue":
        # 地图定位针：外圆弧 + 底部尖角（用平滑圆弧+圆润三角形近似）
        d.ellipse((*p(4.6, 2.6), *p(19.4, 17.4)), outline=col, width=sw)
        # 遮罩下半圆弧，接两条斜线收口到底部
        d.polygon([p(5.2, 12.5), p(18.8, 12.5), p(12, 22)], fill=(0, 0, 0, 0))
        d.line([p(5.9, 13.8), p(12, 21.3)], fill=col, width=sw)
        d.line([p(18.1, 13.8), p(12, 21.3)], fill=col, width=sw)
        # 中心圆点
        d.ellipse((*p(9.3, 7.3), *p(14.7, 12.7)), fill=col)
    elif kind == "organizer":
        # 极简单人头像+肩部轮廓
        d.ellipse((*p(8.2, 3.6), *p(15.8, 11.2)), outline=col, width=sw)
        d.arc((*p(3.8, 13.8), *p(20.2, 26.5)), start=192, end=348, fill=col, width=sw)
    elif kind == "fee":
        # 极简票券矩形 + 左侧虚线感竖线 + 右侧圆点
        d.rounded_rectangle((*p(2.6, 5.8), *p(21.4, 18.2)), radius=int(3.2 * u), outline=col, width=sw)
        d.line([p(9.2, 6.4), p(9.2, 17.6)], fill=col, width=max(4, sw - 2))
        d.line([p(13.0, 10.6), p(17.8, 10.6)], fill=col, width=max(4, sw - 2))
        d.line([p(13.0, 14.0), p(16.2, 14.0)], fill=col, width=max(4, sw - 2))
    elif kind == "deadline":
        # 极简日历外框 + 顶环 + 感叹/圆点
        d.rounded_rectangle((*p(3.2, 5.2), *p(20.8, 20.6)), radius=int(3.0 * u), outline=col, width=sw)
        d.line([p(3.6, 10.2), p(20.4, 10.2)], fill=col, width=max(4, sw - 2))
        d.line([p(8.0, 2.8), p(8.0, 6.8)], fill=col, width=sw)
        d.line([p(16.0, 2.8), p(16.0, 6.8)], fill=col, width=sw)
        d.line([p(12, 12.5), p(12, 15.6)], fill=col, width=sw)
        r = sw * 0.48
        d.ellipse((12 * u - r, 17.8 * u - r, 12 * u + r, 17.8 * u + r), fill=col)
    elif kind == "prize":
        # 极简奖杯轮廓（黑客松「奖金」行）
        # 杯身（上半矩形+下半圆弧收口）
        d.line([p(7.0, 4.2), p(17.0, 4.2)], fill=col, width=sw)
        d.line([p(7.0, 4.2), p(7.0, 9.6)], fill=col, width=sw)
        d.line([p(17.0, 4.2), p(17.0, 9.6)], fill=col, width=sw)
        d.arc((*p(7.0, 4.4), *p(17.0, 14.6)), start=0, end=180, fill=col, width=sw)
        # 左右双耳
        d.arc((*p(3.4, 5.6), *p(8.8, 11.2)), start=90, end=270, fill=col, width=max(4, sw - 2))
        d.arc((*p(15.2, 5.6), *p(20.6, 11.2)), start=270, end=90, fill=col, width=max(4, sw - 2))
        # 杯柱 + 底座
        d.line([p(12.0, 14.4), p(12.0, 19.2)], fill=col, width=sw)
        d.line([p(8.0, 19.6), p(16.0, 19.6)], fill=col, width=sw)
    elif kind == "scale":
        # 极简三柱统计图 + 底线（专题「规模」行）
        bw = max(5, round(2.5 * u))
        d.rounded_rectangle((*p(4.4, 13.4), *p(7.8, 19.4)), radius=int(0.9 * u), fill=col)
        d.rounded_rectangle((*p(10.3, 9.2), *p(13.7, 19.4)), radius=int(0.9 * u), fill=col)
        d.rounded_rectangle((*p(16.2, 4.8), *p(19.6, 19.4)), radius=int(0.9 * u), fill=col)
        _ = bw

    return img.resize((size, size), Image.Resampling.LANCZOS)


# ---------------------------------------------------------------------------
# 网站白色版 Logo 图标（纯 PIL 矢量重绘，1:1 严格对齐 assets/logo-icon-light.svg）
# ---------------------------------------------------------------------------
# 网站仓库 site/logo-icon-light.svg 原样拷贝 assets/logo-icon-light.svg（无渐变、全部纯色）：
#   viewBox="0 0 256 256"
#   底板    : rect x=10 y=10 w=236 h=236 rx=56, fill=#f6f8f7,
#             stroke=#0a7d55 stroke-opacity=0.2 stroke-width=3
#   箭头 >  : path M58 80 L106 128 L58 176, stroke=#0a7d55 stroke-width=24 round/round
#   横线 1  : rect x=130 y=76  w=68 h=22 rx=11, fill=#15211c
#   横线 2  : rect x=142 y=117 w=44 h=22 rx=11, fill=#67766e
#   横线 3  : rect x=130 y=158 w=68 h=22 rx=11, fill=#0a7d55
_LOGO_ICON_CACHE: dict[int, Image.Image] = {}


def _draw_round_polyline_mask(
    mask: Image.Image,
    points: Sequence[tuple[float, float]],
    stroke_width: float,
) -> None:
    """在 L 掩膜上精确绘制 SVG `stroke-linecap="round" stroke-linejoin="round"` 折线。"""
    d = ImageDraw.Draw(mask)
    r = stroke_width / 2.0
    for (x0, y0), (x1, y1) in zip(points[:-1], points[1:]):
        dx = x1 - x0
        dy = y1 - y0
        length = math.hypot(dx, dy)
        if length <= 0:
            continue
        nx = -dy / length * r
        ny = dx / length * r
        d.polygon(
            [
                (x0 + nx, y0 + ny),
                (x1 + nx, y1 + ny),
                (x1 - nx, y1 - ny),
                (x0 - nx, y0 - ny),
            ],
            fill=255,
        )
    for px, py in points:
        d.ellipse((px - r, py - r, px + r, py + r), fill=255)


def render_logo_icon(size: int) -> Image.Image:
    """按 `assets/logo-icon-light.svg` 1:1 矢量重绘网站白色版图标（1024px 超采样后缩放）。"""
    if size in _LOGO_ICON_CACHE:
        return _LOGO_ICON_CACHE[size]

    # 4× SVG viewBox（1024×1024）绘制，所有 SVG 坐标精确乘以 4，零锯齿、全纯色
    s = 1024
    k = s / 256.0  # 4.0
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))

    # 1. 浅底圆角底板（#f6f8f7；rect 10,10,236,236 rx=56）
    bg_layer = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    ImageDraw.Draw(bg_layer).rounded_rectangle(
        (round(10 * k), round(10 * k), round(246 * k) - 1, round(246 * k) - 1),
        radius=round(56 * k),
        fill=(*C_BG, 255),
    )
    img.alpha_composite(bg_layer)

    # 2. 品牌绿半透明描边（#0a7d55 opacity 0.2 stroke-width 3，居中于 rect 边线）
    stroke_layer = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    ImageDraw.Draw(stroke_layer).rounded_rectangle(
        (round(8.5 * k), round(8.5 * k), round(247.5 * k) - 1, round(247.5 * k) - 1),
        radius=round(57.5 * k),
        outline=(*C_GREEN, round(255 * 0.2)),
        width=round(3 * k),
    )
    img.alpha_composite(stroke_layer)

    # 3. 粗描边 `>` 箭头（#0a7d55；path M58 80 L106 128 L58 176，width=24 round/round）
    arrow_mask = Image.new("L", (s, s), 0)
    _draw_round_polyline_mask(
        arrow_mask,
        [(58 * k, 80 * k), (106 * k, 128 * k), (58 * k, 176 * k)],
        stroke_width=24 * k,
    )
    arrow_layer = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    arrow_solid = Image.new("RGBA", (s, s), (*C_GREEN, 255))
    arrow_layer.paste(arrow_solid, (0, 0), arrow_mask)
    img.alpha_composite(arrow_layer)

    # 4. 右侧三条纯色横线：上 #15211c、中 #67766e、下 #0a7d55
    bars_layer = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    db = ImageDraw.Draw(bars_layer)
    db.rounded_rectangle(
        (round(130 * k), round(76 * k), round(198 * k) - 1, round(98 * k) - 1),
        radius=round(11 * k),
        fill=(*C_INK, 255),
    )
    db.rounded_rectangle(
        (round(142 * k), round(117 * k), round(186 * k) - 1, round(139 * k) - 1),
        radius=round(11 * k),
        fill=(*C_INK_TER, 255),
    )
    db.rounded_rectangle(
        (round(130 * k), round(158 * k), round(198 * k) - 1, round(180 * k) - 1),
        radius=round(11 * k),
        fill=(*C_GREEN, 255),
    )
    img.alpha_composite(bars_layer)

    # 使用 BOX（精确面积平均）从 1024×1024 下采样，避免 LANCZOS 负瓣振铃在浅底
    # 描边与深色横线边缘产生白色光晕（1024→60 为 ~17× 超采样，边缘平滑锐利）
    out = img.resize((size, size), Image.Resampling.BOX)
    _LOGO_ICON_CACHE[size] = out
    return out


def draw_logo_icon(
    base: Image.Image,
    x: int,
    cy: int,
    size: int = 60,
    *,
    shadow: bool = True,
    align_visible_left: bool = True,
) -> tuple[int, int]:
    """将白色版 Yat's List 图标绘制到画布上，返回可见圆角方块的 `(left_x, right_x)`。

    对应 `assets/logo-icon-light.svg`（viewBox 256，底板位于 [10, 246]）。
    `align_visible_left=True` 时会自动抵消 10/256 的 SVG 外留白，使可见方块左边严格对齐 `x`。
    """
    pad_f = size * (10.0 / 256.0)
    pad_px = int(round(pad_f))
    draw_x = x - pad_px if align_visible_left else x
    draw_y = int(round(cy - size / 2.0))

    vis_left = draw_x + pad_px
    vis_right = draw_x + size - pad_px
    vis_top = draw_y + pad_px
    vis_bottom = draw_y + size - pad_px

    if shadow:
        draw_rounded_shadow(
            base,
            (vis_left, vis_top, vis_right, vis_bottom),
            radius=max(4, round(size * 56 / 256)),
            offset=(0, 3),
            blur=7,
            alpha=18,
        )

    icon = render_logo_icon(size)
    base.alpha_composite(icon, dest=(draw_x, draw_y))
    return vis_left, vis_right


def draw_icon_badge(
    base: Image.Image,
    x: int,
    cy: int,
    badge_size: int,
    kind: str,
    bg_rgba: tuple[int, int, int, int],
    fg_rgb: tuple[int, int, int],
    border_rgba: tuple[int, int, int, int] | None = None,
) -> None:
    y = int(round(cy - badge_size / 2))
    layer = Image.new("RGBA", (badge_size + 4, badge_size + 4), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    d.rounded_rectangle(
        (2, 2, 2 + badge_size, 2 + badge_size),
        radius=11,
        fill=bg_rgba,
        outline=border_rgba,
        width=1 if border_rgba else 0,
    )
    icon_sz = round(badge_size * 0.54)
    icon = _render_icon(kind, icon_sz, fg_rgb)
    off = 2 + (badge_size - icon_sz) // 2
    layer.alpha_composite(icon, dest=(off, off))
    base.alpha_composite(layer, dest=(x - 2, y - 2))


def draw_pill(
    base: Image.Image,
    x: int,
    y: int,
    text: str,
    font: ImageFont.FreeTypeFont,
    fill_rgba: tuple[int, int, int, int],
    text_rgb: tuple[int, int, int],
    border_rgba: tuple[int, int, int, int] | None = None,
    pad_x: int = 20,
    height: int = 44,
    dot_rgb: tuple[int, int, int] | None = None,
    shadow: bool = False,
) -> int:
    """绘制胶囊标签并返回总宽度。"""
    tw = _text_width(font, text)
    dot_block = 20 if dot_rgb else 0
    w = int(round(tw + pad_x * 2 + dot_block))
    box = (x, y, x + w, y + height)
    if shadow:
        draw_rounded_shadow(base, box, height // 2, offset=(0, 2), blur=6, alpha=14)
    layer = Image.new("RGBA", (w + 4, height + 4), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    d.rounded_rectangle(
        (2, 2, 2 + w, 2 + height),
        radius=height // 2,
        fill=fill_rgba,
        outline=border_rgba,
        width=2 if border_rgba else 0,
    )
    cy = 2 + height / 2.0
    tx = 2 + pad_x
    if dot_rgb:
        r = 5
        d.ellipse((tx, cy - r, tx + r * 2, cy + r), fill=(*dot_rgb, 255))
        tx += dot_block
    draw_text_vc(d, tx, cy, text, font, (*text_rgb, 255))
    base.alpha_composite(layer, dest=(x - 2, y - 2))
    return w


def make_qr_tile(url: str, tile_size: int = 216) -> Image.Image:
    """生成带足量 quiet zone（>=4 模块）的深墨色 QR 码白底方卡，整数倍像素无模糊。"""
    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=1,
        border=4,  # ISO/IEC 18004 标准 4 模块 quiet zone
    )
    qr.add_data(url)
    qr.make(fit=True)
    modules = qr.modules_count + 8  # 含两侧各 4 模块 quiet zone

    # 选择不大于 tile_size - 8 的最大整数倍 box_size，保证边缘锐利不抗锯齿发虚
    inner_max = tile_size - 8
    box_size = max(1, inner_max // modules)
    qr.box_size = box_size
    qr_img = qr.make_image(fill_color="#15211c", back_color="#ffffff").convert("RGBA")

    tile = Image.new("RGBA", (tile_size, tile_size), (0, 0, 0, 0))
    d = ImageDraw.Draw(tile)
    d.rounded_rectangle(
        (0, 0, tile_size - 1, tile_size - 1),
        radius=16,
        fill=(*C_PANEL, 255),
        outline=C_BORDER,
        width=2,
    )
    off = (tile_size - qr_img.width) // 2
    tile.alpha_composite(qr_img, dest=(off, off))
    return tile


# ---------------------------------------------------------------------------
# 四类分享卡统一配置与字段映射（sz / hk / hackathon / topic）
# ---------------------------------------------------------------------------
KIND_ALIASES: dict[str, str] = {
    "sz": "sz",
    "shenzhen": "sz",
    "event": "sz",
    "events": "sz",
    "hk": "hk",
    "hongkong": "hk",
    "hkevents": "hk",
    "hackathon": "hackathon",
    "hackathons": "hackathon",
    "hack": "hackathon",
    "topic": "topic",
    "topics": "topic",
    "special": "topic",
}


def normalize_kind(kind: str | None, e: Mapping[str, Any]) -> str:
    raw = str(kind if kind is not None else (e.get("kind") or "sz")).strip().lower()
    if raw not in KIND_ALIASES:
        raise ValueError(
            f"Unsupported card kind={raw!r}. Expected one of: sz, hk, hackathon, topic."
        )
    return KIND_ALIASES[raw]


def _resolve_pill_text(kind: str, e: Mapping[str, Any]) -> str:
    custom = str(e.get("pill") or "").strip()
    if custom:
        return custom
    if kind == "sz":
        city = str(e.get("city") or "").strip()
        return f"{city} · 活动" if city else "深圳 · 活动"
    if kind == "hk":
        return "香港 · 活動"
    if kind == "hackathon":
        return "黑客松 · Hackathon"
    if kind == "topic":
        return "专题 · Topics"
    return "活动"


def _split_url_for_footer(full_url: str) -> tuple[str, str]:
    """将完整 URL 拆成 `(弱化前缀, 加粗尾部)`，统一四类卡片的页脚短链视觉节奏。"""
    parsed = urlparse(full_url)
    host = parsed.netloc or SITE_HOST
    path = parsed.path or "/"
    if path in ("", "/"):
        return host, ""
    # 形如 /e/18txv7 或 /hkevents/e/2tul47 -> 末段 id 加粗
    trimmed = path.rstrip("/")
    trailing = "/" if path.endswith("/") else ""
    parts = [p for p in trimmed.split("/") if p]
    if len(parts) >= 2 and parts[-2] == "e":
        prefix = f"{host}/" + "/".join(parts[:-1]) + "/"
        return prefix, parts[-1] + trailing
    if len(parts) == 1:
        return f"{host}/", parts[0] + trailing
    prefix = f"{host}/" + "/".join(parts[:-1]) + "/"
    return prefix, parts[-1] + trailing


def _resolve_urls(kind: str, e: Mapping[str, Any]) -> tuple[str, str, str, str]:
    """返回 `(qr_full_url, footer_prefix, footer_bold, qr_caption)`。"""
    item_id = str(e.get("id") or "").strip()
    slug = str(e.get("slug") or "").strip().strip("/")
    explicit_url = str(e.get("url") or "").strip()

    if explicit_url and ("yatslist.com" in explicit_url or explicit_url.startswith("/")):
        full_url = explicit_url if explicit_url.startswith("http") else f"{BASE_URL}/{explicit_url.lstrip('/')}"
        pref, bold = _split_url_for_footer(full_url)
        cap_default = {
            "sz": "扫码看本场",
            "hk": "扫码看本场",
            "hackathon": "扫码看黑客松",
            "topic": "扫码看专题",
        }[kind]
        return full_url, pref, bold, str(e.get("qr_caption") or cap_default)

    if kind == "sz":
        if item_id:
            return f"{BASE_URL}/e/{item_id}", f"{SITE_HOST}/e/", item_id, "扫码看本场"
        return f"{BASE_URL}/", SITE_HOST, "", "扫码看详情"

    if kind == "hk":
        if item_id:
            return (
                f"{BASE_URL}/hkevents/e/{item_id}",
                f"{SITE_HOST}/hkevents/e/",
                item_id,
                "扫码看本场",
            )
        return f"{BASE_URL}/hkevents/", f"{SITE_HOST}/", "hkevents/", "扫码看活动"

    if kind == "hackathon":
        if item_id:
            return (
                f"{BASE_URL}/hackathons/h/{item_id}",
                f"{SITE_HOST}/hackathons/h/",
                item_id,
                "扫码看本场",
            )
        return f"{BASE_URL}/hackathons/", f"{SITE_HOST}/", "hackathons/", "扫码看黑客松"

    # kind == "topic"
    topic_slug = slug or item_id
    if topic_slug:
        return f"{BASE_URL}/{topic_slug}/", f"{SITE_HOST}/", f"{topic_slug}/", "扫码看专题"
    return f"{BASE_URL}/", SITE_HOST, "", "扫码看专题"


def _resolve_chips(kind: str, e: Mapping[str, Any]) -> list[str]:
    """解析顶行浅绿分类/主题 chips。"""
    if kind == "hackathon":
        raw = e.get("themes") if e.get("themes") is not None else e.get("categories")
        return normalize_categories(raw)
    if kind == "topic":
        raw = e.get("categories") if e.get("categories") is not None else e.get("tags")
        chips = normalize_categories(raw)
        if chips:
            return chips
        meta = str(e.get("meta") or "").strip()
        if meta:
            # 仅按两侧带空格的 `+` / `＋` / `|` 切分，避免拆断 `2,700+ 展商` 或 `C++` 中的加号
            return [p.strip() for p in re.split(r"\s+[+＋|]\s+", meta) if p.strip()]
        return []
    return normalize_categories(e.get("categories"))


# ---------------------------------------------------------------------------
# 主卡片信息行布局计算（自适应密度，确保永不溢出或挤压页脚）
# ---------------------------------------------------------------------------
def _prepare_info_rows(
    e: Mapping[str, Any],
    *,
    kind: str = "sz",
    reference_date: date | None = None,
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    ref_date = reference_date if reference_date is not None else date.today()
    dt_start, _, _ = _parse_iso_dt(e.get("start"))
    event_year = dt_start.year if dt_start is not None else None

    # 1. 时间（所有 4 类通用，一级信息）
    time_text = format_time(
        e.get("start"), e.get("end"), reference_year=ref_date.year
    ) or str(e.get("time_text") or e.get("date_text") or "").strip()
    if time_text:
        rows.append(
            {
                "kind": "time",
                "label": "时间",
                "value": time_text,
                "sub": "",
                "primary": True,
                "accent": False,
                "muted_accent": False,
            }
        )

    # 2. 地点（所有 4 类通用，一级信息；不同 kind 组合字段不同）
    venue = str(e.get("venue") or "").strip()
    city = str(e.get("city") or "").strip()
    if kind == "hackathon":
        region = str(e.get("region") or "").strip()
        mode = str(e.get("mode") or e.get("format") or "").strip()
        loc_meta = " · ".join(p for p in (city, region, mode) if p)
    elif kind == "topic":
        location = str(e.get("location") or "").strip()
        region = str(e.get("region") or e.get("country") or "").strip()
        if not venue and location:
            venue = location
        loc_meta = " · ".join(p for p in (city, region) if p and p != venue)
    else:
        district = str(e.get("district") or "").strip()
        loc_meta = " · ".join(p for p in (city, district) if p)

    if venue or loc_meta:
        rows.append(
            {
                "kind": "venue",
                "label": "地点",
                "value": venue or loc_meta,
                "sub": loc_meta if venue else "",
                "primary": True,
                "accent": False,
                "muted_accent": False,
            }
        )

    # 3. 专题专用行：规模（时间 / 地点 / 规模）
    if kind == "topic":
        scale_val = str(
            e.get("scale") or e.get("stats") or e.get("meta") or ""
        ).strip()
        if scale_val:
            rows.append(
                {
                    "kind": "scale",
                    "label": "规模",
                    "value": scale_val,
                    "sub": "",
                    "primary": False,
                    "accent": False,
                    "muted_accent": False,
                }
            )
        organizer = str(e.get("organizer") or "").strip()
        if organizer:
            rows.append(
                {
                    "kind": "organizer",
                    "label": "主办",
                    "value": organizer,
                    "sub": "",
                    "primary": False,
                    "accent": False,
                    "muted_accent": False,
                }
            )
        return rows

    # 4. 主办（sz / hk / hackathon 共用）
    organizer = str(e.get("organizer") or "").strip()
    if organizer:
        rows.append(
            {
                "kind": "organizer",
                "label": "主办",
                "value": organizer,
                "sub": "",
                "primary": False,
                "accent": False,
                "muted_accent": False,
            }
        )

    # 5. 费用（sz / hk）或 奖金（hackathon）
    if kind == "hackathon":
        prize = str(
            e.get("prize") if e.get("prize") is not None else (e.get("prizes") or "")
        ).strip()
        if prize:
            rows.append(
                {
                    "kind": "prize",
                    "label": "奖金",
                    "value": prize,
                    "sub": "",
                    "primary": False,
                    "accent": False,
                    "muted_accent": False,
                }
            )
    else:
        fee = str(e.get("fee") or "").strip()
        if fee:
            rows.append(
                {
                    "kind": "fee",
                    "label": "费用",
                    "value": fee,
                    "sub": "",
                    "primary": False,
                    "accent": False,
                    "muted_accent": False,
                }
            )

    # 6. 报名截止（sz / hk / hackathon 共用，已截止自动标灰降级不误导）
    raw_deadline = (
        e.get("registration_deadline")
        if e.get("registration_deadline") is not None
        else e.get("deadline")
    )
    deadline_text, is_expired = format_deadline(
        raw_deadline,
        reference_date=ref_date,
        event_year=event_year,
    )
    if deadline_text:
        rows.append(
            {
                "kind": "deadline",
                "label": "报名截止",
                "value": deadline_text,
                "sub": "",
                "primary": False,
                "accent": True,
                "muted_accent": is_expired,
            }
        )

    return rows


def _layout_hero_card(
    cn_title: str,
    en_title: str,
    has_chips: bool,
    rows: Sequence[dict[str, Any]],
    inner_w: int,
    max_h: int,
    density: float = 1.0,
) -> dict[str, Any]:
    """根据给定 density 计算主白卡片的完整排版度量与折行结果。"""
    pad_top = round(44 * density)
    pad_bottom = round(38 * density)
    chip_h = 44 if has_chips else 0
    gap_chip_title = round((28 if has_chips else 0) * density)

    # 标题自适应字号
    if en_title:
        cn_sizes = [round(s * (0.90 + 0.10 * density)) for s in (60, 56, 52, 48, 44, 40)]
        f_cn, cn_lines, sz_cn = fit_text_block(cn_title, "sans_bold", cn_sizes, inner_w, 2)
        if len(cn_lines) > 2:
            f_cn, cn_lines, sz_cn = fit_text_block(cn_title, "sans_bold", cn_sizes, inner_w, 3)
        en_sizes = [round(s * (0.90 + 0.10 * density)) for s in (31, 29, 27, 25, 23)]
        f_en, en_lines, sz_en = fit_text_block(en_title, "sans_reg", en_sizes, inner_w, 2)
        if len(en_lines) > 2:
            f_en, en_lines, sz_en = fit_text_block(en_title, "sans_reg", en_sizes, inner_w, 3)
    else:
        # 单语标题优先尝试 1~2 行（字号 >= 52px），避免中等长度英文/中英标题被拆成 3 行割裂括号短语
        two_line_sizes = [round(s * (0.90 + 0.10 * density)) for s in (70, 64, 60, 56, 52)]
        f_cn, cn_lines, sz_cn = fit_text_block(cn_title, "sans_bold", two_line_sizes, inner_w, 2)
        if len(cn_lines) > 2:
            cn_sizes = [round(s * (0.90 + 0.10 * density)) for s in (56, 52, 48, 44, 40)]
            f_cn, cn_lines, sz_cn = fit_text_block(cn_title, "sans_bold", cn_sizes, inner_w, 3)
        f_en, en_lines, sz_en = None, [], 0

    cn_lh = round(sz_cn * 1.24)
    cn_block_h = len(cn_lines) * cn_lh
    gap_cn_en = round(14 * density) if en_lines else 0
    en_lh = round(sz_en * 1.32) if en_lines else 0
    en_block_h = len(en_lines) * en_lh

    gap_title_div = round(32 * density)
    gap_div_rows = round(14 * density)

    # 信息行列宽
    badge_sz = 38 if density >= 0.85 else 34
    gap_badge_label = 16
    label_w = 108
    gap_label_val = 20
    val_x_rel = badge_sz + gap_badge_label + label_w + gap_label_val
    val_w = inner_w - val_x_rel

    sz_val_pri = 29 if density >= 0.85 else 26
    sz_val_sec = 26 if density >= 0.85 else 24
    sz_sub = 22 if density >= 0.85 else 20
    f_val_pri = get_font("sans_bold", sz_val_pri)
    f_val_sec = get_font("sans_reg", sz_val_sec)
    f_val_acc = get_font("sans_bold", sz_val_sec)
    f_sub = get_font("sans_reg", sz_sub)

    laid_rows: list[dict[str, Any]] = []
    rows_total_h = 0
    for row in rows:
        is_pri = row["primary"]
        is_acc = row["accent"]
        fv = f_val_pri if is_pri else (f_val_acc if is_acc else f_val_sec)
        sz_v = sz_val_pri if is_pri else sz_val_sec
        val_str = row["value"]
        sub_str = row["sub"]

        # 短地点且无括号时直接与城市/区合并成一行，更利落；长地点则把城市/区放次行
        inline_meta = False
        if row["kind"] == "venue" and sub_str:
            combined = f"{val_str} · {sub_str}"
            if (
                "（" not in val_str
                and "(" not in val_str
                and _text_width(fv, combined) <= val_w
            ):
                val_str = combined
                sub_str = ""
                inline_meta = True

        # 报名截止值以浅绿胶囊包裹，略减可用宽
        wrap_w = val_w - 32 if is_acc else val_w
        v_lines = wrap_text(val_str, fv, wrap_w, balanced=False)
        v_lh = round(sz_v * 1.32)
        text_h = len(v_lines) * v_lh

        sub_lines: list[str] = []
        sub_lh = round(sz_sub * 1.28)
        sub_gap = 4
        if sub_str:
            sub_lines = wrap_text(sub_str, f_sub, val_w, balanced=False)
            text_h += sub_gap + len(sub_lines) * sub_lh

        min_row_h = round((66 if is_pri else 60) * density)
        row_pad_y = round(14 * density)
        row_h = max(min_row_h, text_h + row_pad_y * 2)

        laid_rows.append(
            {
                **row,
                "font": fv,
                "val_lines": v_lines,
                "val_lh": v_lh,
                "sub_font": f_sub,
                "sub_lines": sub_lines,
                "sub_lh": sub_lh,
                "sub_gap": sub_gap,
                "text_h": text_h,
                "row_h": row_h,
                "inline_meta": inline_meta,
            }
        )
        rows_total_h += row_h

    total_h = (
        pad_top
        + chip_h
        + gap_chip_title
        + cn_block_h
        + gap_cn_en
        + en_block_h
        + gap_title_div
        + 2
        + gap_div_rows
        + rows_total_h
        + pad_bottom
    )

    return {
        "total_h": total_h,
        "fits": total_h <= max_h,
        "pad_top": pad_top,
        "pad_bottom": pad_bottom,
        "chip_h": chip_h,
        "gap_chip_title": gap_chip_title,
        "f_cn": f_cn,
        "cn_lines": cn_lines,
        "cn_lh": cn_lh,
        "sz_cn": sz_cn,
        "gap_cn_en": gap_cn_en,
        "f_en": f_en,
        "en_lines": en_lines,
        "en_lh": en_lh,
        "sz_en": sz_en,
        "gap_title_div": gap_title_div,
        "gap_div_rows": gap_div_rows,
        "badge_sz": badge_sz,
        "gap_badge_label": gap_badge_label,
        "val_x_rel": val_x_rel,
        "rows": laid_rows,
    }


def _relax_layout_to_height(layout: dict[str, Any], target_h: int) -> None:
    """当内容较少（如短标题 + 3 行信息）时，适度舒展呼吸感，保持跨卡视觉重心稳定。"""
    extra = target_h - layout["total_h"]
    if extra <= 0:
        return
    # 最多分配 240px 额外留白，让短内容卡片与长内容卡片的外部边距保持均衡
    add = min(extra, 240)
    n_rows = max(1, len(layout["rows"]))
    layout["pad_top"] += round(add * 0.17)
    layout["gap_chip_title"] += round(add * 0.10)
    layout["gap_title_div"] += round(add * 0.17)
    layout["gap_div_rows"] += round(add * 0.08)
    per_row = round((add * 0.31) / n_rows)
    for r in layout["rows"]:
        r["row_h"] += per_row
    layout["pad_bottom"] += round(add * 0.17)
    layout["total_h"] = (
        layout["pad_top"]
        + layout["chip_h"]
        + layout["gap_chip_title"]
        + len(layout["cn_lines"]) * layout["cn_lh"]
        + layout["gap_cn_en"]
        + len(layout["en_lines"]) * layout["en_lh"]
        + layout["gap_title_div"]
        + 2
        + layout["gap_div_rows"]
        + sum(r["row_h"] for r in layout["rows"])
        + layout["pad_bottom"]
    )


# ---------------------------------------------------------------------------
# 公开入口：make_card(e, out_png, *, kind=None, reference_date=None)
# ---------------------------------------------------------------------------
def make_card(
    e: Mapping[str, Any],
    out_png: str | os.PathLike[str],
    *,
    kind: str | None = None,
    reference_date: date | None = None,
) -> Path:
    """生成 1080×1350 白天风格分享海报 PNG（四类同一版式统一入口）。

    Args:
        e: 数据字典。支持字段按 `kind` 映射：
            - `sz` / `hk`: title, categories, city, start, end, venue, district,
              organizer, fee, registration_deadline, id
            - `hackathon`: title, themes/categories, start, end, city, region,
              mode/format, venue(可选), organizer, prize, registration_deadline/deadline,
              id(可选), url(可选)
            - `topic`: title, categories/tags/meta, start, end, city/location/venue,
              scale/stats/meta, organizer(可选), slug, url(可选)
            （可选 `pill`: 覆盖右上角胶囊文案；`_sample`: 原型示例标签）。
        out_png: 输出 PNG 路径。
        kind: 卡片类型，`"sz"` / `"hk"` / `"hackathon"` / `"topic"`；
            省略时读取 `e.get("kind")`，默认 `"sz"`（与原 `build_share.py` 兼容）。
        reference_date: 参考日期（用于判断是否跨年显示年份与报名是否已截止；默认当天）。
    """
    out_path = Path(out_png)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    resolved_kind = normalize_kind(kind, e)
    title = str(e.get("title") or "").strip()
    categories = _resolve_chips(resolved_kind, e)
    is_sample = bool(e.get("_sample") or e.get("sample"))
    pill_text = _resolve_pill_text(resolved_kind, e)
    full_url, foot_prefix, foot_bold, qr_caption = _resolve_urls(resolved_kind, e)

    # 基础 RGBA 画布
    canvas = Image.new("RGBA", (CARD_W, CARD_H), (*C_BG, 255))
    draw = ImageDraw.Draw(canvas)

    # 1. 顶部 8px 深绿细边：在微信浅色/白色聊天背景中稳稳界定海报上沿
    draw.rectangle((0, 0, CARD_W, 8), fill=(*C_GREEN, 255))

    # 2. 顶部品牌栏（y = 48..108）：白色版 SVG 图标 + `yat's list_`（不重复 `>`）
    header_cy = 78
    _, icon_vis_right = draw_logo_icon(
        canvas,
        x=MARGIN_X,
        cy=header_cy,
        size=60,
        shadow=True,
        align_visible_left=True,
    )
    draw = ImageDraw.Draw(canvas)
    f_brand = get_font("mono_bold", 38)
    name_str = "yat's list"
    bx = icon_vis_right + 16
    draw_text_vc(draw, bx, header_cy, name_str, f_brand, (*C_INK, 255))
    bx += _text_width(f_brand, name_str)
    # 保留品牌绿色光标 `_`（以圆角矩形对齐字母基线，呼应图标深绿且不与图标内 `>` 重复）
    ref_bb = f_brand.getbbox("Ag中")
    ref_mid = (ref_bb[1] + ref_bb[3]) / 2.0
    cap_bb = f_brand.getbbox("Ax")
    baseline_y = header_cy - ref_mid + cap_bb[3]
    cursor_x = int(round(bx + 5))
    cursor_y = int(round(baseline_y - 3))
    draw.rounded_rectangle(
        (cursor_x, cursor_y, cursor_x + 20, cursor_y + 5),
        radius=2,
        fill=(*C_GREEN, 255),
    )

    # 右侧类型 / 城市 pill
    f_city = get_font("sans_bold", 23)
    city_w = int(round(_text_width(f_city, pill_text) + 40 + 20))
    draw_pill(
        canvas,
        x=CARD_W - MARGIN_X - city_w,
        y=header_cy - 24,
        text=pill_text,
        font=f_city,
        fill_rgba=(*C_PANEL, 255),
        text_rgb=C_GREEN,
        border_rgba=C_GREEN_BORDER,
        pad_x=20,
        height=48,
        dot_rgb=C_GREEN,
        shadow=True,
    )

    # 3. 底部区域锚定（先定页脚与 Agent 订阅带，保证永不被长内容挤出画布）
    footer_cy = 1300
    agent_h = 304
    agent_y1 = 1256
    agent_y0 = agent_y1 - agent_h  # 952

    hero_slot_top = 138
    hero_slot_bottom = agent_y0 - 28  # 924
    hero_max_h = hero_slot_bottom - hero_slot_top  # 786

    # 4. 主内容白卡片：分类 chips + 大标题 + 信息行
    cn_title, en_title = split_bilingual_title(title)
    rows = _prepare_info_rows(e, kind=resolved_kind, reference_date=reference_date)
    hero_pad_x = 52
    hero_inner_w = CONTENT_W - hero_pad_x * 2  # 856

    has_chip_row = bool(categories) or is_sample
    layout = None
    for density in (1.0, 0.94, 0.88, 0.82, 0.76, 0.70):
        cand = _layout_hero_card(
            cn_title=cn_title,
            en_title=en_title,
            has_chips=has_chip_row,
            rows=rows,
            inner_w=hero_inner_w,
            max_h=hero_max_h,
            density=density,
        )
        layout = cand
        if cand["fits"]:
            break
    assert layout is not None

    # 固定主白卡片外框高度（138..924），确保四类卡片并排时上下边线与间距像素级一致；
    # 短内容适度舒展行距并在主卡片内垂直居中。
    if layout["total_h"] < hero_max_h - 16:
        _relax_layout_to_height(layout, hero_max_h - 12)
    hero_y0 = hero_slot_top
    hero_y1 = hero_slot_bottom
    inner_v_offset = max(0, (hero_max_h - layout["total_h"]) // 2)

    draw_panel(
        canvas,
        box=(MARGIN_X, hero_y0, MARGIN_X + CONTENT_W, hero_y1),
        radius=28,
        fill=C_PANEL,
        outline=C_BORDER,
        outline_width=2,
        shadow="lg",
    )

    # 在主卡片上绘制内容
    ix = MARGIN_X + hero_pad_x
    iy = hero_y0 + inner_v_offset + layout["pad_top"]

    # 4a. 分类 chips（浅绿底 + 深绿字）+ 仅示例模式显示的柔和「示例数据」标签
    if has_chip_row:
        f_chip = get_font("sans_bold", 22)
        cx = ix
        for cat in categories:
            w = draw_pill(
                canvas,
                x=cx,
                y=iy,
                text=cat,
                font=f_chip,
                fill_rgba=C_TAG_BG,
                text_rgb=C_GREEN,
                border_rgba=C_GREEN_BORDER_SOFT,
                pad_x=20,
                height=layout["chip_h"],
            )
            cx += w + 12

        if is_sample:
            f_demo = get_font("sans_reg", 20)
            demo_text = "示例数据 · 非真实活动"
            demo_w = int(round(_text_width(f_demo, demo_text) + 32))
            draw_pill(
                canvas,
                x=ix + hero_inner_w - demo_w,
                y=iy + 4,
                text=demo_text,
                font=f_demo,
                fill_rgba=(*C_PANEL_HOVER, 255),
                text_rgb=C_INK_TER,
                border_rgba=C_BORDER,
                pad_x=16,
                height=36,
            )
        iy += layout["chip_h"] + layout["gap_chip_title"]

    # 4b. 标题（绝对主角）
    draw = ImageDraw.Draw(canvas)
    for ln in layout["cn_lines"]:
        nudge = _optical_left_nudge(layout["f_cn"], ln)
        draw_text_vc(
            draw,
            ix - nudge,
            iy + layout["cn_lh"] / 2.0,
            ln,
            layout["f_cn"],
            (*C_INK, 255),
        )
        iy += layout["cn_lh"]

    if layout["en_lines"] and layout["f_en"] is not None:
        iy += layout["gap_cn_en"]
        for ln in layout["en_lines"]:
            draw_text_vc(
                draw,
                ix,
                iy + layout["en_lh"] / 2.0,
                ln,
                layout["f_en"],
                (*C_INK_SEC, 255),
            )
            iy += layout["en_lh"]

    # 4c. 标题与信息区细分割线（预混到白底，避免 PIL 覆盖 alpha 变黑）
    div_main = blend_rgba(C_PANEL, C_BORDER)
    div_row = blend_rgba(C_PANEL, (16, 42, 32, 18))
    iy += layout["gap_title_div"]
    draw.line(
        [(ix, iy), (ix + hero_inner_w, iy)],
        fill=div_main,
        width=2,
    )
    iy += 2 + layout["gap_div_rows"]

    # 4d. 结构化信息行（时间/地点加粗突出，自带极简矢量图标）
    f_label_pri = get_font("sans_bold", 23)
    f_label_sec = get_font("sans_reg", 23)
    badge_sz = layout["badge_sz"]
    label_x = ix + badge_sz + layout["gap_badge_label"]
    val_x = ix + layout["val_x_rel"]

    for idx, r in enumerate(layout["rows"]):
        if idx > 0:
            draw.line(
                [(ix, iy), (ix + hero_inner_w, iy)],
                fill=div_row,
                width=2,
            )

        is_pri = r["primary"]
        is_acc = r["accent"]
        is_muted_acc = bool(r.get("muted_accent"))
        row_h = r["row_h"]

        # 文本块在行内垂直居中；多行时图标与标签对齐第一行视觉中心
        text_top = iy + (row_h - r["text_h"]) / 2.0
        first_line_cy = text_top + r["val_lh"] / 2.0

        if is_pri or (is_acc and not is_muted_acc):
            bg_rgba = C_ICON_MINT
            fg_rgb = C_GREEN
            bd_rgba = C_GREEN_BORDER_SOFT
        else:
            bg_rgba = (*C_PANEL_HOVER, 255)
            fg_rgb = C_INK_TER if is_muted_acc else C_INK_SEC
            bd_rgba = C_BORDER_SUBTLE

        draw_icon_badge(
            canvas,
            x=ix,
            cy=int(round(first_line_cy)),
            badge_size=badge_sz,
            kind=r["kind"],
            bg_rgba=bg_rgba,
            fg_rgb=fg_rgb,
            border_rgba=bd_rgba,
        )
        draw = ImageDraw.Draw(canvas)
        draw_text_vc(
            draw,
            label_x,
            first_line_cy,
            r["label"],
            f_label_pri if is_pri else f_label_sec,
            (*(C_GREEN if is_pri else C_INK_TER), 255),
        )

        vy = text_top
        if is_acc and len(r["val_lines"]) == 1:
            # 单行报名截止：未过期用柔和浅绿底胶囊突出；已截止降为柔和中性灰绿胶囊避免误导
            pill_h = 42
            pill_fill = (*C_PANEL_HOVER, 255) if is_muted_acc else C_DEADLINE_BG
            pill_text_rgb = C_INK_SEC if is_muted_acc else C_GREEN
            pill_border = C_BORDER if is_muted_acc else C_GREEN_BORDER_SOFT
            draw_pill(
                canvas,
                x=val_x,
                y=int(round(first_line_cy - pill_h / 2.0)),
                text=r["val_lines"][0],
                font=r["font"],
                fill_rgba=pill_fill,
                text_rgb=pill_text_rgb,
                border_rgba=pill_border,
                pad_x=16,
                height=pill_h,
            )
            draw = ImageDraw.Draw(canvas)
        else:
            val_color = C_INK_SEC if is_muted_acc else (C_GREEN if is_acc else C_INK)
            for vln in r["val_lines"]:
                vnudge = _optical_left_nudge(r["font"], vln)
                draw_text_vc(
                    draw,
                    val_x - vnudge,
                    vy + r["val_lh"] / 2.0,
                    vln,
                    r["font"],
                    (*val_color, 255),
                )
                vy += r["val_lh"]
            if r["sub_lines"]:
                vy += r["sub_gap"]
                for sln in r["sub_lines"]:
                    draw_text_vc(
                        draw,
                        val_x,
                        vy + r["sub_lh"] / 2.0,
                        sln,
                        r["sub_font"],
                        (*C_INK_TER, 255),
                    )
                    vy += r["sub_lh"]

        iy += row_h

    # 5. 底部 Agent 订阅带（白卡片 + 浅色 #edf2f0 cmdline 区 + 墨色二维码）
    draw_panel(
        canvas,
        box=(MARGIN_X, agent_y0, MARGIN_X + CONTENT_W, agent_y1),
        radius=24,
        fill=C_PANEL,
        outline=C_GREEN_BORDER,
        outline_width=2,
        shadow="md",
    )

    # 右侧二维码（墨色 #15211c on 纯白，4+ 模块 quiet zone，16.4:1 对比度）
    qr_size = 208
    qr_right_pad = 36
    qr_x = MARGIN_X + CONTENT_W - qr_right_pad - qr_size
    caption_h = 26
    qr_gap_cap = 12
    qr_block_h = qr_size + qr_gap_cap + caption_h
    qr_y = agent_y0 + (agent_h - qr_block_h) // 2

    qr_tile = make_qr_tile(full_url, tile_size=qr_size)
    canvas.alpha_composite(qr_tile, dest=(qr_x, qr_y))

    draw = ImageDraw.Draw(canvas)
    f_qr_cap = get_font("sans_reg", 20)
    draw_text_vc(
        draw,
        qr_x + qr_size / 2.0,
        qr_y + qr_size + qr_gap_cap + caption_h / 2.0,
        qr_caption,
        f_qr_cap,
        (*C_INK_TER, 255),
        anchor_x="m",
    )

    # 左侧文案 + 浅色 cmdline 框
    ax = MARGIN_X + 38
    left_w = qr_x - ax - 30  # ~648px
    ay = agent_y0 + 30

    f_ag_title = get_font("sans_bold", 28)
    draw_text_vc(
        draw,
        ax,
        ay + 18,
        "不想刷列表？把整个清单喂给你的 Agent",
        f_ag_title,
        (*C_INK, 255),
    )

    sub_copy = "订阅一次，它按自己的巡检节奏替你盯新活动、截止与余位，命中就喊你。"
    f_ag_sub = get_font("sans_reg", 19)
    for sz_sub_try in (19, 18, 17):
        ft = get_font("sans_reg", sz_sub_try)
        if _text_width(ft, sub_copy) <= left_w - 4:
            f_ag_sub = ft
            break
    draw_text_vc(
        draw,
        ax,
        ay + 58,
        sub_copy,
        f_ag_sub,
        (*C_INK_SEC, 255),
    )

    # 浅色 cmdline 面板（底 #edf2f0、字 #0a7d55，对外统一 index.json 口径）
    cmd_y0 = ay + 88
    cmd_y1 = agent_y1 - 28  # 高度约 158px
    draw_panel(
        canvas,
        box=(ax, cmd_y0, ax + left_w, cmd_y1),
        radius=14,
        fill=C_PANEL_HOVER,
        outline=C_BORDER_SUBTLE,
        outline_width=1,
        shadow="none",
    )
    draw = ImageDraw.Draw(canvas)

    cmd_rows = [
        ("$", "pip install yatslist", True),
        ("索引", f"{BASE_URL}/index.json", False),
        ("说明", f"{BASE_URL}/AGENTS.md", False),
    ]
    f_cmd_tag_mono = get_font("mono_bold", 21)
    f_cmd_tag_zh = get_font("sans_reg", 19)
    f_cmd_val = get_font("mono_bold", 21)

    # 若完整 URL 过宽则自动降到 19px 或省略协议，确保绝不越界
    cmd_pad_x = 22
    tag_col_w = 60
    cmd_val_x = ax + cmd_pad_x + tag_col_w
    cmd_val_max_w = (ax + left_w - cmd_pad_x) - cmd_val_x
    for sz_try in (23, 22, 21, 20, 19):
        ft = get_font("mono_bold", sz_try)
        if all(_text_width(ft, val) <= cmd_val_max_w for _, val, _ in cmd_rows):
            f_cmd_val = ft
            break
    else:
        f_cmd_val = get_font("mono_bold", 21)
        cmd_rows = [
            ("$", "pip install yatslist", True),
            ("索引", f"{SITE_HOST}/index.json", False),
            ("说明", f"{SITE_HOST}/AGENTS.md", False),
        ]

    cmd_inner_h = cmd_y1 - cmd_y0 - 20
    step_y = cmd_inner_h / 3.0
    for i, (tag, val, is_prompt) in enumerate(cmd_rows):
        cy = cmd_y0 + 10 + step_y * (i + 0.5)
        if is_prompt:
            draw_text_vc(draw, ax + cmd_pad_x, cy, tag, f_cmd_tag_mono, (*C_INK_TER, 255))
        else:
            draw_text_vc(draw, ax + cmd_pad_x, cy, tag, f_cmd_tag_zh, (*C_INK_TER, 255))
        draw_text_vc(draw, cmd_val_x, cy, val, f_cmd_val, (*C_GREEN, 255))

    # 6. 页脚（短链接 + 轻量化说明）
    f_foot_mono = get_font("mono_reg", 21)
    f_foot_mono_b = get_font("mono_bold", 21)
    f_foot_zh = get_font("sans_reg", 21)

    if foot_bold:
        draw_text_vc(draw, MARGIN_X, footer_cy, foot_prefix, f_foot_mono, (*C_INK_TER, 255))
        draw_text_vc(
            draw,
            MARGIN_X + _text_width(f_foot_mono, foot_prefix),
            footer_cy,
            foot_bold,
            f_foot_mono_b,
            (*C_INK_SEC, 255),
        )
        if is_sample:
            tag_x = (
                MARGIN_X
                + _text_width(f_foot_mono, foot_prefix)
                + _text_width(f_foot_mono_b, foot_bold)
                + 2
            )
            draw_text_vc(draw, tag_x, footer_cy, "（示例）", f_foot_zh, (*C_INK_TER, 255))
    else:
        draw_text_vc(draw, MARGIN_X, footer_cy, foot_prefix, f_foot_mono, (*C_INK_SEC, 255))

    draw_text_vc(
        draw,
        CARD_W - MARGIN_X,
        footer_cy,
        "免费无广告 · © Yat's List",
        f_foot_zh,
        (*C_INK_TER, 255),
        anchor_x="r",
    )

    # 输出不透明 RGB PNG（兼容微信等所有端）
    canvas.convert("RGB").save(out_path, format="PNG", compress_level=6)
    return out_path


# ---------------------------------------------------------------------------
# v3 四类样张真实数据与命令行入口
# ---------------------------------------------------------------------------
