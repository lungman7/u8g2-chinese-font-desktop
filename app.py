"""Windows 本機 U8g2 中文字型庫產生器。

這是程式入口與 Tkinter 圖形介面。介面功能對應原網頁版本，但所有資料都在
本機處理：掃描 Windows 字型、OLED 128×64 預覽、BDF 與 U8g2 標頭檔產生，
不需要瀏覽器權限，也不會把字型或文字傳送到網路。
"""

from __future__ import annotations

import queue
import re
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from tkinter.scrolledtext import ScrolledText

from PIL import Image, ImageTk

from font_generator import (
    ALLOWED_SIZES,
    GlyphRenderer,
    generate_header,
    render_oled_preview,
    unique_characters,
)
from font_scanner import FontRecord, scan_chinese_fonts


APP_TITLE = "字鑄所｜Windows 本機 U8g2 中文字型工具"
BACKGROUND = "#F3F0E8"
PANEL = "#FCFAF4"
INK = "#141720"
MINT = "#D8FFEE"
PURPLE = "#7857FF"
ACID = "#C7FF3E"
MUTED = "#696B70"
OLED_OFF = (5, 9, 13)
OLED_ON = (176, 255, 238)
# 128×64 OLED 只放大一倍：每個實體像素以 2×2 畫面像素呈現，
# 最終預覽為 256×128，保持原始面板精確的 2:1 寬高比。
OLED_PREVIEW_SCALE = 2


