#!/usr/bin/env python3
"""Captions on the generated shots, drawn new on the source's caption timeline.

Supports ALL THREE major ad-subtitle styles automatically from the source video pixels:
  1. Black-outlined + per-word colored karaoke highlight (e.g. CapCut/TikTok Anton ALL-CAPS
     white letters + thick 4px black outer stroke + cyan/yellow fill on the currently sung word):
     auto-matches the exact font family & size via pixel-mask IoU + width/height fitting
     (testing condensed display fonts like Anton / Impact / DIN Condensed AND regular sans),
     measures exact stroke thickness, exact accent text RGB color, exact ALL-CAPS mode,
     locks film-wide baseline & center, and tracks which word(s) are highlighted on every
     single frame directly from source pixels (remapped cleanly onto rewritten lyrics).
  2. Black-outlined fixed-baseline captions (e.g. Resilia / Helvetica Neue Medium 24px +
     2px black outline + subtle shadow):
     same pixel-level font/size/outline/baseline lock, bright-background rescue, and
     Whisper ASR-missed word preservation.
  3. Karaoke rounded highlight-box captions (e.g. LymphLoop / colored rounded pill behind sung word):
     preserves original highlight color, box height, padding, and word-by-word build-up.
"""
from __future__ import annotations

import difflib
import json
from pathlib import Path
import re
import subprocess
import tempfile

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

import caption_clean as cc
import caption_fix as cf
from caption_copy import caption_lines, highlight_samples, sung_words
from runtime_state import atomic_json, file_sha256

SCHEMA = 'caption-render-v1'
MIN_EVENT = 2          # frames: a shorter OCR blip is merged into its neighbour
FLICKKER_DEFAULT = 10
FLICKER = 10           # frames: a different reading this short between two identical ones is OCR flicker

_FONTS_DIR = Path(__file__).resolve().parents[1] / 'assets' / 'fonts'

# Candidate fonts for auto-matching outlined subtitles (both regular sans & condensed display)
OUTLINE_FONT_CANDIDATES = [
    ('/System/Library/Fonts/HelveticaNeue.ttc', 10),         # Helvetica Neue Medium (CapCut/Resilia classic)
    ('/System/Library/Fonts/HelveticaNeue.ttc', 0),          # Helvetica Neue Regular
    ('/System/Library/Fonts/Supplemental/Arial.ttf', 0),     # Arial Regular
    ('/System/Library/Fonts/HelveticaNeue.ttc', 1),          # Helvetica Neue Bold
    ('/System/Library/Fonts/Supplemental/Arial Bold.ttf', 0),
    ('/System/Library/Fonts/Helvetica.ttc', 0),
    (str(_FONTS_DIR / 'Anton-Regular.ttf'), 0),              # Anton Regular (TikTok/CapCut condensed ALL-CAPS)
    ('/System/Library/Fonts/Supplemental/Impact.ttf', 0),    # Impact Regular
    ('/System/Library/Fonts/Supplemental/DIN Condensed Bold.ttf', 0),
    ('/System/Library/Fonts/Supplemental/Futura.ttc', 3),    # Futura Condensed Medium
    ('/System/Library/Fonts/Avenir Next Condensed.ttc', 0),  # Avenir Next Condensed Bold
    ('C:/Windows/Fonts/arial.ttf', 0),
    ('C:/Windows/Fonts/arialbd.ttf', 0),
    ('C:/Windows/Fonts/impact.ttf', 0),
    ('C:/Windows/Fonts/segoeui.ttf', 0),
    (str(_FONTS_DIR / 'LiberationSans-Bold.ttf'), 0),
]

COMMON_SHORT_WORDS = {
    'a', 'i', 'in', 'on', 'of', 'to', 'no', 'so', 'go', 'do', 'my', 'me', 'we', 'he', 'up', 'at', 'by', 'or', 'if', 'it', 'is', 'as', 'be',
    'the', 'and', 'for', 'but', 'not', 'you', 'all', 'can', 'had', 'her', 'was', 'one', 'our', 'out', 'day', 'get', 'has', 'him', 'his',
    'how', 'man', 'new', 'now', 'old', 'see', 'two', 'three', 'four', 'way', 'who', 'boy', 'did', 'its', 'let', 'put', 'say', 'she', 'too', 'use', 'off',
    'stop', 'week', 'same', 'good', 'back', 'long', 'take', 'took', 'held', 'came', 'went', 'said', 'made', 'more', 'most', 'only', 'over',
    'such', 'than', 'that', 'them', 'then', 'this', 'time', 'very', 'when', 'will', 'with', 'your', 'from', 'have', 'been', 'into', 'just',
    'like', 'look', 'make', 'much', 'must', 'name', 'need', 'next', 'open', 'part', 'real', 'rest', 'room', 'side', 'some', 'tell', 'they',
    'want', 'well', 'were', 'what', 'work', 'year', 'gold', 'wine', 'body', 'life', 'home', 'love', 'face', 'hand', 'head', 'mind', 'felt',
    'fixes', 'years', 'first', 'still', 'stock', 'night', 'porch', 'pouch', 'house', 'woman', 'women', 'crime', 'scene', 'after', 'about',
    'every', 'never', 'other', 'right', 'there', 'their', 'these', 'thing', 'think', 'three', 'under', 'where', 'which', 'while', 'world',
    'would', 'could', 'going', 'being', 'doing', 'taken', 'given', 'found', 'heard', 'built', 'clean', 'clear', 'quiet', 'sleep', 'slept',
    'soft', 'gels', 'grab', 'link', 'below', 'means', 'money', 'sale', 'batch', 'small', 'fight', 'ring', 'gym', 'bag', 'dark', 'age',
}

# Compound splits so Whisper's single-word "softgels" also legitimizes OCR's two-word "SOFT GELS"
COMPOUND_PARTS = {
    'softgels': ('soft', 'gels'),
    'softgel': ('soft', 'gel'),
    'odourless': ('odorless',),
    'everyday': ('every', 'day'),
    'moneyback': ('money', 'back', 'money-back'),
    'thirty': ('30',),
    'sixty': ('60',),
    'twenty': ('20',),
}


def load_font(style, size=None):
    sz = max(6, int(round(size if size is not None else style.get('font_size', 24))))
    fp = style.get('font_path')
    idx = int(style.get('font_index', 0))
    if fp and Path(fp).is_file():
        return ImageFont.truetype(fp, sz, index=idx)
    return cf.font(sz)


def lyric_words(lyrics_map, t0, t1, pad=2.0):
    """Sung words around [t0, t1] with their lyric spelling: original line words and the revised ones."""
    out = []
    for row in lyrics_map.get('lines', []):
        if row['end'] < t0 - pad or row['start'] > t1 + pad:
            continue
        for key in ('lyric_original', 'original_text', 'revised_text'):
            raw = row.get(key) or ''
            toks = cf.tokens(raw)
            out += toks
            # Also keep hyphenated compounds (30-day, money-back) & expand known compounds (softgels -> soft, gels)
            for hy in re.findall(r"[A-Za-z0-9]+-[A-Za-z0-9]+", raw):
                out.append(hy)
            for t in toks:
                parts = COMPOUND_PARTS.get(t.lower())
                if parts:
                    out.extend(parts)
    return list(dict.fromkeys(out))


def _preserve_punct_case(raw_tok, target_word):
    """Keep leading/trailing punctuation (quotes, ¿¡, commas, periods, ?, !) around a corrected word."""
    m = re.match(r'^([^A-Za-z0-9áéíóúñüÁÉÍÓÚÑÜ%]*)(.*?)([^A-Za-z0-9áéíóúñüÁÉÍÓÚÑÜ%]*)$', raw_tok)
    if not m:
        return target_word
    lead, core, trail = m.groups()
    if not core:
        return raw_tok
    if core.isupper() and len(core) > 1:
        fixed = target_word.upper()
    elif core[:1].isupper() and core[1:].islower():
        fixed = target_word[:1].upper() + target_word[1:]
    elif core[:1].lower() == target_word[:1].lower():
        fixed = cf.match_case(core, target_word)
    else:
        fixed = target_word
    return f'{lead}{fixed}{trail}'


