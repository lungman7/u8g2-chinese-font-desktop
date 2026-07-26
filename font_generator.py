"""中文字形點陣化、OLED 預覽與 U8g2 標頭檔產生。

流程如下：
1. Pillow 只從使用者選到的本機字型讀取指定文字。
2. 每個字元縮放並置中到 16／24／32／48 的固定方格。
3. 同一份單色點陣同時供 128×64 OLED 預覽及 BDF 檔使用。
4. 呼叫 U8g2 官方 bdfconv，輸出可直接 ``#include`` 的 C 陣列。
"""

from __future__ import annotations

import re
import subprocess
import tempfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from font_scanner import FontRecord, supported_codepoints


ALLOWED_SIZES = {16, 24, 32, 48}
VARIABLE_PATTERN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,62}$")
MAX_GLYPHS = 256
OLED_WIDTH = 128
OLED_HEIGHT = 64


@dataclass(slots=True)
class GenerationResult:
    """一次產生作業的結果，供 GUI 顯示檔案大小與缺字資訊。"""

    output_path: Path
    glyph_count: int
    byte_count: int
    missing_characters: list[str]


def unique_characters(text: str) -> list[str]:
    """去除重複字元與換行，但保留使用者原本輸入順序。"""
    return list(dict.fromkeys(char for char in text if char not in "\r\n\0"))


class GlyphRenderer:
    """將選定的 Windows 字型面轉成固定大小的 1-bit 點陣。"""

    def __init__(self, record: FontRecord, size: int, threshold: int = 96) -> None:
        if size not in ALLOWED_SIZES:
            raise ValueError("字型尺寸必須是 16、24、32 或 48。")
        self.record = record
        self.size = size
        self.threshold = threshold
        self._glyph_cache: dict[str, Image.Image] = {}
        self._supported = supported_codepoints(record)
        self._validation_font: ImageFont.FreeTypeFont | None = None

    def missing_characters(self, characters: list[str]) -> list[str]:
        """列出選定字型 cmap 不支援的字元；空白不視為缺字。"""
        if self._supported:
            return [char for char in characters if char != " " and ord(char) not in self._supported]

        # 部分舊版繁體中文字型可由 Windows FreeType 正常顯示，但 fontTools
        # 會因其早期 Big5 cmap 結構而無法建立 Unicode 集合。此時直接比較
        # Pillow 實際取得的字形與「不存在字元」字形，仍可安全判斷。
        if self._validation_font is None:
            self._validation_font = ImageFont.truetype(
                str(self.record.path),
                max(32, self.size * 2),
                index=self.record.face_index,
            )

        def signature(character: str) -> tuple[tuple[int, int], bytes]:
            mask = self._validation_font.getmask(character, mode="L")
            return mask.size, bytes(mask)

        missing_signature = signature("\U0010FFFF")
        return [
            character
            for character in characters
            if character != " " and signature(character) == missing_signature
        ]

    def rasterize(self, character: str) -> Image.Image:
        """產生單一字元的 N×N 單色圖，並快取以加速預覽重繪。"""
        if character in self._glyph_cache:
            return self._glyph_cache[character].copy()

        if character == " ":
            blank = Image.new("1", (self.size, self.size), 0)
            self._glyph_cache[character] = blank
            return blank.copy()

        # 先以大字測量實際邊界，再依字形寬高等比例縮放，避免不同字體裁切。
        trial_size = self.size * 3
        trial_font = ImageFont.truetype(
            str(self.record.path),
            trial_size,
            index=self.record.face_index,
        )
        trial_box = trial_font.getbbox(character)
        glyph_width = max(1, trial_box[2] - trial_box[0])
        glyph_height = max(1, trial_box[3] - trial_box[1])
        margin = max(1, round(self.size * 0.04))
        usable = self.size - margin * 2
        scale = min(usable / glyph_width, usable / glyph_height)
        final_font_size = max(1, round(trial_size * scale))
        font = ImageFont.truetype(
            str(self.record.path),
            final_font_size,
            index=self.record.face_index,
        )

        grayscale = Image.new("L", (self.size, self.size), 0)
        draw = ImageDraw.Draw(grayscale)
        box = draw.textbbox((0, 0), character, font=font)
        width = box[2] - box[0]
        height = box[3] - box[1]
        x = (self.size - width) / 2 - box[0]
        y = (self.size - height) / 2 - box[1]
        draw.text((x, y), character, font=font, fill=255)

        # OLED 只有亮／滅兩種狀態，因此將反鋸齒灰階依門檻轉成 1-bit。
        monochrome = grayscale.point(lambda value: 255 if value >= self.threshold else 0, mode="1")
        self._glyph_cache[character] = monochrome
        return monochrome.copy()