class FontToolApp(tk.Tk):
    """主視窗：管理字型掃描、控制項、預覽與檔案產生。"""

    def __init__(self) -> None:
        super().__init__()
        self.title(APP_TITLE)
        self.geometry("1180x760")
        self.minsize(960, 620)
        self.configure(bg=BACKGROUND)

        self.all_fonts: list[FontRecord] = []
        self.filtered_fonts: list[FontRecord] = []
        self.selected_record: FontRecord | None = None
        self.renderer: GlyphRenderer | None = None
        self.preview_photo: ImageTk.PhotoImage | None = None
        self.scan_queue: queue.Queue[tuple[str, object]] = queue.Queue()
        self.preview_after_id: str | None = None
        self.last_header_name = "u8g2_chinese_24.h"

        self._configure_styles()
        self._build_interface()
        self._bind_events()
        self.after(120, self._poll_scan_queue)
        self.start_font_scan()

    def _configure_styles(self) -> None:
        """設定 ttk 元件的全域色彩與字體，維持與原網頁相近的視覺語言。"""
        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure("TFrame", background=BACKGROUND)
        style.configure("Panel.TFrame", background=PANEL)
        style.configure("Guide.TFrame", background=MINT)
        style.configure(
            "TLabel",
            background=BACKGROUND,
            foreground=INK,
            font=("Microsoft JhengHei UI", 10),
        )
        style.configure(
            "Field.TLabel",
            background=PANEL,
            foreground=INK,
            font=("Microsoft JhengHei UI", 10, "bold"),
        )
        style.configure(
            "Hint.TLabel",
            background=PANEL,
            foreground=MUTED,
            font=("Microsoft JhengHei UI", 9),
        )
        style.configure(
            "Guide.TLabel",
            background=MINT,
            foreground=INK,
            font=("Microsoft JhengHei UI", 10),
        )
        style.configure(
            "Primary.TButton",
            background=PURPLE,
            foreground="white",
            padding=(18, 12),
            font=("Microsoft JhengHei UI", 11, "bold"),
        )
        style.map("Primary.TButton", background=[("active", "#6546E8"), ("disabled", "#AAA2C6")])
        style.configure(
            "Accent.TButton",
            background=INK,
            foreground=ACID,
            padding=(12, 8),
            font=("Microsoft JhengHei UI", 9, "bold"),
        )
        style.map("Accent.TButton", background=[("active", "#303541")])

    def _build_interface(self) -> None:
        """建立標題列、左側設定區與右側 Arduino 說明區。"""
        header = tk.Frame(self, bg=INK, height=70)
        header.pack(fill="x")
        header.pack_propagate(False)
        tk.Label(
            header,
            text="字",
            bg=INK,
            fg=ACID,
            font=("Microsoft JhengHei UI", 25, "bold"),
        ).pack(side="left", padx=(26, 12), pady=12)
        tk.Label(
            header,
            text="字鑄所  /  WINDOWS U8G2 FONT FOUNDRY",
            bg=INK,
            fg="white",
            font=("Microsoft JhengHei UI", 15, "bold"),
        ).pack(side="left")
        tk.Label(
            header,
            text="全程本機處理",
            bg=INK,
            fg=ACID,
            font=("Microsoft JhengHei UI", 10, "bold"),
        ).pack(side="right", padx=28)

        main = tk.PanedWindow(
            self,
            orient="horizontal",
            sashwidth=6,
            bg=INK,
            bd=0,
            relief="flat",
        )
        main.pack(fill="both", expand=True, padx=22, pady=22)
        # 左欄分成「可捲動設定內容」與「固定底部動作區」；即使螢幕較矮，
        # 產生按鈕仍會固定顯示，不會被推到視窗外。
        self.control_shell = tk.Frame(main, bg=PANEL)
        self.control_footer = tk.Frame(self.control_shell, bg=PANEL)
        self.control_footer.pack(side="bottom", fill="x", padx=20, pady=(10, 18))
        control_body = tk.Frame(self.control_shell, bg=PANEL)
        control_body.pack(side="top", fill="both", expand=True)
        self.control_canvas = tk.Canvas(
            control_body,
            bg=PANEL,
            highlightthickness=0,
            bd=0,
        )
        control_scrollbar = ttk.Scrollbar(
            control_body,
            orient="vertical",
            command=self.control_canvas.yview,
        )
        self.control_canvas.configure(yscrollcommand=control_scrollbar.set)
        control_scrollbar.pack(side="right", fill="y")
        self.control_canvas.pack(side="left", fill="both", expand=True)
        self.control_panel = ttk.Frame(self.control_canvas, style="Panel.TFrame", padding=20)
        self.control_canvas_window = self.control_canvas.create_window(
            (0, 0),
            window=self.control_panel,
            anchor="nw",
        )
        self.control_panel.bind(
            "<Configure>",
            lambda _event: self.control_canvas.configure(
                scrollregion=self.control_canvas.bbox("all")
            ),
        )
        self.control_canvas.bind(
            "<Configure>",
            lambda event: self.control_canvas.itemconfigure(
                self.control_canvas_window,
                width=event.width,
            ),
        )
        self.guide_panel = ttk.Frame(main, style="Guide.TFrame", padding=24)
        main.add(self.control_shell, minsize=540, stretch="always")
        main.add(self.guide_panel, minsize=400, stretch="always")

        self._build_controls()
        self._build_control_footer()
        self._build_guide()

    def _section_heading(self, parent: tk.Widget, number: str, subtitle: str, title: str, bg: str) -> None:
        """建立與原網頁相同的編號式區段標題。"""
        row = tk.Frame(parent, bg=bg)
        row.pack(fill="x", pady=(0, 18))
        tk.Label(
            row,
            text=number,
            bg=INK,
            fg=ACID,
            width=3,
            height=1,
            font=("Consolas", 11, "bold"),
        ).pack(side="left", padx=(0, 12))
        labels = tk.Frame(row, bg=bg)
        labels.pack(side="left")
        tk.Label(labels, text=subtitle, bg=bg, fg=MUTED, font=("Microsoft JhengHei UI", 9)).pack(anchor="w")
        tk.Label(labels, text=title, bg=bg, fg=INK, font=("Microsoft JhengHei UI", 18, "bold")).pack(anchor="w")

    def _build_controls(self) -> None:
        """建立文字、字型、尺寸、變數與 OLED 預覽控制項。"""
        panel = self.control_panel
        self._section_heading(panel, "01", "設定字模", "選字、選型、選尺寸", PANEL)

        ttk.Label(panel, text="要收錄的文字", style="Field.TLabel").pack(anchor="w")
        self.text_input = ScrolledText(
            panel,
            height=4,
            wrap="word",
            font=("Microsoft JhengHei UI", 17),
            bg="white",
            fg=INK,
            insertbackground=INK,
            relief="solid",
            bd=1,
            padx=10,
            pady=8,
        )
        self.text_input.pack(fill="x", pady=(6, 2))
        self.text_input.insert("1.0", "溫度正常")
        self.char_count_label = ttk.Label(panel, text="4 / 256 個不同字元", style="Hint.TLabel")
        self.char_count_label.pack(anchor="e")

        font_header = tk.Frame(panel, bg=PANEL)
        font_header.pack(fill="x", pady=(14, 6))
        ttk.Label(font_header, text="Windows 中文字型", style="Field.TLabel").pack(side="left")
        self.rescan_button = ttk.Button(
            font_header,
            text="重新掃描",
            style="Accent.TButton",
            command=self.start_font_scan,
        )
        self.rescan_button.pack(side="right")

        self.search_var = tk.StringVar()
        self.search_entry = ttk.Entry(panel, textvariable=self.search_var)
        self.search_entry.pack(fill="x", pady=(0, 6))
        self.search_entry.insert(0, "")
        self.font_combo = ttk.Combobox(panel, state="disabled", values=())
        self.font_combo.pack(fill="x")
        self.scan_status = ttk.Label(panel, text="正在準備掃描…", style="Hint.TLabel")
        self.scan_status.pack(anchor="w", pady=(5, 0))

        options = tk.Frame(panel, bg=PANEL)
        options.pack(fill="x", pady=(14, 0))
        size_box = tk.Frame(options, bg=PANEL)
        size_box.pack(side="left", fill="x", expand=True, padx=(0, 8))
        ttk.Label(size_box, text="字模尺寸", style="Field.TLabel").pack(anchor="w")
        self.size_var = tk.StringVar(value="24")
        self.size_combo = ttk.Combobox(
            size_box,
            textvariable=self.size_var,
            state="readonly",
            values=("16", "24", "32", "48"),
        )
        self.size_combo.pack(fill="x", pady=(6, 0))

        variable_box = tk.Frame(options, bg=PANEL)
        variable_box.pack(side="left", fill="x", expand=True, padx=(8, 0))
        ttk.Label(variable_box, text="C/C++ 字型變數名稱", style="Field.TLabel").pack(anchor="w")
        self.variable_var = tk.StringVar(value="u8g2_font_zh_custom_24")
        ttk.Entry(variable_box, textvariable=self.variable_var).pack(fill="x", pady=(6, 0))

        # 標題列與 256×128 預覽外框同為 258 像素寬（含 1 px 邊框），
        # 不再橫跨整個設定欄。
        preview_block = tk.Frame(panel, bg=PANEL)
        preview_block.pack(anchor="center", pady=(16, 0))
        preview_header = tk.Frame(preview_block, bg=INK, width=258, height=30)
        preview_header.pack()
        preview_header.pack_propagate(False)
        tk.Label(
            preview_header,
            text="OLED 128 × 64 模擬",
            bg=INK,
            fg="white",
            font=("Microsoft JhengHei UI", 9, "bold"),
        ).pack(side="left", padx=8, pady=6)
        self.preview_meta = tk.Label(
            preview_header,
            text="24 × 24",
            bg=INK,
            fg=ACID,
            font=("Microsoft JhengHei UI", 8),
        )
        self.preview_meta.pack(side="right", padx=8)

        self.preview_label = tk.Label(preview_block, bg="#05090D", bd=1, relief="solid")
        # 不讓 Label 隨視窗撐大；它的外框就等於 256×128 模擬面板本身。
        self.preview_label.pack()
        self._show_blank_preview("正在掃描中文字型…")

    def _build_control_footer(self) -> None:
        """建立永遠可見的產生按鈕與狀態列。"""
        panel = self.control_footer
        self.generate_button = ttk.Button(
            panel,
            text="產生並儲存 .h 字型庫",
            style="Primary.TButton",
            command=self.generate_font_file,
            state="disabled",
        )
        self.generate_button.pack(fill="x")
        self.status_label = ttk.Label(panel, text="所有處理均在這台電腦完成。", style="Hint.TLabel")
        self.status_label.pack(anchor="w", pady=(8, 0))

    def _build_guide(self) -> None:
        """建立 Arduino 引用步驟與可複製範例程式。"""
        panel = self.guide_panel
        self._section_heading(panel, "02", "接上 Arduino", "三步驟開始顯示", MINT)

        steps = (
            ("1  安裝函式庫", "Arduino IDE → 函式庫管理員，搜尋並安裝 U8g2。"),
            ("2  放入字型檔", "把下載的 .h 放到 Arduino .ino 同一個資料夾。"),
            ("3  Include 並顯示", "程式請存成 UTF-8，顯示文字必須已收錄在字型庫。"),
        )
        for title, description in steps:
            ttk.Label(panel, text=title, style="Guide.TLabel", font=("Microsoft JhengHei UI", 11, "bold")).pack(
                anchor="w", pady=(7, 0)
            )
            ttk.Label(panel, text=description, style="Guide.TLabel", wraplength=420).pack(anchor="w", pady=(2, 5))

        code_header = tk.Frame(panel, bg=INK)
        code_header.pack(fill="x", pady=(18, 0))
        tk.Label(
            code_header,
            text="OLED_Chinese.ino",
            bg=INK,
            fg="#A8ADB8",
            font=("Consolas", 9),
        ).pack(side="left", padx=10, pady=8)
        ttk.Button(
            code_header,
            text="複製程式",
            style="Accent.TButton",
            command=self.copy_arduino_code,
        ).pack(side="right", padx=4, pady=3)

        self.code_text = ScrolledText(
            panel,
            height=20,
            wrap="none",
            font=("Consolas", 9),
            bg=INK,
            fg="#E9F7EE",
            insertbackground="white",
            relief="flat",
            padx=12,
            pady=10,
        )
        self.code_text.pack(fill="both", expand=True)
        self._update_arduino_code()
        self.code_text.configure(state="disabled")

        ttk.Label(
            panel,
            text="記憶體提醒：48×48 字模會明顯增加 Flash 用量，請只收錄程式真正需要的字。",
            style="Guide.TLabel",
            wraplength=430,
        ).pack(anchor="w", pady=(14, 0))

    def _bind_events(self) -> None:
        """綁定輸入變更事件，採用短暫延遲避免每次按鍵都重畫。"""
        self.text_input.bind("<<Modified>>", self._on_text_modified)
        self.font_combo.bind("<<ComboboxSelected>>", self._on_font_selected)
        self.size_combo.bind("<<ComboboxSelected>>", self._on_size_changed)
        self.search_var.trace_add("write", lambda *_args: self._filter_fonts())
        self.variable_var.trace_add("write", lambda *_args: self._update_arduino_code())

    def start_font_scan(self) -> None:
        """啟動背景掃描；掃描期間停用下拉選單與產生按鈕。"""
        self.rescan_button.configure(state="disabled")
        self.font_combo.configure(state="disabled", values=())
        self.generate_button.configure(state="disabled")
        self.all_fonts = []
        self.filtered_fonts = []
        self.selected_record = None
        self.renderer = None
        self.scan_status.configure(text="正在讀取 Windows 字型登錄與 C:\\Windows\\Fonts…")

        def progress(position: int, total: int, path: Path) -> None:
            self.scan_queue.put(("progress", (position, total, path.name)))

        def worker() -> None:
            try:
                fonts = scan_chinese_fonts(progress)
                self.scan_queue.put(("done", fonts))
            except Exception as error:  # noqa: BLE001 - GUI 必須把背景錯誤帶回主執行緒
                self.scan_queue.put(("error", error))

        threading.Thread(target=worker, name="font-scan", daemon=True).start()

    def _poll_scan_queue(self) -> None:
        """在 Tk 主執行緒安全接收背景掃描結果。"""
        try:
            while True:
                kind, payload = self.scan_queue.get_nowait()
                if kind == "progress":
                    position, total, filename = payload  # type: ignore[misc]
                    self.scan_status.configure(text=f"掃描 {position}/{total}：{filename}")
                elif kind == "done":
                    self.all_fonts = payload  # type: ignore[assignment]
                    self.rescan_button.configure(state="normal")
                    self._filter_fonts()
                    self.scan_status.configure(
                        text=f"已找到 {len(self.all_fonts)} 個真正含中文字形的字型樣式。"
                    )
                    if self.filtered_fonts:
                        self.font_combo.current(0)
                        self._on_font_selected()
                elif kind == "error":
                    self.rescan_button.configure(state="normal")
                    self.scan_status.configure(text="字型掃描失敗。")
                    messagebox.showerror("掃描失敗", str(payload), parent=self)
        except queue.Empty:
            pass
        self.after(120, self._poll_scan_queue)

    def _filter_fonts(self) -> None:
        """依名稱、家族、樣式或檔名篩選下拉選單。"""
        keyword = self.search_var.get().strip().casefold()
        if keyword:
            self.filtered_fonts = [
                record
                for record in self.all_fonts
                if keyword
                in f"{record.display_name} {record.family} {record.style} {record.path.name}".casefold()
            ]
        else:
            self.filtered_fonts = list(self.all_fonts)

        values = [record.combo_text for record in self.filtered_fonts]
        state = "readonly" if values else "disabled"
        self.font_combo.configure(state=state, values=values)
        if values:
            self.font_combo.current(0)
            self._on_font_selected()

    def _on_font_selected(self, _event: tk.Event | None = None) -> None:
        """載入下拉選單所選字型，建立 renderer 並更新 OLED。"""
        index = self.font_combo.current()
        if not 0 <= index < len(self.filtered_fonts):
            return
        self.selected_record = self.filtered_fonts[index]
        self._rebuild_renderer()
        self.generate_button.configure(state="normal")
        self.status_label.configure(
            text=f"已選：{self.selected_record.combo_text}｜{self.selected_record.path.name}"
        )
        self.schedule_preview()

    def _on_size_changed(self, _event: tk.Event | None = None) -> None:
        """尺寸變更時同步更新變數尾碼、renderer 與 Arduino 範例。"""
        size = self.size_var.get()
        current = self.variable_var.get()
        self.variable_var.set(re.sub(r"_(16|24|32|48)$", f"_{size}", current))
        self.last_header_name = f"u8g2_chinese_{size}.h"
        self._rebuild_renderer()
        self.schedule_preview()

    def _rebuild_renderer(self) -> None:
        """依目前字型與尺寸重建點陣化器；未選字型時保持空值。"""
        if self.selected_record is None:
            self.renderer = None
            return
        self.renderer = GlyphRenderer(self.selected_record, int(self.size_var.get()))

    def _on_text_modified(self, _event: tk.Event) -> None:
        """處理 ScrolledText 的 modified 旗標並排程預覽。"""
        if self.text_input.edit_modified():
            self.text_input.edit_modified(False)
            characters = unique_characters(self.text_input.get("1.0", "end-1c"))
            self.char_count_label.configure(text=f"{len(characters)} / 256 個不同字元")
            self.schedule_preview()
            self._update_arduino_code()

    def schedule_preview(self) -> None:
        """合併短時間內的多次輸入，只執行最後一次預覽重畫。"""
        if self.preview_after_id:
            self.after_cancel(self.preview_after_id)
        self.preview_after_id = self.after(180, self.update_preview)

    def _show_blank_preview(self, message: str) -> None:
        """沒有可畫內容時仍顯示 128×64 黑色 OLED 面板與狀態文字。"""
        image = Image.new("RGB", (128, 64), OLED_OFF)
        scaled = image.resize(
            (128 * OLED_PREVIEW_SCALE, 64 * OLED_PREVIEW_SCALE),
            Image.Resampling.NEAREST,
        )
        self.preview_photo = ImageTk.PhotoImage(scaled)
        self.preview_label.configure(image=self.preview_photo, text=message, fg="white", compound="center")

    def update_preview(self) -> None:
        """以實際 128×64 像素內容更新畫面，亮點使用 OLED 青綠色。"""
        self.preview_after_id = None
        if self.renderer is None or self.selected_record is None:
            self._show_blank_preview("請先選擇中文字型")
            return

        text = self.text_input.get("1.0", "end-1c")
        monochrome = render_oled_preview(text, self.renderer)
        colored = Image.new("RGB", monochrome.size, OLED_OFF)
        colored.paste(OLED_ON, mask=monochrome.convert("L"))
        scaled = colored.resize(
            (128 * OLED_PREVIEW_SCALE, 64 * OLED_PREVIEW_SCALE),
            Image.Resampling.NEAREST,
        )
        self.preview_photo = ImageTk.PhotoImage(scaled)
        self.preview_label.configure(image=self.preview_photo, text="")
        self.preview_meta.configure(
            text=f"{self.size_var.get()} × {self.size_var.get()}"
        )

    def _arduino_code(self) -> str:
        """依目前檔名、變數與文字產生可直接複製的 Arduino 程式。"""
        variable = self.variable_var.get().strip() or "u8g2_font_zh_custom"
        display_text = self.text_input.get("1.0", "end-1c").replace("\n", "")[:12] or "中文字"
        display_text = display_text.replace("\\", "\\\\").replace('"', '\\"')
        return f"""#include <Arduino.h>
#include <U8g2lib.h>
#include "{self.last_header_name}"

// 請依 OLED 型號修改建構式
U8G2_SSD1306_128X64_NONAME_F_HW_I2C u8g2(
  U8G2_R0, U8X8_PIN_NONE
);

void setup() {{
  u8g2.begin();
  u8g2.enableUTF8Print();
}}

void loop() {{
  u8g2.clearBuffer();
  u8g2.setFont({variable});
  u8g2.setFontPosTop();
  u8g2.drawUTF8(0, 0, "{display_text}");
  u8g2.sendBuffer();
  delay(1000);
}}"""

    def _update_arduino_code(self) -> None:
        """刷新右側唯讀程式碼區。"""
        if not hasattr(self, "code_text"):
            return
        self.code_text.configure(state="normal")
        self.code_text.delete("1.0", "end")
        self.code_text.insert("1.0", self._arduino_code())
        self.code_text.configure(state="disabled")

    def copy_arduino_code(self) -> None:
        """將範例放入 Windows 剪貼簿。"""
        self.clipboard_clear()
        self.clipboard_append(self._arduino_code())
        self.status_label.configure(text="Arduino 範例已複製到剪貼簿。")

    def generate_font_file(self) -> None:
        """顯示儲存對話框、建立 U8g2 標頭檔並回報結果。"""
        if self.selected_record is None:
            messagebox.showwarning("尚未選擇字型", "請先從下拉選單選擇中文字型。", parent=self)
            return

        size = int(self.size_var.get())
        suggested = f"u8g2_chinese_{size}.h"
        filename = filedialog.asksaveasfilename(
            parent=self,
            title="儲存 Arduino U8g2 字型庫",
            defaultextension=".h",
            initialfile=suggested,
            filetypes=(("C/C++ 標頭檔", "*.h"), ("所有檔案", "*.*")),
        )
        if not filename:
            return

        self.generate_button.configure(state="disabled", text="正在產生字型庫…")
        self.update_idletasks()
        try:
            result = generate_header(
                text=self.text_input.get("1.0", "end-1c"),
                record=self.selected_record,
                size=size,
                variable=self.variable_var.get().strip(),
                output_path=Path(filename),
            )
            self.last_header_name = result.output_path.name
            self._update_arduino_code()
            self.status_label.configure(
                text=f"完成：{result.glyph_count} 個字元，{result.byte_count:,} bytes。"
            )
            messagebox.showinfo(
                "字型庫建立完成",
                f"已建立：\n{result.output_path}\n\n"
                f"收錄 {result.glyph_count} 個不同字元，檔案大小 {result.byte_count:,} bytes。",
                parent=self,
            )
        except Exception as error:  # noqa: BLE001 - GUI 要把任何轉換錯誤顯示給使用者
            messagebox.showerror("無法建立字型庫", str(error), parent=self)
            self.status_label.configure(text=f"建立失敗：{error}")
        finally:
            self.generate_button.configure(state="normal", text="產生並儲存 .h 字型庫")


def main() -> None:
    """建立並啟動 Tkinter 事件迴圈。"""
    app = FontToolApp()
    app.mainloop()


if __name__ == "__main__":
    main()