def _looks_like_clean_word(core):
    """General English/Spanish word filter for ASR-missed outlined captions (rejects OCR pouch gibberish)."""
    if not core or len(core) > 22:
        return False
    if re.fullmatch(r'\d+(?:%|-[A-Za-zÁÉÍÓÚÑÜáéíóúñü]+)?', core):
        return True
    if re.fullmatch(r"[A-Za-zÁÉÍÓÚÑÜáéíóúñü]+-[A-Za-zÁÉÍÓÚÑÜáéíóúñü]+", core):
        return all(_looks_like_clean_word(p) for p in core.split('-'))
    if not re.fullmatch(r"[A-Za-zÁÉÍÓÚÑÜáéíóúñü][a-z'áéíóúñü]+|[A-ZÁÉÍÓÚÑÜ][A-ZÁÉÍÓÚÑÜ']+", core):
        return False
    low = core.lower()
    if len(low) >= 3 and not re.search(r'[aeiouyáéíóúü]', low):
        return False
    if re.search(r'([a-z])\1\1', low):
        return False
    return True


def clean_line(text, words, outlined=False):
    """OCR line -> clean caption text preserving quotes, hyphens (30-day, money-back), % (70%), and punctuation."""
    lower = {w.lower(): w for w in words}
    raw_text = re.sub(r'\s*[•·]\s*$', '', text.strip())
    # Split spurious OCR punctuation joining two known words (e.g. 'A-DARK' or 'A.DARK' -> 'A DARK'),
    # while keeping real hyphenated compounds ('30-DAY', 'MONEY-BACK', '60-DAY').
    expanded_toks = []
    for tok in raw_text.split():
        m_sep = re.fullmatch(r'([A-Za-z])[-.]([A-Za-z]{3,})([,.!?"\']*)', tok)
        if m_sep and m_sep.group(1).lower() in ('a', 'i') and m_sep.group(2).lower() in lower:
            expanded_toks.extend([m_sep.group(1), m_sep.group(2) + m_sep.group(3)])
        else:
            expanded_toks.append(tok)

    out = []
    toks = expanded_toks
    for idx, tok in enumerate(toks):
        if tok in ('|', 'l', '1') and ('i' in lower or outlined) and len(toks) >= 2:
            out.append('I')
            continue
        # Fix common single-letter OCR misread of condensed 'I' at end of line (e.g. 'MORNING SINCE D'/'O')
        if outlined and len(tok) == 1 and tok in ('D', 'O') and idx == len(toks) - 1 and 'i' in lower and tok.lower() not in lower:
            out.append('I')
            continue
        m = re.match(r'^([^A-Za-z0-9áéíóúñüÁÉÍÓÚÑÜ%]*)(.*?)([^A-Za-z0-9áéíóúñüÁÉÍÓÚÑÜ%]*)$', tok)
        lead, core, trail = m.groups() if m else ('', tok, '')
        lead = re.sub(r'^[-–—•·]+', '', lead)
        trail = re.sub(r'^[-–—]+$', '', trail)
        trail = re.sub(r'([,.!?])\1+$', r'\1', trail)
        if core.endswith("'s") and trail == "'":
            trail = ''
        if not core:
            continue
        key = core.lower()
        # Preserve hyphenated compounds (30-DAY, MONEY-BACK), percentages (70%), and clean numbers (60, 30, 32)
        if outlined and (
            re.fullmatch(r'\d+%?', core)
            or re.fullmatch(r'\d+-[A-Za-zÁÉÍÓÚÑÜáéíóúñü]+', core)
            or (
                '-' in core
                and re.fullmatch(r'[A-Za-zÁÉÍÓÚÑÜáéíóúñü]+-[A-Za-zÁÉÍÓÚÑÜáéíóúñü]+', core)
                and all(p.lower() in lower or p.lower() in COMMON_SHORT_WORDS for p in core.split('-'))
            )
        ):
            out.append(f'{lead}{core}{trail}')
            continue
        if key in lower:
            if idx > 0 and core == 'It' and lower[key] == 'it':
                out.append(f'{lead}it{trail}')
            else:
                out.append(f'{lead}{core}{trail}')
            continue
        # Preserve valid English contractions (THERE'S, I'D, THAT'S, DIDN'T, THEY'RE, I'VE, I'M, WE'LL) verbatim
        m_contr = re.fullmatch(r"([a-z]+)'(s|d|m|t|ve|re|ll)", key)
        if outlined and m_contr and (
            m_contr.group(1) in lower or m_contr.group(1) in COMMON_SHORT_WORDS
            or m_contr.group(1) in ('didn', 'don', 'won', 'can', 'couldn', 'wouldn', 'shouldn', 'isn', 'aren', 'wasn', 'weren', 'haven', 'hasn')
        ):
            out.append(f'{lead}{core}{trail}')
            continue
        # Fix condensed cyan-highlighted 'IF' misread as 'CIF' / 'CF' at line start
        if outlined and key in ('cif', 'cf') and 'if' in lower:
            out.append(_preserve_punct_case(f'{lead}{core}{trail}', lower['if']))
            continue
        # Check if core is two glued real words (e.g. 'ITAKE', 'OTAKE', 'DTAKE', 'ISTARTED', 'crimelscene', 'TWOGARLIC')
        glued = None
        if len(key) >= 4:
            # Condensed font 'I' + word often OCRs as I/O/D/1 + word (e.g. ITAKE, OTAKE, DTAKE, ISTARTED)
            if key[0] in ('i', 'o', 'd') and len(key) >= 5 and key[1:] in lower and ('i' in lower or outlined):
                w_b = lower[key[1:]]
                glued = ('I' if core.isupper() else 'I', w_b.upper() if core.isupper() else w_b)
        if not glued and len(key) >= 6:
            for split_i in range(1, len(key) - 2):
                a_part, b_part = key[:split_i], key[split_i:]
                if a_part in ('a', 'i', 'in', 'to', 'of', 'on', 'my', 'no') and b_part in lower:
                    glued = (
                        a_part.upper() if core.isupper() else a_part,
                        lower[b_part].upper() if core.isupper() else lower[b_part],
                    )
                    break
                if split_i >= 3 and a_part in lower and b_part in lower:
                    glued = (
                        lower[a_part].upper() if core.isupper() else lower[a_part],
                        lower[b_part].upper() if core.isupper() else lower[b_part],
                    )
                    break
            if not glued and 'l' in key[2:-2]:
                parts = key.split('l', 1)
                if len(parts[0]) >= 3 and len(parts[1]) >= 3 and (parts[0] in lower or parts[1] in lower):
                    glued = (lower.get(parts[0], parts[0]), lower.get(parts[1], parts[1]))
        if glued:
            out.append(f'{lead}{glued[0]}')
            out.append(f'{glued[1]}{trail}')
            continue
        # Background pouch word glued onto end of a sung word (e.g. 'TWOGARLIC', 'TWOCARLIE', 'ANDOFD', 'oregano@s', 'aftervas')
        # Never strip valid English contractions ("'s", "'d", "'m", "'t", "'ve", "'re", "'ll")!
        prefix_hit = next(
            (w for w in sorted(lower, key=len, reverse=True)
             if len(w) >= 3 and key.startswith(w) and len(key) - len(w) <= 6
             and not re.fullmatch(r"'(?:s|d|m|t|ve|re|ll)", key[len(w):])
             and (
                 not key[len(w):].isalpha()
                 or key[len(w):] in ('s', 'ss', 'as', 'a', 'vas', 'ivos', 'ivas', 'es', 'garlic', 'carlie', 'garlio', 'ofd', 'aged', 'od')
             )),
            None,
        )
        if prefix_hit and key != prefix_hit + 's':
            out.append(_preserve_punct_case(f'{lead}{core[:len(prefix_hit)]}{trail}', lower[prefix_hit]))
            continue
        # Fuzzy match against sung lyric words
        best = max(lower, key=lambda w: difflib.SequenceMatcher(None, key, w).ratio(), default=None)
        ratio = difflib.SequenceMatcher(None, key, best).ratio() if best else 0.0
        if best and ratio >= 0.70 and abs(len(key) - len(best)) <= 2:
            # Never corrupt clean plural English words (e.g. 'GELS') into possessive/apostrophe ASR artifacts ("gel's")
            if ("'" in best and "'" not in key) or (outlined and ratio < 0.85 and key in COMMON_SHORT_WORDS):
                out.append(f'{lead}{core}{trail}')
            else:
                out.append(_preserve_punct_case(f'{lead}{core}{trail}', lower[best]))
            continue
        # Glued fading prefix ('DEdittle', 'alittle')
        suffix_hit = next((w for w in sorted(lower, key=len, reverse=True) if len(w) >= 4 and key.endswith(w)), None)
        if suffix_hit:
            out.append(_preserve_punct_case(f'{lead}{core}{trail}', lower[suffix_hit]))
            continue
        if outlined:
            if key == 'cupplement':
                out.append(f'{lead}supplement{trail}'); continue
            if key == 'crimelscene':
                out.extend([f'{lead}crime', f'scene{trail}']); continue
            # Reject common pouch-print label words when they are NOT sung in the current lyric window
            if key in ('odorless', 'ubiquinol', 'resilia', 'lesilia', 'capsules', 'softgels', 'dietary', 'nutrisecret') and key not in lower:
                continue
            if key in COMMON_SHORT_WORDS or _looks_like_clean_word(core):
                out.append(f'{lead}{core}{trail}')
    return ' '.join(out)


