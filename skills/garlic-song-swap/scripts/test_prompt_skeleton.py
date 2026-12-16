"""Agent-written five-section prompts: fixed product parts from the skeleton. No API requests."""
import re
import unittest

import prompt_skeleton as ps
import workflow

COMPETITOR = "台面上的白底砖红边大蒜包装袋"


def filled(skeleton):
    body = ps.strip_comments(skeleton)
    for marker, text in (("【写：哪只手】", "右手"), ("【写：台面】", "浅色台面")):
        body = body.replace(marker, text)
    return re.sub(r"【写[^】]*】", "近景写实画面", body)


class SkeletonTests(unittest.TestCase):
    def test_skeleton_fill_passes_both_checks(self):
        skeleton = ps.build("pouch_and_softgels", COMPETITOR, ["pouch_standing", "pouch_pour_softgels"])
        self.assertIn("【写", skeleton)
        prompt = filled(skeleton)
        ps.check_against_skeleton(prompt, skeleton)
        self.assertEqual(workflow.check_five_section_prompt(prompt, 3, "S1"), [])

    def test_unfilled_or_changed_product_parts_are_rejected(self):
        skeleton = ps.build("pouch", COMPETITOR, ["pouch_in_hand"])
        with self.assertRaisesRegex(ValueError, "unfilled"):
            ps.check_against_skeleton(ps.strip_comments(skeleton), skeleton)
        prompt = filled(skeleton)
        for old, new in (
            ("正面文字清晰朝向镜头", "袋子放着"),
            ("完全替换为1袋NutriSecret红棕配米白正面自立拉链袋", "替换为袋子"),
            ("握住NutriSecret自立拉链袋袋身，正面朝镜头", "单手拿着袋子"),
        ):
            with self.subTest(old=old), self.assertRaises(ValueError):
                ps.check_against_skeleton(prompt.replace(old, new), skeleton)

    def test_each_form_names_exactly_its_images(self):
        for form, count in (
            ("pouch", 2),
            ("pouch_views_only", 1),
            ("softgels", 1),
            ("pouch_and_softgels", 3),
            ("pouch_views_and_softgels", 2),
            ("screen_page", 1),
        ):
            with self.subTest(form=form):
                prompt = filled(ps.build(form, COMPETITOR, ["no_product"]))
                workflow.check_five_section_prompt(prompt, count, "S1")
                self.assertNotIn(f"@图片{count + 1}", prompt)

    def test_every_package_stage_names_an_in_shot_size_reference(self):
        skeleton = ps.build("pouch_and_softgels", COMPETITOR, ["pouch_standing", "pouch_pour_softgels", "no_product"])
        self.assertEqual(skeleton.count("大小参照：【写"), 2)
        self.assertIn(ps.SCALE_VIDEO, skeleton)
        self.assertIn(ps.SCALE_KEEP, skeleton)
        prompt = filled(skeleton)
        good = "大小参照：自封袋袋高略短于他发际线到下颌的距离，袋宽约占他脸宽的七成半，单手五指即可握住袋身大半高度。"
        prompt = prompt.replace("大小参照：近景写实画面。", good)
        self.assertIsInstance(workflow.check_five_section_prompt(prompt, 3, "S1"), list)
        for bad, why in (
            (prompt.replace(good, "", 1), "没写"),
            (prompt.replace(good, "大小参照：自封袋和原片里的原袋一样大，比手掌略宽。", 1), "不能当参照"),
            (prompt.replace("不忽大忽小", "大小不变"), "忽大忽小"),
            (prompt.replace(ps.SCALE_VIDEO, ""), "不沿用"),
        ):
            with self.subTest(why=why), self.assertRaisesRegex(ValueError, why):
                workflow.check_five_section_prompt(bad, 3, "S1")
        with self.assertRaises(ValueError):
            ps.check_against_skeleton(prompt.replace(ps.SCALE_VIDEO, ""), skeleton)
        other = filled(ps.build("pouch", "绿色玻璃小瓶和银色瓶盖", ["pouch_in_hand"])).replace(
            "大小参照：近景写实画面。", "大小参照：自封袋比绿色玻璃小瓶高一截，比他的手掌略宽。"
        )
        with self.assertRaisesRegex(ValueError, "绿色玻璃小瓶"):
            workflow.check_five_section_prompt(other, 2, "S1")

    def test_pour_stage_keeps_three_ruby_softgels(self):
        skeleton = ps.build("pouch_and_softgels", COMPETITOR, ["pouch_pour_softgels"])
        self.assertIn("3粒半透明宝石红色椭圆形软胶囊", skeleton)
        with self.assertRaisesRegex(ValueError, "pouch_pour_softgels"):
            ps.check_against_skeleton(filled(skeleton).replace("将3粒半透明宝石红色椭圆形软胶囊轻倒入", "将2粒胶囊倒入"), skeleton)


if __name__ == "__main__":
    unittest.main()
