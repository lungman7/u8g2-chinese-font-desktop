"""Windows 中文字型掃描與中繼資料解析。

本模組不靠瀏覽器，也不猜測字型名稱。它會讀取 Windows 與目前使用者的
字型登錄，再使用 fontTools 檢查每個 TTF／OTF／TTC 字型實際包含的 Unicode
字碼。只有確實包含 CJK 漢字的字型面（font face）才會出現在程式下拉選單。
"""

from __future__ import annotations

import os
import re
import winreg
import ctypes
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

# 部分 Windows 內建字型只在 name table 提供英文名稱；這裡補上官方常用的
# 中文名稱，確保下拉選單不會因字型檔中缺少中文名稱而退回英文顯示。
CHINESE_FAMILY_FALLBACKS = {
    "dfkai-sb": "標楷體",
    "fzshuti": "方正舒體",
    "fzyaoti": "方正姚體",
    "lisu": "隸書",
    "microsoft jhenghei": "微軟正黑體",
    "microsoft jhenghei ui": "微軟正黑體 UI",
    "microsoft yahei": "微軟雅黑體",
    "microsoft yahei ui": "微軟雅黑體 UI",
    "mingliu": "細明體",
    "mingliu_hkscs": "細明體 HKSCS",
    "mingliu_mscs": "細明體 MSCS",
    "noto sans hk": "香港 Noto 黑體",
    "noto sans tc": "繁體中文 Noto 黑體",
    "noto serif hk": "香港 Noto 明體",
    "noto serif tc": "繁體中文 Noto 明體",
    "notosanshk": "香港 Noto 黑體",
    "notosanstc": "繁體中文 Noto 黑體",
    "notoserifhk": "香港 Noto 明體",
    "notoseriftc": "繁體中文 Noto 明體",
    "nsimsun": "新宋體",
    "pmingliu": "新細明體",
    "simsun": "宋體",
    "stcaiyun": "華文彩雲",
    "stfangsong": "華文仿宋",
    "sthupo": "華文琥珀",
    "stkaiti": "華文楷體",
    "stliti": "華文隸書",
    "stsong": "華文宋體",
    "stxihei": "華文細黑",
    "stxingkai": "華文行楷",
    "stxinwei": "華文新魏",
    "stzhongsong": "華文中宋",
    "youyuan": "幼圓",
}

CHINESE_STYLE_NAMES = {
    "regular": "一般",
    "normal": "一般",
    "bold": "粗體",
    "semibold": "半粗體",
    "demibold": "半粗體",
    "medium": "中等",
    "light": "細體",
    "extralight": "特細體",
    "thin": "極細體",
    "black": "特粗體",
    "heavy": "特粗體",
    "italic": "斜體",
    "oblique": "斜體",
}