def strokes(mask):
    """Pixels that are letter strokes: solid areas wider than a stroke taken out."""
    import cv2
    m = mask.astype(np.uint8)
    solid = cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((11, 11), np.uint8))
    return mask & ~cv2.dilate(solid, np.ones((3, 3), np.uint8)).astype(bool)


def accent_letter_mask(crop, accent_rgb=None):
    """Bright saturated colored letter strokes (e.g. cyan/yellow per-word karaoke text fill)."""
    max_c = crop.max(axis=2)
    min_c = crop.min(axis=2)
    spread = max_c - min_c
    if accent_rgb is not None:
        dist = np.abs(crop - np.array(accent_rgb, np.int16)).max(axis=2)
        return (dist <= 62) & (max_c >= 150) & (spread >= 55)
    # Generic bright saturated text color (cyan, yellow, bright green, etc.)
    return (max_c >= 180) & (spread >= 85) & (min_c <= 155)


def measure_outline(crop, letter_mask):
    """Detect whether letter strokes are surrounded by a crisp dark outline, plus estimate stroke width (px)."""
    import cv2
    if letter_mask.sum() < 12:
        return False, 0.0, 2
    m = letter_mask.astype(np.uint8)
    outer = cv2.dilate(m, np.ones((5, 5), np.uint8)).astype(bool)
    inner = cv2.dilate(m, np.ones((3, 3), np.uint8)).astype(bool)
    ring = outer & ~letter_mask
    if ring.sum() < 12:
        return False, 0.0, 2
    luma = crop.max(axis=2)
    dark_ratio = float((luma[ring] <= 75).mean())
    tight_ring = inner & ~letter_mask
    tight_dark = float((luma[tight_ring] <= 90).mean()) if tight_ring.any() else dark_ratio
    has_ol = (dark_ratio >= 0.38 or tight_dark >= 0.48)
    if not has_ol:
        return False, max(dark_ratio, tight_dark), 0
    # Estimate stroke width from how many crisp dark shells surround the letters (1..5px)
    est_sw = 2
    for r in (2, 3, 4, 5):
        k = 2 * r + 1
        d_cur = cv2.dilate(m, np.ones((k, k), np.uint8)).astype(bool)
        d_prev = cv2.dilate(m, np.ones((k - 2, k - 2), np.uint8)).astype(bool)
        shell = d_cur & ~d_prev
        min_cov = 0.52 if r >= 4 else 0.42
        max_luma = 55 if r >= 4 else 65
        if shell.sum() >= 15 and float((luma[shell] <= max_luma).mean()) >= min_cov:
            est_sw = r
        else:
            break
    return True, max(dark_ratio, tight_dark), est_sw


def line_state(frame, box, highlight, text, film_outlined=False, word_highlight_color=None):
    """Measure pixel state of one OCR caption piece in the source frame, or None when not caption lettering."""
    H, W = frame.shape[:2]
    x, y, w, h = [int(round(v)) for v in box]
    X0, Y0, X1, Y1 = max(0, x - 10), max(0, y - 10), min(W, x + w + 10), min(H, y + h + 10)
    crop = frame[Y0:Y1, X0:X1].astype(np.int16)
    if crop.size == 0:
        return None
    spread = crop.max(axis=2) - crop.min(axis=2)
    white_full = (crop.min(axis=2) >= 180) & (spread <= 40)
    white_strict = (crop.min(axis=2) >= 210) & (spread <= 32)
    accent_full = accent_letter_mask(crop, word_highlight_color)
    # Keep letter detection within vertical bounds of OCR box (with slight tolerance for stroke/ascenders)
    v_top = max(0, y - Y0 - 2)
    v_bot = min(crop.shape[0], y - Y0 + h + 2)
    white_full[:v_top] = False; white_full[v_bot:] = False
    white_strict[:v_top] = False; white_strict[v_bot:] = False
    accent_full[:v_top] = False; accent_full[v_bot:] = False

    white = strokes(white_full)
    white_s = strokes(white_strict)
    accent = strokes(accent_full)
    # Only keep accent strokes that actually carry a dark outline around them (never random colorful background!)
    if accent.sum() >= 12:
        acc_ol, _, _ = measure_outline(crop, accent)
        if not acc_ol:
            accent[:] = False
    else:
        accent[:] = False

    fill = white | accent
    has_outline, dark_ratio, est_sw = measure_outline(crop, fill)

    page = (crop.min(axis=2) >= 225) & (spread <= 15)
    green = (
        (np.abs(crop - np.array(highlight, np.int16)).max(axis=2) <= 40)
        if (highlight and not film_outlined and not has_outline)
        else np.zeros(white.shape, bool)
    )
    runs = cf.word_runs(white_s, green, h, (x - X0, x - X0 + w))
    lit = bool(runs and runs[-1][2]) and not has_outline and not film_outlined

    inner_fill = fill[y - Y0:y - Y0 + h, x - X0:x - X0 + w].mean() if h and w else 0
    inner_green = green[y - Y0:y - Y0 + h, x - X0:x - X0 + w].mean() if h and w else 0
    ring = np.ones(white.shape, bool); ring[y - Y0:y - Y0 + h, x - X0:x - X0 + w] = False
    bright = page[ring].mean() if ring.any() else 0

    if has_outline and inner_fill >= 0.025:
        printed = False
    else:
        printed = inner_fill > .65 or (inner_fill < .05 and inner_green < .3) or (not lit and bright > .5)

    only_last, out_box = False, list(box)
    if printed:
        if not lit or len(text.split()) < 2:
            return None
        a, b, _ = runs[-1]
        only_last, out_box = True, [X0 + a, y, b - a, h]

    # Restrict fill bounds to columns inside [x-4..x+w+4] to exclude bright background outside the caption box
    fill_in = fill.copy()
    fill_in[:, :max(0, x - X0 - 3)] = False
    fill_in[:, min(fill_in.shape[1], x - X0 + w + 3):] = False
    ys_w, xs_w = np.nonzero(fill_in)
    if len(ys_w):
        w_top = int(Y0 + ys_w.min())
        w_bot = int(Y0 + ys_w.max())
        w_left = int(X0 + xs_w.min())
        w_right = int(X0 + xs_w.max())
        letter = None if only_last else int(w_bot - w_top + 1)
        w_width = int(w_right - w_left + 1)
        w_cx = (w_left + w_right) / 2.0
        # Save compact binary mask for exact pixel-IoU font matching
        mask_crop = fill_in[ys_w.min():ys_w.max() + 1, xs_w.min():xs_w.max() + 1].copy()
    else:
        w_top = w_bot = w_width = w_cx = letter = None
        mask_crop = None

    bh = pad = None
    if lit:
        a, b, _ = runs[-1]
        grow = np.flatnonzero(green[:, a:b].mean(axis=1) >= .4)
        bh = int(grow[-1] - grow[0] + 1) if len(grow) else None
        pad = cf.box_pad(white_s, runs[-1])

    return {
        'lit': lit, 'letter': letter, 'box_h': bh, 'pad': pad,
        'only_last': only_last, 'bbox': out_box,
        'outlined': has_outline, 'dark_ratio': dark_ratio, 'stroke_width': est_sw,
        'w_top': w_top, 'w_bot': w_bot, 'w_width': w_width, 'w_cx': w_cx,
        'mask_crop': mask_crop,
    }