def render_oled_preview(text: str, renderer: GlyphRenderer) -> Image.Image:
    """把文字依固定字格排列在真正 128×64 的 OLED 畫布。

    遇到行尾會自動換行；使用者輸入換行時也會移到下一列。超出 64 像素的
    內容會被裁切，這正是實際 OLED 可見範圍。
    """
    oled = Image.new("1", (OLED_WIDTH, OLED_HEIGHT), 0)
    x = 0
    y = 0

    for character in text:
        if character == "\r":
            continue
        if character == "\n":
            x = 0
            y += renderer.size
            continue
        if x + renderer.size > OLED_WIDTH:
            x = 0
            y += renderer.size
        if y + renderer.size > OLED_HEIGHT:
            break
        oled.paste(renderer.rasterize(character), (x, y))
        x += renderer.size
    return oled


def _bitmap_rows(glyph: Image.Image, size: int) -> list[str]:
    """把 Pillow 1-bit 圖轉成 BDF 所需的逐列十六進位資料。"""
    bytes_per_row = (size + 7) // 8
    rows: list[str] = []
    pixels = glyph.load()
    for y in range(size):
        values: list[int] = []
        for byte_index in range(bytes_per_row):
            value = 0
            for bit in range(8):
                x = byte_index * 8 + bit
                if x < size and pixels[x, y]:
                    value |= 1 << (7 - bit)
            values.append(value)
        rows.append("".join(f"{value:02X}" for value in values))
    return rows


def build_bdf(characters: list[str], renderer: GlyphRenderer) -> str:
    """用同一份預覽點陣建立 Unicode BDF 2.1 字型。"""
    glyphs = characters if " " in characters else [" ", *characters]
    size = renderer.size
    lines = [
        "STARTFONT 2.1",
        f"FONT -WINDOWS-LOCAL-MEDIUM-R-NORMAL--{size}-{size * 10}-75-75-C-{size * 10}-ISO10646-1",
        f"SIZE {size} 75 75",
        f"FONTBOUNDINGBOX {size} {size} 0 0",
        "STARTPROPERTIES 4",
        f"FONT_ASCENT {size}",
        "FONT_DESCENT 0",
        "DEFAULT_CHAR 32",
        'CHARSET_REGISTRY "ISO10646"',
        "ENDPROPERTIES",
        f"CHARS {len(glyphs)}",
    ]

    for character in glyphs:
        codepoint = ord(character)
        lines.extend(
            [
                f"STARTCHAR U+{codepoint:04X}",
                f"ENCODING {codepoint}",
                "SWIDTH 1000 0",
                f"DWIDTH {size} 0",
                f"BBX {size} {size} 0 0",
                "BITMAP",
                *_bitmap_rows(renderer.rasterize(character), size),
                "ENDCHAR",
            ]
        )
    lines.extend(["ENDFONT", ""])
    return "\n".join(lines)


def _converter_path() -> Path:
    """尋找隨程式附帶的 Windows bdfconv.exe。"""
    path = Path(__file__).resolve().parent / "tools" / "bdfconv.exe"
    if not path.is_file():
        raise FileNotFoundError("找不到 tools/bdfconv.exe，請重新下載完整專案。")
    return path


