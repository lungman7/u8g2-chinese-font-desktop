"""Windows 中文字型掃描與中繼資料解析。

本模組不靠瀏覽器，也不猜測字型名稱。它會讀取 Windows 與目前使用者的
字型登錄，再使用 fontTools 檢查每個 TTF／OTF／TTC 字型實際包含的 Unicode
字碼。只有確實包含 CJK 漢字的字型面（font face）才會出現在程式下拉選單。
"""

from __future__ import annotations

import os
import re
import winreg
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable

from fontTools.ttLib import TTCollection, TTFont, TTLibError


SUPPORTED_EXTENSIONS = {".ttf", ".otf", ".ttc"}
CJK_RANGES = (
    (0x3400, 0x4DBF),  # CJK Extension A
    (0x4E00, 0x9FFF),  # CJK Unified Ideographs
    (0xF900, 0xFAFF),  # CJK Compatibility Ideographs
)
COMMON_CJK_CODEPOINTS = {ord(char) for char in "中文國字體龍臺灣"}
CHINESE_WINDOWS_LANG_IDS = {
    0x0004,  # Chinese neutral
    0x0404,  # Traditional Chinese (Taiwan)
    0x0804,  # Simplified Chinese (PRC)
    0x0C04,  # Traditional Chinese (Hong Kong)
    0x1004,  # Simplified Chinese (Singapore)
    0x1404,  # Traditional Chinese (Macao)
}
CHINESE_NAME_HINTS = (
    "tc",
    "sc",
    "hk",
    "traditional chinese",
    "simplified chinese",
    "cjk tc",
    "cjk sc",
    "cjk hk",
    "jhenghei",
    "yahei",
    "mingliu",
    "simsun",
    "simhei",
    "simkai",
    "kaiti",
    "fangsong",
    "dfkai",
    "pmingliu",
    "biau",
    "lisu",
    "youyuan",
    "fzshu",
    "fzyao",
    "han sans",
    "han serif",
)


@dataclass(frozen=True, slots=True)
class FontRecord:
    """下拉選單中的一個可選字型面。

    TTC 集合檔可能同時包含 Regular、Bold 等多個字型面，因此除了檔案路徑，
    還要記錄 ``face_index``，才能讓 Pillow 讀取使用者真正選到的樣式。
    """

    display_name: str
    family: str
    style: str
    path: Path
    face_index: int = 0

    @property
    def key(self) -> str:
        """提供穩定且唯一的內部識別字串。"""
        return f"{str(self.path.resolve()).casefold()}#{self.face_index}"

    @property
    def combo_text(self) -> str:
        """組成顯示在下拉選單中的文字。"""
        style = f" — {self.style}" if self.style and self.style not in self.display_name else ""
        return f"{self.display_name}{style}"


def _font_directories() -> tuple[Path, ...]:
    """傳回 Windows 系統與目前使用者的標準字型資料夾。"""
    windows_dir = Path(os.environ.get("WINDIR", r"C:\Windows"))
    local_app_data = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData/Local"))
    return (
        windows_dir / "Fonts",
        local_app_data / "Microsoft" / "Windows" / "Fonts",
    )