def frames_of(video):
    import cv2
    cap = cv2.VideoCapture(str(video))
    while True:
        ok, f = cap.read()
        if not ok:
            break
        yield f[:, :, ::-1]
    cap.release()


def segment_source(sid, a, b, fps, source, run_dir, lyrics_map, work):
    """(source clip, OCR scan, caption lines, band) of one generated span."""
    clip = scan = None
    for ev_name in ('evidence-r1', 'evidence'):
        ref_json = Path(run_dir) / ev_name / f'{sid}.reference.json'
        if not ref_json.is_file():
            continue
        try:
            data = json.loads(ref_json.read_text(encoding='utf-8'))
            cand_clip = Path(data['target_clip'])
            if cand_clip.is_file():
                cand_scan = cc._scan(cand_clip, Path(run_dir) / ev_name / f'{sid}.reference.work')
                if cand_scan is not None and abs(cand_scan.get('frame_count', 0) - (b - a)) <= 1:
                    clip, scan = cand_clip, cand_scan
                    break
        except (OSError, KeyError, ValueError):
            continue
    if scan is None:
        Path(work).mkdir(parents=True, exist_ok=True)
        clip = Path(work) / f'{sid}.src.mp4'
        subprocess.run([cc.FFMPEG, '-v', 'error', '-y', '-ss', f'{a / fps:.6f}', '-i', str(source), '-frames:v', str(b - a),
                        '-an', '-c:v', 'libx264', '-crf', '8', '-pix_fmt', 'yuv420p', str(clip)], check=True)
        scan = cc._scan(clip, Path(work) / sid)
    lines, band = caption_lines(scan, sung_words(lyrics_map, a / fps, b / fps))
    return clip, scan, lines, band


def locked_band_detections(scan, film_band_y, W, H, max_dy=22, film_band_h=None):
    """Extract individual OCR boxes within the film-wide locked subtitle band (merged ONLY after black-outline check)."""
    per = {}
    max_h = max(76, int(H * 0.07))
    min_h = max(14, int(round(film_band_h * 0.62))) if film_band_h else 14
    for d in scan.get('detections', []):
        if d.get('confidence', 1.0) < 0.70:
            continue
        x, y, w, h = d['bbox']
        cy = y + h / 2.0
        if abs(cy - film_band_y) > max_dy:
            continue
        if h < min_h or h > max_h:
            continue
        txt = d.get('text', '').strip()
        if not txt:
            continue
        cx = x + w / 2.0
        if abs(cx - W / 2.0) > 0.30 * W:
            continue
        per.setdefault(d['frame'], []).append(d)

    # Bridge 1-4 frame OCR gaps inside the same caption
    frames = sorted(per)
    for f0, f1 in zip(frames, frames[1:]):
        if 1 < f1 - f0 <= 4:
            for fm in range(f0 + 1, f1):
                per[fm] = per[f0 if fm - f0 <= f1 - fm else f1]
    return per


def rows_of(dets):
    rows = []
    for d in sorted(dets, key=lambda d: d['bbox'][0]):
        x, y, w, h = d['bbox']
        for r in rows:
            rx, ry, rw, rh = r['bbox']
            if (
                min(y + h, ry + rh) - max(y, ry) >= .50 * min(h, rh)
                and min(h, rh) / max(1, max(h, rh)) >= 0.65
                and x - (rx + rw) <= max(50, min(h, rh) * 1.2)
            ):
                nx, ny = min(x, rx), min(y, ry)
                r['bbox'] = [nx, ny, max(x + w, rx + rw) - nx, max(y + h, ry + rh) - ny]
                r['text'] += ' ' + d['text']; r['lit'] = d.get('lit', False)
                break
        else:
            rows.append({'text': d['text'], 'bbox': list(d['bbox']), 'lit': d.get('lit', False)})
    return rows


def _band_has_outlined_ink(frame, film_band_y, film_band_h, word_highlight_color=None):
    """True when the center of the locked subtitle band visibly contains black-outlined caption lettering."""
    if film_band_y is None:
        return False
    H, W = frame.shape[:2]
    hh = max(24, int(round((film_band_h or 40) * 0.75)))
    y0 = max(0, int(round(film_band_y - hh)))
    y1 = min(H, int(round(film_band_y + hh)))
    x0, x1 = int(W * 0.22), int(W * 0.78)
    crop = frame[y0:y1, x0:x1].astype(np.int16)
    if crop.size == 0:
        return False
    spread = crop.max(axis=2) - crop.min(axis=2)
    white = strokes((crop.min(axis=2) >= 180) & (spread <= 40))
    acc = strokes(accent_letter_mask(crop, word_highlight_color))
    if acc.sum() >= 12:
        acc_ol, _, _ = measure_outline(crop, acc)
        if not acc_ol:
            acc[:] = False
    else:
        acc[:] = False
    fill = white | acc
    if fill.sum() < 40:
        return False
    has_ol, _, _ = measure_outline(crop, fill)
    return has_ol


def segment_timeline(a, b, fps, clip, scan, lines, lyrics_map, highlight, film_outlined=False, film_band_y=None, film_band_h=None, word_highlight_color=None):
    """[{frame (master), lines: [{text, cx, cy, lit}], has_ink: bool}] for one generated span, plus style samples."""
    words = lyric_words(lyrics_map, a / fps, b / fps)
    W, H = scan['width'], scan['height']
    if film_outlined and film_band_y is not None:
        by_frame = locked_band_detections(scan, film_band_y, W, H, film_band_h=film_band_h)
    else:
        by_frame = {}
        for d in scan['detections']:
            if d['frame'] in lines and list(d['bbox']) in [list(bb) for bb in lines[d['frame']]]:
                by_frame.setdefault(d['frame'], []).append(d)
    samples, timeline = [], []
    for k, frame in enumerate(frames_of(clip)):
        if k >= b - a:
            break
        kept = []
        for d in by_frame.get(k, []):
            text = clean_line(d['text'], words, outlined=film_outlined)
            if not text:
                continue
            st = line_state(frame, d['bbox'], highlight, text, film_outlined=film_outlined,
                            word_highlight_color=word_highlight_color)
            if st is None:
                continue
            if film_outlined and not st['outlined']:
                continue
            if st['only_last']:
                text = text.split()[-1]
            kept.append({'text': text, 'bbox': st['bbox'], 'lit': st['lit']})
            if st['letter']:
                samples.append({
                    'text': text, 'letter': st['letter'], 'box_h': st['box_h'], 'pad': st['pad'],
                    'outlined': st['outlined'], 'stroke_width': st['stroke_width'],
                    'w_top': st['w_top'], 'w_bot': st['w_bot'],
                    'w_width': st['w_width'], 'w_cx': st['w_cx'],
                    'mask_crop': st['mask_crop'],
                })
        rows = []
        for r in rows_of(kept):
            x, y, w, h = r['bbox']
            rcx = x + w / 2.0
            if film_outlined and abs(rcx - W / 2.0) > 0.16 * W:
                continue
            rows.append({'text': r['text'], 'cx': rcx, 'cy': y + h / 2, 'lit': r['lit']})
        has_ink = bool(rows) or (
            film_outlined and _band_has_outlined_ink(frame, film_band_y, film_band_h, word_highlight_color)
        )
        timeline.append({'frame': a + k, 'lines': sorted(rows, key=lambda r: r['cy']), 'has_ink': has_ink})
    return timeline, samples


