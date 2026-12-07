"""默认模板去地点（迭代 2）：两行结构 + 预设/内置模板不受影响。"""
from __future__ import annotations

import os
import unittest

from app.builtin_templates import BUILTIN_TEMPLATES
from app.config import DEFAULT_TEMPLATE, LAYOUT_PRESETS, WatermarkConfig
from app.exif_reader import read_exif
from app.renderer import build_fields
from app.config import render_template

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TESTDATA = os.path.join(ROOT, "testdata")
SAMPLE = os.path.join(TESTDATA, "01_sony_landscape.jpg")

EXPECTED = ("{camera} | {lens}\n"
            "{aperture} · {shutter} · {iso} · {focal} | {datetime}")


class DefaultTemplateTest(unittest.TestCase):
    def test_default_template_is_two_lines_without_location(self) -> None:
        self.assertEqual(DEFAULT_TEMPLATE, EXPECTED)
        self.assertEqual(len(DEFAULT_TEMPLATE.split("\n")), 2)
        self.assertNotIn("{location}", DEFAULT_TEMPLATE)

    def test_config_uses_new_default(self) -> None:
        self.assertEqual(WatermarkConfig().template, EXPECTED)

    def test_location_override_still_available(self) -> None:
        # 字段与占位符都保留：用户想手填地点时把 {location} 加回模板即可
        cfg = WatermarkConfig(template="{camera} | {lens}\n{location}",
                              location_override="上海市 黄浦区")
        self.assertEqual(cfg.location_override, "上海市 黄浦区")
        fields = {"{camera}": "SONY ILCE-7M4", "{lens}": "FE 24-70mm F2.8 GM II",
                  "{location}": cfg.location_override}
        lines = render_template(cfg.template, fields, cfg.segment_sep,
                                cfg.hide_empty_lines)
        self.assertEqual(len(lines), 2)
        self.assertEqual(lines[1], ("上海市 黄浦区", ""))

    def test_optional_presets_keep_location(self) -> None:
        # 「时间地点优先」「仅时间地点」名字就带地点，属于可选预设，保持原样
        by_name = dict(LAYOUT_PRESETS)
        for name in ("时间地点优先", "仅时间地点"):
            self.assertIn(name, by_name)
            self.assertIn("{location}", by_name[name])

    def test_builtin_time_place_untouched(self) -> None:
        by_id = {t["id"]: t for t in BUILTIN_TEMPLATES}
        self.assertIn("time_place", by_id)
        self.assertIn("{location}", by_id["time_place"]["overrides"]["template"])

    def test_default_template_renders_two_lines(self) -> None:
        if not os.path.isfile(SAMPLE):
            self.skipTest(f"缺少 testdata 样片：{SAMPLE}")
        info = read_exif(SAMPLE)
        info.location = ""       # 相机无 GPS：第三行不该出现
        cfg = WatermarkConfig()
        lines = render_template(cfg.template, build_fields(info), cfg.segment_sep,
                                cfg.hide_empty_lines)
        self.assertEqual(len(lines), 2)
        for left, right in lines:
            self.assertNotIn("None", left + right)
            self.assertFalse(left.endswith("· "))
            self.assertFalse(right.startswith("·"))


if __name__ == "__main__":
    unittest.main()