def _registry_font_paths() -> set[Path]:
    """從系統與使用者登錄取得已安裝字型檔案位置。

    登錄值可能是檔名、絕對路徑，甚至包含多個以 ``&`` 分隔的檔名；
    本函式會逐一解析，並只保留確實存在的支援格式。
    """

    registry_locations = (
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Fonts"),
        (winreg.HKEY_CURRENT_USER, r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Fonts"),
    )
    directories = _font_directories()
    results: set[Path] = set()

    for hive, subkey in registry_locations:
        try:
            with winreg.OpenKey(hive, subkey) as key:
                index = 0
                while True:
                    try:
                        _name, raw_value, _kind = winreg.EnumValue(key, index)
                    except OSError:
                        break
                    index += 1
                    if not isinstance(raw_value, str):
                        continue

                    for raw_part in raw_value.split("&"):
                        part = os.path.expandvars(raw_part.strip().strip('"'))
                        if not part:
                            continue
                        candidate = Path(part)
                        candidates = (candidate,) if candidate.is_absolute() else tuple(
                            directory / candidate for directory in directories
                        )
                        for resolved in candidates:
                            if resolved.suffix.casefold() in SUPPORTED_EXTENSIONS and resolved.is_file():
                                results.add(resolved)
                                break
        except OSError:
            # 某些受管制的 Windows 帳號可能無法讀取其中一個登錄位置；
            # 仍可由另一個登錄位置與資料夾掃描取得字型。
            continue

    return results


def installed_font_files() -> list[Path]:
    """合併登錄與標準字型資料夾，傳回所有可讀取的字型檔。"""
    files = _registry_font_paths()
    for directory in _font_directories():
        if not directory.is_dir():
            continue
        for path in directory.iterdir():
            if path.is_file() and path.suffix.casefold() in SUPPORTED_EXTENSIONS:
                files.add(path)
    return sorted(files, key=lambda path: str(path).casefold())


def _debug_name(font: TTFont, name_id: int) -> str:
    """讀取 OpenType name table，優先採用可解碼的完整名稱。"""
    name_table = font.get("name")
    if name_table is None:
        return ""
    value = name_table.getDebugName(name_id)
    return value.strip() if value else ""


def _contains_chinese(font: TTFont) -> bool:
    """判斷字型的 cmap 是否真的含有漢字，而不是只看檔名猜測。"""
    try:
        cmap = font.getBestCmap() or {}
    except (AssertionError, KeyError, TTLibError):
        # Windows 可能保留舊式或結構不完整的字型；fontTools 對這類 cmap
        # 會拋出解析錯誤。它們無法安全產生字模，因此不放入選單。
        return False
    if COMMON_CJK_CODEPOINTS.intersection(cmap):
        return True
    # 特殊字型可能只收錄少量罕見漢字，因此仍檢查完整 CJK 區段。
    return any(start <= codepoint <= end for codepoint in cmap for start, end in CJK_RANGES)


def _has_chinese_identity(font: TTFont, family: str, full_name: str) -> bool:
    """排除僅「碰巧含漢字」的日文、韓文字型。

    CJK 共用漢字使日文字型與韓文字型也可能含「中文」等字碼，所以不能只看
    cmap。本函式再檢查 OpenType 中文語系名稱，並支援 Noto TC／Source Han
    等只在英文名稱標示地區的常見中文字型系列。
    """
    name_table = font.get("name")
    if name_table is not None and any(
        record.platformID == 3 and record.langID in CHINESE_WINDOWS_LANG_IDS
        for record in name_table.names
    ):
        return True

    normalized = re.sub(r"[^a-z0-9]+", " ", f"{family} {full_name}".casefold()).strip()
    return any(re.search(rf"(^| ){re.escape(hint)}($| )", normalized) for hint in CHINESE_NAME_HINTS)


def _records_from_faces(path: Path, faces: Iterable[TTFont]) -> list[FontRecord]:
    """把一個字型檔中的所有中文字型面轉成 ``FontRecord``。"""
    records: list[FontRecord] = []
    for face_index, font in enumerate(faces):
        if not _contains_chinese(font):
            continue
        family = _debug_name(font, 1) or path.stem
        style = _debug_name(font, 2) or "Regular"
        full_name = _debug_name(font, 4) or f"{family} {style}".strip()
        if not _has_chinese_identity(font, family, full_name):
            continue
        records.append(
            FontRecord(
                display_name=full_name,
                family=family,
                style=style,
                path=path,
                face_index=face_index,
            )
        )
    return records


def inspect_font_file(path: Path) -> list[FontRecord]:
    """解析單一 TTF／OTF／TTC，損壞或不支援的字型會安全略過。"""
    try:
        if path.suffix.casefold() == ".ttc":
            collection = TTCollection(path, lazy=True)
            try:
                return _records_from_faces(path, collection.fonts)
            finally:
                collection.close()

        font = TTFont(path, lazy=True)
        try:
            return _records_from_faces(path, (font,))
        finally:
            font.close()
    except (OSError, TTLibError, AssertionError, KeyError):
        return []


def scan_chinese_fonts(
    progress_callback: Callable[[int, int, Path], None] | None = None,
) -> list[FontRecord]:
    """完整掃描 Windows 字型，並以回呼回報進度供 GUI 顯示。

    掃描會在 GUI 的背景執行緒執行，避免解析數百個字型時畫面凍結。
    """
    files = installed_font_files()
    by_key: dict[str, FontRecord] = {}
    total = len(files)

    for position, path in enumerate(files, start=1):
        if progress_callback:
            progress_callback(position, total, path)
        for record in inspect_font_file(path):
            by_key.setdefault(record.key, record)

    return sorted(
        by_key.values(),
        key=lambda record: (
            record.display_name.casefold(),
            record.style.casefold(),
            str(record.path).casefold(),
            record.face_index,
        ),
    )


def supported_codepoints(record: FontRecord) -> set[int]:
    """讀取選定字型面的 Unicode cmap，供產生前檢查缺字。"""
    try:
        if record.path.suffix.casefold() == ".ttc":
            collection = TTCollection(record.path, lazy=True)
            try:
                font = collection.fonts[record.face_index]
                return set((font.getBestCmap() or {}).keys())
            finally:
                collection.close()
        font = TTFont(record.path, lazy=True)
        try:
            return set((font.getBestCmap() or {}).keys())
        finally:
            font.close()
    except (OSError, TTLibError, IndexError, AssertionError, KeyError):
        return set()