def _join(evs):
    out = []
    for e in evs:
        if out and out[-1]['key'] == e['key'] and out[-1]['end'] == e['start']:
            out[-1]['end'] = e['end']; out[-1]['rows'] += e['rows']
        else:
            out.append(e)
    return out


def build_up(evs, window=60):
    for i, e in enumerate(evs):
        if i == 0 or len(e['key']) != 1 or len(evs[i - 1]['key']) != 1 or evs[i - 1]['end'] != e['start']:
            continue
        prev, (cur, lit) = evs[i - 1]['key'][0][0], e['key'][0]
        joined = prev + ' ' + cur
        later = [x['key'][0][0] for x in evs[i + 1:] if len(x['key']) == 1 and x['start'] - e['end'] <= window]
        if any(l.lower().startswith(joined.lower()) for l in later):
            e['key'] = ((joined, lit),)
            e['rows'] = [[{**r[0], 'text': joined}] for r in e['rows']]


def events(timeline, outlined=False):
    """Consecutive frames showing the same lines -> one event; merges brief OCR flickers and ink-verified gaps."""
    out = []
    for t in timeline:
        key = tuple((r['text'], r['lit']) for r in t['lines'])
        ink = bool(t.get('has_ink'))
        if out and out[-1]['key'] == key and t['frame'] == out[-1]['end']:
            out[-1]['end'] += 1; out[-1]['rows'].append(t['lines'])
            out[-1]['ink_frames'] += int(ink)
        else:
            out.append({'key': key, 'start': t['frame'], 'end': t['frame'] + 1, 'rows': [t['lines']], 'ink_frames': int(ink)})
    # 1. Bridge empty OCR gaps when captions stay visibly present on screen (or <= 4 frames / identical neighbours)
    for i in range(1, len(out) - 1):
        p, e, n = out[i - 1], out[i], out[i + 1]
        gap_len = e['end'] - e['start']
        if not e['key'] and p['key'] and n['key']:
            mostly_ink = outlined and gap_len <= 16 and (e['ink_frames'] / max(1, gap_len)) >= 0.65
            if mostly_ink or (gap_len <= FLICKER and ((not outlined) or p['key'] == n['key'] or gap_len <= 4)):
                e['key'], e['rows'] = p['key'], [p['rows'][-1]] * gap_len
    out = _join(out)
    # 2. Merge short OCR flicker between identical captions
    changed = True
    while changed:
        changed = False
        for i in range(1, len(out) - 1):
            p, e, n = out[i - 1], out[i], out[i + 1]
            if p['key'] and p['key'] == n['key'] and e['end'] - e['start'] <= FLICKER and p['end'] == e['start'] and e['end'] == n['start']:
                p['end'] = n['end']; p['rows'] += e['rows'] + n['rows']; del out[i:i + 2]; changed = True; break
    # 3. For outlined single-line captions, merge adjacent case/missing-word/short-typo variants
    if outlined:
        collapsed = []
        for e in out:
            if (collapsed and e['key'] and collapsed[-1]['key'] and collapsed[-1]['end'] == e['start']
                    and len(e['key']) == 1 and len(collapsed[-1]['key']) == 1):
                t1 = collapsed[-1]['key'][0][0]
                t2 = e['key'][0][0]
                n1 = re.sub(r'[^a-z0-9]', '', t1.lower())
                n2 = re.sub(r'[^a-z0-9]', '', t2.lower())
                d1 = collapsed[-1]['end'] - collapsed[-1]['start']
                d2 = e['end'] - e['start']
                sim = difflib.SequenceMatcher(None, n1, n2).ratio() if (n1 and n2) else 0.0
                is_sub = bool(n1 and n2) and (n1 in n2 or n2 in n1)
                if n1 == n2 or sim >= 0.85 or (min(d1, d2) <= 5 and (sim >= 0.65 or is_sub)):
                    # Prefer longer complete string when one is a substring (e.g. 'I STARTED FIGHTING' over 'STARTED FIGHTING')
                    if is_sub and abs(len(n1) - len(n2)) >= 1 and min(d1, d2) >= 2:
                        winner = t1 if len(n1) > len(n2) else t2
                    else:
                        winner = t1 if (d1, len(t1)) >= (d2, len(t2)) else t2
                    collapsed[-1]['key'] = ((winner, False),)
                    collapsed[-1]['end'] = e['end']
                    collapsed[-1]['rows'] += e['rows']
                    continue
            collapsed.append(e)
        out = collapsed

    merged = []
    for e in out:
        if merged and merged[-1]['key'] == e['key'] and merged[-1]['end'] == e['start']:
            merged[-1]['end'] = e['end']; merged[-1]['rows'] += e['rows']; continue
        if merged and e['end'] - e['start'] < MIN_EVENT and merged[-1]['end'] == e['start'] and merged[-1]['key']:
            merged[-1]['end'] = e['end']; continue
        merged.append(e)
    if not outlined:
        build_up(merged)
    for e in merged:
        e['lines'] = [{'text': text, 'lit': lit,
                       'cx': float(np.median([rs[i]['cx'] for rs in e['rows'] if len(rs) > i])),
                       'cy': float(np.median([rs[i]['cy'] for rs in e['rows'] if len(rs) > i]))}
                      for i, (text, lit) in enumerate(e['key'])]
    return [e for e in merged if e['key']]


def _pixel_iou(font_obj, text, gt_mask):
    """Exact pixel mask IoU between rendered `text` and measured source glyph mask `gt_mask`."""
    if gt_mask is None or gt_mask.size == 0:
        return 0.0
    gh, gw = gt_mask.shape
    pad = 4
    canvas = Image.new('L', (gw + 2 * pad, gh + 2 * pad), 0)
    dr = ImageDraw.Draw(canvas)
    l, t, r, b = dr.textbbox((0, 0), text, font=font_obj, anchor='ls')
    tw, th = r - l, b - t
    if tw <= 0 or th <= 0:
        return 0.0
    tx = pad + (gw - tw) / 2.0 - l
    ty = pad + (gh - th) / 2.0 - t
    dr.text((tx, ty), text, font=font_obj, fill=255, anchor='ls')
    pred = np.asarray(canvas)[pad:pad + gh, pad:pad + gw] >= 128
    inter = int(np.logical_and(pred, gt_mask).sum())
    union = int(np.logical_or(pred, gt_mask).sum())
    return inter / max(1, union)


