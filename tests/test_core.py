"""核心功能整合測試：掃描中文字型、點陣預覽、BDF 與 U8g2 標頭檔。"""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_DIR))

from font_generator import GlyphRenderer, build_bdf, generate_header, render_oled_preview
from font_scanner import scan_chinese_fonts


class CoreIntegrationTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.fonts = scan_chinese_fonts()
        if not cls.fonts:
            raise unittest.SkipTest("這台 Windows 沒有可測試的中文字型。")

    def test_oled_and_bdf_dimensions(self) -> None:
        renderer = GlyphRenderer(self.fonts[0], 16)
        preview = render_oled_preview("中文字", renderer)
        self.assertEqual(preview.size, (128, 64))
        self.assertEqual(preview.mode, "1")

        bdf = build_bdf(list("中文字"), renderer)
        self.assertTrue(bdf.startswith("STARTFONT 2.1"))
        self.assertIn("ENCODING 20013", bdf)  # 「中」的 Unicode 十進位字碼

    def test_scanner_excludes_japanese_and_korean_font_families(self) -> None:
        """只有中文字型應出現在選單，不接受僅共用部分漢字的日韓字型。"""
        families = {record.family.casefold() for record in self.fonts}
        self.assertNotIn("malgun gothic", families)
        self.assertNotIn("ms gothic", families)
        self.assertIn("microsoft jhenghei", families)
        self.assertTrue(
            all(any("\u3400" <= character <= "\u9fff" for character in record.combo_text)
                for record in self.fonts),
            "下拉選單中的每個中文字型都應含有中文顯示名稱",
        )
        displayed_names = {record.display_name for record in self.fonts}
        self.assertIn("華康中明體", displayed_names)
        self.assertTrue(
            all("华" not in record.combo_text and "体" not in record.combo_text
                for record in self.fonts),
            "下拉選單名稱必須使用繁體中文",
        )

    def test_generate_u8g2_header(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            output = Path(temp_dir) / "u8g2_test_font.h"
            result = generate_header(
                text="中文字",
                record=self.fonts[0],
                size=16,
                variable="u8g2_font_zh_test_16",
                output_path=output,
            )
            content = output.read_text(encoding="utf-8")
            self.assertIn("const uint8_t u8g2_font_zh_test_16", content)
            self.assertIn("#pragma once", content)
            self.assertIn("收錄中文字（已去除重複字元）", content)
            self.assertIn("- 中  U+4E2D", content)
            self.assertEqual(result.glyph_count, 3)
            self.assertGreater(result.byte_count, 100)


if __name__ == "__main__":
    unittest.main()
