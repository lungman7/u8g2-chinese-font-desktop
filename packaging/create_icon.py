"""建立 Windows 程式與安裝檔使用的多尺寸 ICO 圖示。

圖示直接以 Pillow 繪製，不依賴外部圖片素材。中央「字」代表中文字型工具，
深色底與螢光綠則沿用主程式介面的品牌色。
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont


PROJECT_DIR = Path(__file__).resolve().parents[1]
OUTPUT_PATH = PROJECT_DIR / "packaging" / "app.ico"
FONT_CANDIDATES = (
    Path(r"C:\Windows\Fonts\msjhbd.ttc"),
    Path(r"C:\Windows\Fonts\msjh.ttc"),
    Path(r"C:\Windows\Fonts\kaiu.ttf"),
)


def _font_path() -> Path:
    """選擇 Windows 一定能顯示「字」的繁體中文字型。"""
    for path in FONT_CANDIDATES:
        if path.is_file():
            return path
    raise FileNotFoundError("找不到可建立圖示的 Windows 中文字型。")


def _draw_icon(size: int, font_path: Path) -> Image.Image:
    """依指定尺寸繪製一張含圓角底色與中文字的 RGBA 圖片。"""
    image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    radius = max(2, round(size * 0.18))
    inset = max(1, round(size * 0.04))
    draw.rounded_rectangle(
        (inset, inset, size - inset - 1, size - inset - 1),
        radius=radius,
        fill="#141720",
    )

    font = ImageFont.truetype(str(font_path), max(8, round(size * 0.62)))
    box = draw.textbbox((0, 0), "字", font=font)
    width = box[2] - box[0]
    height = box[3] - box[1]
    x = (size - width) / 2 - box[0]
    y = (size - height) / 2 - box[1] - size * 0.025
    draw.text((x, y), "字", font=font, fill="#C7FF3E")
    return image


def main() -> None:
    """輸出包含常用 Windows 圖示尺寸的單一 ICO 檔。"""
    font_path = _font_path()
    sizes = (16, 24, 32, 48, 64, 128, 256)
    images = [_draw_icon(size, font_path) for size in sizes]
    images[-1].save(
        OUTPUT_PATH,
        format="ICO",
        append_images=images[:-1],
        sizes=[(size, size) for size in sizes],
    )
    print(f"已建立圖示：{OUTPUT_PATH}")


if __name__ == "__main__":
    main()