def style_from(samples, highlight, W=720, H=1280, force_outlined=False, word_highlight_color=None):
    """Auto-match exact font family, size, stroke width, shadow, accent color, ALL-CAPS, and locked baseline."""
    outlined_hits = sum(1 for s in samples if s.get('outlined'))
    outlined = force_outlined or (len(samples) > 0 and outlined_hits >= max(1, len(samples) * 0.45))

    if outlined:
        clean = [s for s in samples if s.get('outlined') and s.get('w_width') and len(s['text']) >= 6]
        if not clean:
            clean = [s for s in samples if s.get('w_width')]

        # Detect film-wide ALL-CAPS (e.g. Anton TikTok/Shorts style)
        alpha_chars = [ch for s in clean for ch in s['text'] if ch.isalpha()]
        all_caps = bool(alpha_chars and (sum(ch.isupper() for ch in alpha_chars) / len(alpha_chars)) >= 0.85)

        by_txt = {}
        for s in clean:
            key_t = s['text'].upper() if all_caps else s['text']
            by_txt.setdefault(key_t, []).append(s)
        agg = []
        for txt, grp in by_txt.items():
            med_w = float(np.median([g['w_width'] for g in grp]))
            med_h = float(np.median([g['letter'] for g in grp]))
            # Pick the sample closest to median width/height for pixel IoU verification
            rep = min(
                (g for g in grp if g.get('mask_crop') is not None),
                key=lambda g: abs(g['w_width'] - med_w) + abs(g['letter'] - med_h),
                default=None,
            )
            agg.append({
                'text': txt,
                'w_width': med_w,
                'letter': med_h,
                'w_top': float(np.median([g['w_top'] for g in grp])),
                'w_bot': float(np.median([g['w_bot'] for g in grp])),
                'w_cx': float(np.median([g['w_cx'] for g in grp])),
                'mask_crop': rep['mask_crop'] if rep is not None else None,
            })

        avail = [(fp, idx) for fp, idx in OUTLINE_FONT_CANDIDATES if Path(fp).is_file()]
        dummy = ImageDraw.Draw(Image.new('L', (10, 10)))
        med_letter_h = float(np.median([g['letter'] for g in agg])) if agg else 24.0
        sz_lo = max(14, int(round(med_letter_h * 0.85)))
        sz_hi = min(84, int(round(med_letter_h * 1.65)))

        # Step 1: Fast width/height screening across all candidate fonts
        shortlist = []
        for rank, (fp, idx) in enumerate(avail):
            best_for_font = None
            for sz in range(sz_lo, sz_hi + 1):
                try:
                    f = ImageFont.truetype(fp, sz, index=idx)
                except Exception:
                    break
                w_errs, h_errs = [], []
                for g in agg[:25]:
                    l, t, r, b = dummy.textbbox((0, 0), g['text'], font=f, anchor='ls')
                    w_errs.append(abs((r - l) - g['w_width']) / max(40.0, g['w_width']))
                    h_errs.append(abs((b - t) - g['letter']) / max(12.0, g['letter']))
                if not w_errs:
                    continue
                geom_err = float(np.median(w_errs)) + 1.2 * float(np.median(h_errs))
                if best_for_font is None or geom_err < best_for_font[0]:
                    best_for_font = (geom_err, rank, fp, idx, sz)
            if best_for_font is not None:
                shortlist.append(best_for_font)

        shortlist.sort(key=lambda x: x[0])
        # Step 2: Refine top 6 font candidates with exact pixel-mask IoU against real source frames!
        iou_samples = [g for g in agg if g.get('mask_crop') is not None][:8]
        best_fit = None
        for geom_err, rank, fp, idx, best_sz in shortlist[:6]:
            for sz in range(max(sz_lo, best_sz - 2), min(sz_hi, best_sz + 2) + 1):
                try:
                    f = ImageFont.truetype(fp, sz, index=idx)
                except Exception:
                    continue
                w_errs, h_errs, ious = [], [], []
                for g in agg[:20]:
                    l, t, r, b = dummy.textbbox((0, 0), g['text'], font=f, anchor='ls')
                    w_errs.append(abs((r - l) - g['w_width']) / max(40.0, g['w_width']))
                    h_errs.append(abs((b - t) - g['letter']) / max(12.0, g['letter']))
                for g in iou_samples:
                    ious.append(_pixel_iou(f, g['text'], g['mask_crop']))
                mean_iou = float(np.median(ious)) if ious else 0.0
                # Combine geometric error + pixel IoU (lower is better; tiny rank tie-breaker)
                score = float(np.median(w_errs)) + 1.1 * float(np.median(h_errs)) + 0.9 * (1.0 - mean_iou) + rank * 0.004
                if best_fit is None or score < best_fit[0]:
                    best_fit = (score, mean_iou, fp, idx, sz)

        if best_fit:
            _, best_iou, fp, idx, sz = best_fit
        else:
            fp, idx, sz, best_iou = (avail[0][0], avail[0][1], 24, 0.0) if avail else (None, 0, 24, 0.0)

        f = ImageFont.truetype(fp, sz, index=idx) if fp else cf.font(sz)
        base_ys, cxs = [], []
        for g in agg:
            l, t, r, b = dummy.textbbox((0, 0), g['text'], font=f, anchor='ls')
            base_ys.append(g['w_top'] - t - 0.5)
            cxs.append(g['w_cx'])
        fixed_base_y = round(float(np.median(base_ys)), 1) if base_ys else round(H * 0.608, 1)
        med_cx = float(np.median(cxs)) if cxs else W / 2.0
        fixed_cx = round(W / 2.0, 1) if abs(med_cx - W / 2.0) <= 22.0 else round(med_cx, 1)

        # Measure actual stroke width from source outline thickness (falls back to proportional formula)
        sw_samples = [int(s['stroke_width']) for s in clean if s.get('stroke_width')]
        sw_prop = max(1, int(round(sz * 0.083)))
        sw = int(round(float(np.median(sw_samples)))) if sw_samples else sw_prop
        sw = max(1, min(6, sw))

        return {
            'outlined': True,
            'all_caps': all_caps,
            'font_path': fp,
            'font_index': idx,
            'font_size': float(sz),
            'font_iou': round(best_iou, 4),
            'stroke_width': sw,
            'shadow_alpha': 90,
            'fixed_cx': fixed_cx,
            'fixed_base_y': fixed_base_y,
            'box_height': round(sz * 1.25, 1),
            'box_pad': round(sz * 0.25, 1),
            'highlight': None,
            'word_highlight_color': list(word_highlight_color) if word_highlight_color else None,
        }

    # Classic karaoke-box style
    ref = cf.font(100)
    sizes, boxes, pads = [], [], []
    for s in samples:
        l, t, r, b = ref.getbbox(s['text'], anchor='ls')
        if b - t > 0:
            sizes.append(100 * s['letter'] / (b - t))
        if s.get('box_h'):
            boxes.append(s['box_h'])
        if s.get('pad'):
            pads.append(s['pad'])
    size = float(np.median(sizes)) if sizes else 30.0
    return {
        'outlined': False,
        'all_caps': False,
        'font_size': round(size, 1),
        'box_height': round(float(np.median(boxes)), 1) if boxes else round(size * 1.25, 1),
        'box_pad': round(float(np.median(pads)), 1) if pads else round(size * .25, 1),
        'highlight': highlight,
        'word_highlight_color': None,
    }


def detect_word_highlights_for_span(a, b, clip, draw_at, style):
    """Pass 2 (for outlined + per-word accent color films): measure exact highlighted word index on every frame."""
    wh_col = style.get('word_highlight_color')
    if not style.get('outlined') or not wh_col:
        return
    f = load_font(style)
    fixed_cx = style.get('fixed_cx', 360.0)
    fixed_base = style.get('fixed_base_y', 945.0)
    cap = f.getbbox('H', anchor='ls')
    cap_h = max(14, int(round(cap[3] - cap[1])))
    all_caps = bool(style.get('all_caps'))
    space_w = f.getlength(' ')
    col_arr = np.array(wh_col, np.int16)

    per_frame_lit = {}
    for k, frame in enumerate(frames_of(clip)):
        fno = a + k
        if fno >= b or fno not in draw_at:
            continue
        H, W = frame.shape[:2]
        y0 = max(0, int(round(fixed_base - cap_h - 6)))
        y1 = min(H, int(round(fixed_base + 8)))
        lines = draw_at[fno]
        lit_for_lines = []
        for ln in lines:
            raw_txt = (ln['text'].upper() if all_caps else ln['text']).strip()
            words = raw_txt.split()
            if not words:
                lit_for_lines.append([])
                continue
            widths = [f.getlength(wd) for wd in words]
            total = sum(widths) + space_w * (len(words) - 1)
            cx = fixed_cx if len(lines) == 1 else ln['cx']
            x = cx - total / 2.0
            scores = []
            for wd, ww in zip(words, widths):
                wx0 = max(0, int(round(x - 2)))
                wx1 = min(W, int(round(x + ww + 2)))
                crop = frame[y0:y1, wx0:wx1].astype(np.int16)
                if crop.size == 0:
                    scores.append(0.0)
                else:
                    spread = crop.max(axis=2) - crop.min(axis=2)
                    white = (crop.min(axis=2) >= 175) & (spread <= 45)
                    acc = (np.abs(crop - col_arr).max(axis=2) <= 62) & (crop.max(axis=2) >= 150) & (spread >= 55)
                    denom = int((white | acc).sum())
                    scores.append(float(acc.sum()) / max(12, denom))
                x += ww + space_w
            lit_idxs = [i for i, sc in enumerate(scores) if sc >= 0.32]
            if not lit_idxs and scores and max(scores) >= 0.22:
                lit_idxs = [int(np.argmax(scores))]
            lit_for_lines.append(lit_idxs)
        per_frame_lit[fno] = lit_for_lines

    # 3-frame majority/flicker smoothing per line so 1-frame highlight blips disappear
    fnos = sorted(per_frame_lit)
    for idx, fno in enumerate(fnos):
        cur = per_frame_lit[fno]
        if 0 < idx < len(fnos) - 1 and fnos[idx - 1] == fno - 1 and fnos[idx + 1] == fno + 1:
            prev_l, next_l = per_frame_lit[fno - 1], per_frame_lit[fno + 1]
            if prev_l == next_l and prev_l != cur:
                cur = prev_l
        new_lines = []
        for li, ln in enumerate(draw_at[fno]):
            lit_w = cur[li] if li < len(cur) else []
            new_lines.append({**ln, 'lit_words': lit_w})
        draw_at[fno] = new_lines


