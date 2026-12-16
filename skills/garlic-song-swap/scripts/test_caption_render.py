"""Unit tests locking in pixel-matched black-outlined, per-word color-highlight, and karaoke subtitle rendering."""
from __future__ import annotations

import unittest
from pathlib import Path
import numpy as np
from PIL import Image

import caption_fix as cf
import caption_render as cr


def _render_synthetic_outlined(text: str, size: int = 24, sw: int = 2, bg=(180, 180, 180),
                               font_path=None, font_index=0, word_hl=None, lit_words=None,
                               base_y: float = 780.0, all_caps: bool = False):
    img = Image.new("RGB", (720, 1280), bg)
    fp = font_path or next((p for p, _ in cr.OUTLINE_FONT_CANDIDATES if Path(p).is_file()), None)
    idx = font_index if font_path else next((i for p, i in cr.OUTLINE_FONT_CANDIDATES if Path(p).is_file()), 0)
    style = {
        "outlined": True,
        "all_caps": all_caps,
        "font_path": fp,
        "font_index": idx,
        "font_size": float(size),
        "stroke_width": sw,
        "shadow_alpha": 90,
        "fixed_cx": 360.0,
        "fixed_base_y": base_y,
        "highlight": None,
        "word_highlight_color": list(word_hl) if word_hl else None,
    }
    cr.draw_lines(
        img,
        [{"text": text, "cx": 360.0, "cy": base_y - size * 0.4, "lit": False, "lit_words": lit_words or []}],
        style,
        {},
    )
    return np.asarray(img), style


class OutlinedCaptionRenderTests(unittest.TestCase):
    def test_measure_outline_and_bright_background_rescue(self):
        frame, _ = _render_synthetic_outlined("and 70% off right now", size=24, sw=2, bg=(235, 235, 235))
        st = cr.line_state(frame, [220, 758, 280, 30], highlight=None, text="and 70% off right now", film_outlined=True)
        self.assertIsNotNone(st)
        self.assertTrue(st["outlined"])
        self.assertFalse(st["lit"])
        self.assertGreaterEqual(st["letter"], 16)

    def test_clean_line_preserves_compounds_numbers_and_fixes_glued_i(self):
        words = ["two", "three", "four", "softgels", "soft", "gels", "every", "morning", "i", "take", "started", "fighting", "if", "the", "link", "30-day", "money-back", "guarantee", "dark", "pouch", "else"]
        self.assertEqual(cr.clean_line("TWO SOFT GELS-", words, outlined=True), "TWO SOFT GELS")
        self.assertEqual(cr.clean_line("30-DAY MONEY-BACK", words, outlined=True), "30-DAY MONEY-BACK")
        self.assertEqual(cr.clean_line("ITAKE TWO", words, outlined=True), "I TAKE TWO")
        self.assertEqual(cr.clean_line("OTAKE TWO", words, outlined=True), "I TAKE TWO")
        self.assertEqual(cr.clean_line("ISTARTED FIGHTING", words, outlined=True), "I STARTED FIGHTING")
        self.assertEqual(cr.clean_line("CIF THE LINK", words, outlined=True), "IF THE LINK")
        self.assertEqual(cr.clean_line("A-DARK POUCH", words, outlined=True), "A DARK POUCH")
        self.assertEqual(cr.clean_line("60 STILL PUTTING", words, outlined=True), "60 STILL PUTTING")
        self.assertEqual(cr.clean_line("MORNING SINCE D", words, outlined=True), "MORNING SINCE I")

    def test_karaoke_remap_preserves_brand_case_and_serving_size(self):
        mapping = {"resilia": "NutriSecret", "two": "three"}
        self.assertEqual(cr.karaoke_remap("OF RESILIA", mapping), "OF NUTRISECRET")
        self.assertEqual(cr.karaoke_remap("TWO SOFT GELS", mapping), "THREE SOFT GELS")
        self.assertEqual(cr.karaoke_remap("TWO OF THESE", mapping), "THREE OF THESE")
        self.assertEqual(cr.karaoke_remap("I TAKE TWO", mapping), "I TAKE THREE")

    def test_style_from_matches_condensed_anton_with_cyan_word_highlight(self):
        anton = str(Path(__file__).resolve().parents[1] / "assets" / "fonts" / "Anton-Regular.ttf")
        self.assertTrue(Path(anton).is_file())
        samples = []
        for txt, lit in [("TWO SOFT GELS", [2]), ("MORNING SINCE I", [1]), ("I TAKE TWO", [2]), ("A DARK POUCH", [0])]:
            frame, _ = _render_synthetic_outlined(
                txt, size=49, sw=4, bg=(50, 40, 35),
                font_path=anton, font_index=0, word_hl=(58, 221, 238), lit_words=lit,
                base_y=945.0, all_caps=True,
            )
            st = cr.line_state(frame, [180, 895, 360, 56], highlight=None, text=txt,
                               film_outlined=True, word_highlight_color=(58, 221, 238))
            self.assertIsNotNone(st)
            samples.append({
                "text": txt, "letter": st["letter"], "box_h": None, "pad": None,
                "outlined": st["outlined"], "stroke_width": st["stroke_width"],
                "w_top": st["w_top"], "w_bot": st["w_bot"], "w_width": st["w_width"],
                "w_cx": st["w_cx"], "mask_crop": st["mask_crop"],
            })
        detected = cr.style_from(samples, highlight=None, W=720, H=1280, force_outlined=True,
                                 word_highlight_color=(58, 221, 238))
        self.assertTrue(detected["outlined"])
        self.assertTrue(detected["all_caps"])
        self.assertIn("Anton-Regular.ttf", detected["font_path"])
        self.assertGreaterEqual(detected["font_size"], 46.0)
        self.assertLessEqual(detected["font_size"], 52.0)
        self.assertGreaterEqual(detected["stroke_width"], 3)
        self.assertAlmostEqual(detected["fixed_cx"], 360.0, delta=1.0)
        self.assertAlmostEqual(detected["fixed_base_y"], 945.0, delta=3.0)
        self.assertEqual(detected["word_highlight_color"], [58, 221, 238])

    def test_caption_fix_detects_and_draws_outlined_kept_shot(self):
        frame, _ = _render_synthetic_outlined("It's called RESILIA", size=24, sw=2, bg=(90, 105, 50))
        spans = cf.word_edits("It's called RESILIA", {"resilia": "NutriSecret"})
        self.assertEqual(spans, [(12, 19, "NUTRISECRET")])
        located = cf.locate(frame, [250, 756, 220, 32], "It's called RESILIA", spans, highlight=None)
        self.assertEqual(len(located), 1)
        self.assertTrue(located[0]["outlined"])
        out_img = cf.draw_word(Image.fromarray(frame), located[0], highlight=None)
        self.assertEqual(out_img.size, (720, 1280))


if __name__ == "__main__":
    unittest.main()