def _wrap_header(
    generated: str,
    text: str,
    record: FontRecord,
    size: int,
    variable: str,
) -> str:
    """在官方轉換結果前加入 Arduino 使用步驟與來源說明。"""
    preview = text.replace("*/", "* /").replace("\r", " ").replace("\n", " ")[:120]
    chinese_characters = [
        character
        for character in unique_characters(text)
        if any(start <= ord(character) <= end for start, end in (
            (0x3400, 0x4DBF),
            (0x4E00, 0x9FFF),
            (0xF900, 0xFAFF),
        ))
    ]
    if chinese_characters:
        chinese_comment = "\n".join(
            f" *   - {character}  U+{ord(character):04X}"
            for character in chinese_characters
        )
    else:
        chinese_comment = " *   （本次輸入未包含中文字）"
    font_name = record.combo_text.replace("*/", "* /")[:120]
    timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    return f"""#pragma once
/*
 * Windows 本機 U8g2 中文字型工具產生
 * 建立時間：{timestamp}
 * 原始字型：{font_name}
 * 字型檔案：{record.path.name}（face index {record.face_index}）
 * 點陣大小：{size} x {size}
 * 收錄文字：{preview}
 * 收錄中文字（已去除重複字元）：
{chinese_comment}
 *
 * Arduino 使用步驟：
 *   1. 將本 .h 放在 Arduino sketch（.ino）同一個資料夾。
 *   2. 在 .ino 開頭加入本檔，例如 #include "u8g2_chinese_{size}.h"
 *   3. 顯示前呼叫 u8g2.setFont({variable});
 *   4. 使用 u8g2.drawUTF8(x, y, "中文字")，程式檔必須存成 UTF-8。
 */

{generated}
"""


def generate_header(
    text: str,
    record: FontRecord,
    size: int,
    variable: str,
    output_path: Path,
) -> GenerationResult:
    """驗證輸入、執行 bdfconv，並把可 include 的標頭檔寫到指定位置。"""
    characters = unique_characters(text)
    if not characters:
        raise ValueError("請先輸入至少一個要收錄的字元。")
    if len(characters) > MAX_GLYPHS:
        raise ValueError(f"不同字元不可超過 {MAX_GLYPHS} 個，目前為 {len(characters)} 個。")
    if any(ord(character) > 0xFFFF for character in characters):
        raise ValueError("U8g2 字型格式不支援表情符號或 Unicode BMP 以外字元。")
    if not VARIABLE_PATTERN.fullmatch(variable):
        raise ValueError("變數名稱只能使用英文字母、數字與底線，且不能以數字開頭。")

    renderer = GlyphRenderer(record, size)
    missing = renderer.missing_characters(characters)
    if missing:
        display = "、".join(repr(character) for character in missing[:12])
        suffix = "…" if len(missing) > 12 else ""
        raise ValueError(f"所選字型缺少以下字元：{display}{suffix}")

    bdf = build_bdf(characters, renderer)
    codepoints = sorted({32, *(ord(character) for character in characters)})
    map_argument = ",".join(str(value) for value in codepoints)

    with tempfile.TemporaryDirectory(prefix="u8g2-desktop-") as temp_dir:
        source = Path(temp_dir) / "font.bdf"
        converted = Path(temp_dir) / "font.h"
        source.write_text(bdf, encoding="ascii")
        command = [
            str(_converter_path()),
            "-f",
            "1",
            "-m",
            map_argument,
            "-n",
            variable,
            "-o",
            str(converted),
            str(source),
        ]
        completed = subprocess.run(
            command,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
            check=False,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if completed.returncode != 0 or not converted.is_file():
            details = (completed.stderr or completed.stdout).strip()
            raise RuntimeError(f"bdfconv 轉換失敗：{details or '沒有錯誤訊息'}")

        generated = converted.read_text(encoding="utf-8", errors="replace")
        header = _wrap_header(generated, text, record, size, variable)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(header, encoding="utf-8", newline="\n")

    return GenerationResult(
        output_path=output_path,
        glyph_count=len(characters),
        byte_count=output_path.stat().st_size,
        missing_characters=missing,
    )