def line_mappings(lyrics_map):
    global_map = cf.word_map(lyrics_map)
    rows = []
    for row in lyrics_map.get('lines', []):
        if row.get('changed') and not row.get('deleted'):
            local = cf.word_map({'lines': [row]})
            merged = dict(global_map)
            merged.update(local)
            rows.append((row['start'], row['end'], merged))
    return rows


def mapping_at(mappings, t, pad=1.5):
    hits = [m for a, b, m in mappings if a - pad <= t <= b + pad]
    return hits[0] if hits else {}


def _norm(tok):
    return re.sub(r"[^a-z0-9áéíóúñü']", '', tok.lower())


def karaoke_remap(text, mapping):
    if not mapping:
        return text
    toks = text.split()
    for _ in range(4):
        low = [_norm(t) for t in toks]
        best = None
        for k, v in mapping.items():
            kt, vt = k.split(), v.split()
            for i in range(len(kt)):
                for p in range(len(low)):
                    n = 0
                    while i + n < len(kt) and p + n < len(low) and kt[i + n] == low[p + n]:
                        n += 1
                    if n and any(len(w) >= 3 and w not in cf.STOP for w in kt[i:i + n]) and (best is None or n > best[0]):
                        best = (n, p, i, kt, vt)
        if not best:
            break
        n, p, i, kt, vt = best
        a = round(i * len(vt) / len(kt)); b = max(a + 1, round((i + n) * len(vt) / len(kt)))
        new = vt[a:b] or vt[-1:]
        old = toks[p:p + n]
        lead = re.match(r'^([^A-Za-z0-9áéíóúñüÁÉÍÓÚÑÜ]*)', old[0]).group(1)
        tail = old[-1][len(old[-1].rstrip(',.!?"\'')):]
        if all(o.isupper() and len(_norm(o)) > 1 for o in old):
            new = [w.upper() for w in new]
        elif all(o[:1].isupper() for o in old if _norm(o)):
            new = ['NutriSecret' if w.lower() == 'nutrisecret' else w[:1].upper() + w[1:] for w in new]
        elif old[0][:1].isupper():
            new = [('NutriSecret' if new[0].lower() == 'nutrisecret' else new[0][:1].upper() + new[0][1:])] + [
                'NutriSecret' if w.lower() == 'nutrisecret' else w.lower() for w in new[1:]
            ]
        else:
            new = [w.lower() if w.lower() != 'nutrisecret' else 'NutriSecret' for w in new]
        new[0] = lead + new[0]
        new[-1] += tail
        toks = toks[:p] + new + toks[p + n:]
    return ' '.join(toks)


def _map_lit_indices(lit_words, n_old, n_new):
    if not lit_words or n_new <= 0:
        return set()
    if n_old == n_new:
        return {i for i in lit_words if 0 <= i < n_new}
    mapped = set()
    for i in lit_words:
        j = round(i * (n_new - 1) / max(1, n_old - 1)) if n_old > 1 else 0
        mapped.add(max(0, min(n_new - 1, j)))
    return mapped


def draw_lines(img, lines, style, mapping):
    """Render captions matching source font, size, outline/shadow, accent word color, and locked baseline."""
    f = load_font(style)
    if style.get('outlined'):
        sw = int(style.get('stroke_width', 2))
        sh_alpha = int(style.get('shadow_alpha', 90))
        fixed_cx = style.get('fixed_cx', img.size[0] / 2.0)
        fixed_base = style.get('fixed_base_y')
        all_caps = bool(style.get('all_caps'))
        wh_col = tuple(int(c) for c in style['word_highlight_color']) if style.get('word_highlight_color') else None
        cap = f.getbbox('H', anchor='ls')
        half = (cap[3] - cap[1]) / 2.0
        line_gap = style['font_size'] * 1.25
        space_w = f.getlength(' ')
        rendered = []
        for idx, ln in enumerate(lines):
            orig_words = ln['text'].strip().split()
            txt = karaoke_remap(ln['text'], mapping).strip()
            if all_caps:
                txt = txt.upper()
            if not txt:
                continue
            words = txt.split()
            widths = [f.getlength(w) for w in words]
            tw = sum(widths) + space_w * (len(words) - 1)
            cx = fixed_cx if len(lines) == 1 else ln['cx']
            x = cx - tw / 2.0
            if fixed_base is not None and len(lines) == 1:
                base = fixed_base
            elif fixed_base is not None:
                base = fixed_base + (idx - (len(lines) - 1) / 2.0) * line_gap
            else:
                base = ln['cy'] + half
            lit_set = _map_lit_indices(ln.get('lit_words') or [], len(orig_words), len(words)) if wh_col else set()
            xs = []
            cur_x = x
            for ww in widths:
                xs.append(cur_x); cur_x += ww + space_w
            rendered.append((words, xs, base, lit_set))
        if not rendered:
            return img
        if sh_alpha > 0:
            shadow = Image.new('L', img.size, 0)
            sd = ImageDraw.Draw(shadow)
            for words, xs, base, _ in rendered:
                for wd, x0 in zip(words, xs):
                    sd.text((x0, base + 2), wd, font=f, fill=sh_alpha, anchor='ls', stroke_width=sw, stroke_fill=sh_alpha)
            img.paste(Image.new('RGB', img.size, (0, 0, 0)), (0, 0), shadow.filter(ImageFilter.GaussianBlur(1.5 if sw >= 3 else 1.2)))
        draw = ImageDraw.Draw(img)
        for words, xs, base, lit_set in rendered:
            for wi, (wd, x0) in enumerate(zip(words, xs)):
                fill_rgb = wh_col if (wh_col and wi in lit_set) else (255, 255, 255)
                draw.text((x0, base), wd, font=f, fill=fill_rgb, anchor='ls', stroke_width=sw, stroke_fill=(0, 0, 0))
        return img

    # Classic karaoke-box rendering
    cap = f.getbbox('H', anchor='ls')
    half = (cap[3] - cap[1]) / 2
    shadow = Image.new('L', img.size, 0); sd = ImageDraw.Draw(shadow)
    plan = []
    for ln in lines:
        words = karaoke_remap(ln['text'], mapping).split()
        if not words:
            continue
        space = f.getlength(' ')
        widths = [f.getlength(w) for w in words]
        total = sum(widths) + space * (len(words) - 1)
        x = ln['cx'] - total / 2
        base = ln['cy'] + half
        xs = []
        for w in widths:
            xs.append(x); x += w + space
        plan.append((words, widths, xs, base, ln['lit']))
        for i, (wd, x0) in enumerate(zip(words, xs)):
            if not (ln['lit'] and i == len(words) - 1):
                sd.text((x0, base + 1), wd, font=f, fill=170, anchor='ls')
    img.paste(Image.new('RGB', img.size, (0, 0, 0)), (0, 0), shadow.filter(ImageFilter.GaussianBlur(1.5)))
    draw = ImageDraw.Draw(img)
    for words, widths, xs, base, lit in plan:
        if lit and style.get('highlight'):
            bh, pad = style['box_height'], style['box_pad']
            top = base - half - bh / 2
            draw.rounded_rectangle([xs[-1] - pad, top, xs[-1] + widths[-1] + pad, top + bh], radius=max(2, int(bh * .22)),
                                   fill=tuple(int(c) for c in style['highlight']))
        for wd, x0 in zip(words, xs):
            draw.text((x0, base), wd, font=f, fill=(255, 255, 255), anchor='ls')
    return img