REGISTRY_FONT_TYPE_SUFFIX = re.compile(
    r"\s+\((?:TrueType|OpenType|All Res)\)\s*$",
    flags=re.IGNORECASE,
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


def _traditional_chinese(text: str) -> str:
    """使用 Windows 內建語系 API 將簡體字轉成繁體字。

    這不需要額外安裝轉換套件；若個別舊版 Windows 無法轉換，則保留原字串，
    避免字型掃描因名稱轉換失敗而中斷。
    """
    if not text:
        return text
    try:
        # LCMAP_TRADITIONAL_CHINESE：把簡體中文字轉成繁體中文字。
        buffer = ctypes.create_unicode_buffer(max(2, len(text) * 2 + 1))
        length = ctypes.windll.kernel32.LCMapStringW(
            0x0404,  # zh-TW
            0x04000000,
            text,
            len(text),
            buffer,
            len(buffer),
        )
        converted = buffer.value if length else text
        # Windows 對少數字型名稱採「字形相容」而保留簡體常用字，
        # 再補正容易出現在字型名稱中的用字。
        return converted.translate(str.maketrans({"云": "雲"}))
    except (AttributeError, OSError, ValueError):
        return text


def _contains_cjk_text(text: str) -> bool:
    """判斷名稱中是否至少含有一個 CJK 漢字。"""
    return any(
        start <= ord(character) <= end
        for character in text
        for start, end in CJK_RANGES
    )


def _registry_display_names(value_name: str) -> tuple[str, ...]:
    """解析 Windows Fonts 視窗所使用的登錄顯示名稱。

    TTC 字型集合常以「字型甲 & 字型乙 (TrueType)」登錄，因此會拆成多個
    名稱，稍後依 font face 順序配對。
    """
    cleaned = REGISTRY_FONT_TYPE_SUFFIX.sub("", value_name).strip()
    names = tuple(
        _traditional_chinese(part.strip())
        for part in re.split(r"\s*&\s*", cleaned)
        if part.strip()
    )
    return names


def _registry_font_entries() -> dict[Path, tuple[str, ...]]:
    """從系統與使用者登錄取得字型路徑及 Windows Fonts 顯示名稱。

    登錄值可能是檔名、絕對路徑，甚至包含多個以 ``&`` 分隔的檔名；
    本函式會逐一解析，並只保留確實存在的支援格式。保留顯示名稱是為了
    納入華康等舊字型：它們可正常顯示漢字，但 OpenType 語系標記不完整。
    """

    registry_locations = (
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Fonts"),
        (winreg.HKEY_CURRENT_USER, r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Fonts"),
    )
    directories = _font_directories()
    results: dict[Path, list[str]] = {}

    for hive, subkey in registry_locations:
        try:
            with winreg.OpenKey(hive, subkey) as key:
                index = 0
                while True:
                    try:
                        value_name, raw_value, _kind = winreg.EnumValue(key, index)
                    except OSError:
                        break
                    index += 1
                    if not isinstance(raw_value, str):
                        continue
                    display_names = _registry_display_names(value_name)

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
                                stored = results.setdefault(resolved, [])
                                for display_name in display_names:
                                    if display_name not in stored:
                                        stored.append(display_name)
                                break
        except OSError:
            # 某些受管制的 Windows 帳號可能無法讀取其中一個登錄位置；
            # 仍可由另一個登錄位置與資料夾掃描取得字型。
            continue

    return {path: tuple(names) for path, names in results.items()}


def _registry_font_paths() -> set[Path]:
    """保留原有介面，傳回所有已登錄且可讀取的字型路徑。"""
    return set(_registry_font_entries())


def installed_font_files(
    registry_entries: dict[Path, tuple[str, ...]] | None = None,
) -> list[Path]:
    """合併登錄與標準字型資料夾，傳回所有可讀取的字型檔。"""
    files = set(registry_entries if registry_entries is not None else _registry_font_paths())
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


def _localized_chinese_name(font: TTFont, *name_ids: int) -> str:
    """依台灣、香港、澳門、中國、新加坡順序取得 OpenType 中文名稱。

    OpenType 的同一個名稱可同時有多個語系版本；不能使用 ``getDebugName``，
    因為它通常會挑到英文。無法解碼的舊字型名稱會略過，再交由後備表處理。
    """
    name_table = font.get("name")
    if name_table is None:
        return ""
    language_order = (0x0404, 0x0C04, 0x1404, 0x0804, 0x1004, 0x0004)
    for name_id in name_ids:
        for language_id in language_order:
            for record in name_table.names:
                if record.nameID != name_id or record.langID != language_id:
                    continue
                try:
                    value = record.toUnicode().strip()
                except (UnicodeError, AttributeError):
                    continue
                # 有些字型雖標成中文語系，內容仍完全是英文；這種名稱不能
                # 滿足中文選單需求，因此繼續尋找或使用中文後備名稱。
                if value and any(
                    start <= ord(character) <= end
                    for character in value
                    for start, end in CJK_RANGES
                ):
                    return value
    return ""


def _fallback_chinese_family(family: str, full_name: str, path: Path) -> str:
    """把缺少中文中繼資料的常見中文字型對應為中文顯示名稱。"""
    candidates = (family, full_name, path.stem)
    normalized = [
        re.sub(r"[^a-z0-9_]+", " ", candidate.casefold()).strip()
        for candidate in candidates
    ]
    # 先比對較長名稱，避免「Microsoft JhengHei UI」被較短系列名稱截走。
    for key in sorted(CHINESE_FAMILY_FALLBACKS, key=len, reverse=True):
        pattern = rf"(^| ){re.escape(key)}($| )"
        if any(re.search(pattern, value) for value in normalized):
            return CHINESE_FAMILY_FALLBACKS[key]
    # 理論上只有極少數第三方字型會走到這裡；仍以中文標籤呈現，
    # 檔名保留在狀態列供使用者辨識實際來源。
    return "其他中文字型"


def _localized_style(font: TTFont, english_style: str) -> str:
    """取得中文樣式名稱；缺少中文資料時翻譯常見英文字重與斜體名稱。"""
    if english_style.casefold() not in {"regular", "normal"}:
        words = re.findall(r"[A-Za-z]+", english_style)
        translated = [CHINESE_STYLE_NAMES.get(word.casefold(), word) for word in words]
        return " ".join(dict.fromkeys(translated)).strip() or "一般"
    localized = _localized_chinese_name(font, 17, 2)
    if localized:
        return localized
    words = re.findall(r"[A-Za-z]+", english_style)
    translated = [CHINESE_STYLE_NAMES.get(word.casefold(), word) for word in words]
    result = " ".join(dict.fromkeys(translated)).strip()
    return result if result and result != english_style else CHINESE_STYLE_NAMES.get(
        english_style.casefold(), "一般"
    )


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


def _has_chinese_identity(
    font: TTFont,
    family: str,
    full_name: str,
    windows_names: tuple[str, ...] = (),
) -> bool:
    """排除僅「碰巧含漢字」的日文、韓文字型。

    CJK 共用漢字使日文字型與韓文字型也可能含「中文」等字碼，所以不能只看
    cmap。本函式再檢查 OpenType 中文語系名稱，並支援 Noto TC／Source Han
    等只在英文名稱標示地區的常見中文字型系列。
    """
    # Windows Fonts 資料夾以繁體中文名稱登錄的字型，視為明確的中文字型。
    # 仍須先通過 _contains_chinese，確保字型本身真的含有漢字字形。
    if any(_contains_cjk_text(name) for name in windows_names):
        return True

    name_table = font.get("name")
    if name_table is not None and any(
        record.platformID == 3 and record.langID in CHINESE_WINDOWS_LANG_IDS
        for record in name_table.names
    ):
        return True

    normalized = re.sub(r"[^a-z0-9]+", " ", f"{family} {full_name}".casefold()).strip()
    return any(re.search(rf"(^| ){re.escape(hint)}($| )", normalized) for hint in CHINESE_NAME_HINTS)


def _records_from_faces(
    path: Path,
    faces: Iterable[TTFont],
    windows_names: tuple[str, ...] = (),
) -> list[FontRecord]:
    """把一個字型檔中的所有中文字型面轉成 ``FontRecord``。"""
    records: list[FontRecord] = []
    for face_index, font in enumerate(faces):
        registered_as_chinese = any(_contains_cjk_text(name) for name in windows_names)
        # 華康等舊 TTC 的 cmap 結構可由 Windows/FreeType 正常使用，但不完全
        # 符合現代 OpenType 驗證規則；Windows 已用中文名稱登錄時不再誤刪。
        if not registered_as_chinese and not _contains_chinese(font):
            continue
        english_family = _debug_name(font, 1) or path.stem
        english_style = _debug_name(font, 2) or "Regular"
        english_full_name = _debug_name(font, 4) or f"{english_family} {english_style}".strip()
        if not _has_chinese_identity(font, english_family, english_full_name, windows_names):
            continue
        localized_family = _localized_chinese_name(font, 16, 1)
        raw_windows_display_name = (
            windows_names[face_index]
            if face_index < len(windows_names)
            else (windows_names[0] if windows_names else "")
        )
        windows_display_name = (
            raw_windows_display_name
            if _contains_cjk_text(raw_windows_display_name)
            else ""
        )
        display_name = (
            localized_family
            or windows_display_name
            or _fallback_chinese_family(english_family, english_full_name, path)
        )
        display_name = _traditional_chinese(display_name)
        style_source = english_style
        if english_style.casefold() in {"regular", "normal"}:
            weight_match = re.search(
                r"\b(ExtraLight|Light|Medium|SemiBold|DemiBold|Bold|Black|Heavy|Thin|Italic|Oblique)\b",
                f"{english_family} {english_full_name}",
                flags=re.IGNORECASE,
            )
            if weight_match:
                style_source = weight_match.group(1)
        records.append(
            FontRecord(
                display_name=display_name,
                # 英文 family 保留給搜尋與內部測試；使用者看到的是 display_name。
                family=english_family,
                style=_traditional_chinese(_localized_style(font, style_source)),
                path=path,
                face_index=face_index,
            )
        )
    return records


def inspect_font_file(
    path: Path,
    windows_names: tuple[str, ...] = (),
) -> list[FontRecord]:
    """解析單一 TTF／OTF／TTC，損壞或不支援的字型會安全略過。"""
    try:
        if path.suffix.casefold() == ".ttc":
            collection = TTCollection(path, lazy=True)
            try:
                return _records_from_faces(path, collection.fonts, windows_names)
            finally:
                collection.close()

        font = TTFont(path, lazy=True)
        try:
            return _records_from_faces(path, (font,), windows_names)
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
    registry_entries = _registry_font_entries()
    files = installed_font_files(registry_entries)
    by_key: dict[str, FontRecord] = {}
    total = len(files)

    for position, path in enumerate(files, start=1):
        if progress_callback:
            progress_callback(position, total, path)
        for record in inspect_font_file(path, registry_entries.get(path, ())):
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