def probe_film_caption_mode(found):
    """Detect film-wide whether captions are black-outlined (+ optional accent word color) or karaoke-box style."""
    outline_votes, band_ys, band_hs, sizes_wh = [], [], [], []
    accent_pixels = []
    accent_frame_hits = 0
    outlined_frame_count = 0

    for a, b, sid, clip, scan, lines, band in found:
        W, H = scan['width'], scan['height']
        sizes_wh.append((W, H))
        if not lines:
            continue
        if band is not None:
            band_ys.append(band * H)
        by_f = {}
        for d in scan['detections']:
            if d['frame'] in lines and list(d['bbox']) in [list(bb) for bb in lines[d['frame']]]:
                by_f.setdefault(d['frame'], []).append(d)
        want = set(sorted(by_f)[::max(1, len(by_f) // 6)])
        for k, frame in enumerate(frames_of(clip)):
            if k not in want:
                continue
            for d in by_f[k]:
                x, y, w, h = [int(round(v)) for v in d['bbox']]
                X0, Y0, X1, Y1 = max(0, x - 8), max(0, y - 8), min(W, x + w + 8), min(H, y + h + 8)
                crop = frame[Y0:Y1, X0:X1].astype(np.int16)
                if crop.size == 0:
                    continue
                spread = crop.max(2) - crop.min(2)
                white = strokes((crop.min(2) >= 180) & (spread <= 40))
                acc = strokes(accent_letter_mask(crop, None))
                if acc.sum() >= 12:
                    acc_ol, _, _ = measure_outline(crop, acc)
                    if not acc_ol:
                        acc[:] = False
                else:
                    acc[:] = False
                fill = white | acc
                has_ol, _, _ = measure_outline(crop, fill)
                outline_votes.append(has_ol)
                if has_ol:
                    outlined_frame_count += 1
                    band_ys.append(y + h / 2.0)
                    band_hs.append(h)
                    if acc.sum() >= 25:
                        accent_frame_hits += 1
                        pts = crop[acc]
                        if len(pts) > 200:
                            pts = pts[::max(1, len(pts) // 200)]
                        accent_pixels.append(pts)

    film_outlined = len(outline_votes) >= 3 and sum(outline_votes) >= len(outline_votes) * 0.5
    film_band_y = float(np.median(band_ys)) if band_ys else None
    film_band_h = float(np.median(band_hs)) if band_hs else None
    word_highlight_color = None
    if film_outlined and accent_pixels and accent_frame_hits >= max(2, int(outlined_frame_count * 0.12)):
        all_acc = np.concatenate(accent_pixels, axis=0)
        word_highlight_color = tuple(int(round(v)) for v in np.median(all_acc, axis=0))
    W, H = sizes_wh[0] if sizes_wh else (720, 1280)
    return film_outlined, film_band_y, film_band_h, W, H, word_highlight_color


def prepare(master, source, edit_plan_path, lyrics_map_path, work, fps):
    """The caption events of every generated span and the film's exact matched caption style."""
    plan = json.loads(Path(edit_plan_path).read_text(encoding='utf-8'))
    lyrics_map = json.loads(Path(lyrics_map_path).read_text(encoding='utf-8'))
    run_dir = Path(edit_plan_path).parent
    spans = sorted((round(float(r['source_start']) * fps), round(float(r['source_end']) * fps), r['id'])
                   for r in plan.get('replacements', []))
    found, colour_samples = [], []
    for a, b, sid in spans:
        clip, scan, lines, band = segment_source(sid, a, b, fps, source, run_dir, lyrics_map, work)
        found.append((a, b, sid, clip, scan, lines, band))
        if lines:
            colour_samples += highlight_samples(clip, lines)

    film_outlined, film_band_y, film_band_h, W, H, word_highlight_color = probe_film_caption_mode(found)
    hi = None if film_outlined else (tuple(int(v) for v in np.median(colour_samples, axis=0)) if colour_samples else None)

    draw_at, all_samples, rows = {}, [], []
    mappings = line_mappings(lyrics_map)
    for a, b, sid, clip, scan, lines, band in found:
        if not film_outlined and not lines:
            rows.append({'id': sid, 'frames': [a, b], 'events': 0}); continue
        tl, samples = segment_timeline(a, b, fps, clip, scan, lines, lyrics_map, hi,
                                       film_outlined=film_outlined, film_band_y=film_band_y,
                                       film_band_h=film_band_h, word_highlight_color=word_highlight_color)
        all_samples += samples
        evs = events(tl, outlined=film_outlined)
        for e in evs:
            for fno in range(e['start'], e['end']):
                draw_at[fno] = e['lines']
        rows.append({
            'id': sid, 'frames': [a, b], 'events': len(evs),
            'lines': [
                {
                    't': round(e['start'] / fps, 2),
                    'text': ' / '.join(karaoke_remap(l['text'], mapping_at(mappings, e['start'] / fps)) for l in e['lines']),
                    'lit': [l['lit'] for l in e['lines']],
                }
                for e in evs
            ][:60],
        })
    style = style_from(all_samples, hi, W=W, H=H, force_outlined=film_outlined,
                       word_highlight_color=word_highlight_color)

    # Pass 2: For outlined films with per-word color highlight, measure exact highlighted word(s) per frame
    if style.get('outlined') and style.get('word_highlight_color'):
        for a, b, sid, clip, scan, lines, band in found:
            detect_word_highlights_for_span(a, b, clip, draw_at, style)

    # Normalize reported line texts to ALL-CAPS when film is ALL-CAPS
    if style.get('all_caps'):
        for row in rows:
            for ln in row.get('lines', []):
                ln['text'] = ln['text'].upper()

    return {'draw_at': draw_at, 'style': style, 'mappings': mappings, 'segments': rows, 'fps': fps}


def apply(frame, i, prep):
    """frame: HxWx3 RGB uint8 of master frame i; draws the matched caption when i is in a generated span."""
    if i not in prep['draw_at']:
        return frame
    img = draw_lines(Image.fromarray(frame), prep['draw_at'][i], prep['style'], mapping_at(prep['mappings'], i / prep['fps']))
    return np.asarray(img)


def summary(prep):
    return {
        'schema_version': SCHEMA,
        'status': 'drawn' if prep['draw_at'] else 'no_captions_in_generated_spans',
        'frames_with_captions': len(prep['draw_at']),
        'style': prep['style'],
        'segments': prep['segments'],
    }


def render(master, source, edit_plan_path, lyrics_map_path, output, report, fps):
    with tempfile.TemporaryDirectory(prefix='.caption-render-', dir=Path(output).parent) as folder:
        prep = prepare(master, source, edit_plan_path, lyrics_map_path, Path(folder), fps)
    result = summary(prep)
    if not prep['draw_at']:
        atomic_json(report, {**result, 'output': None}); return {**result, 'output': None}
    W, H, rate = cc.probe(master)
    dec = subprocess.Popen([cc.FFMPEG, '-v', 'error', '-i', str(master), '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'], stdout=subprocess.PIPE)
    enc = subprocess.Popen([cc.FFMPEG, '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', f'{W}x{H}', '-r', rate, '-i', '-',
                            '-i', str(master), '-map', '0:v:0', '-map', '1:a:0?', '-c:v', 'libx264', '-preset', 'medium', '-crf', '12',
                            '-pix_fmt', 'yuv420p', '-c:a', 'copy', str(output)], stdin=subprocess.PIPE)
    size, i = W * H * 3, 0
    while True:
        buf = dec.stdout.read(size)
        if len(buf) < size:
            break
        if i in prep['draw_at']:
            buf = apply(np.frombuffer(buf, np.uint8).reshape(H, W, 3), i, prep).tobytes()
        enc.stdin.write(buf); i += 1
    enc.stdin.close(); enc.wait(); dec.wait()
    if enc.returncode or dec.returncode:
        raise SystemExit('caption render encode failed')
    result = {**result, 'output': str(Path(output).resolve()), 'output_sha256': file_sha256(output)}
    atomic_json(report, result)
    return result
