# Windows 本機 U8g2 中文字型庫產生器

這是一個完全在 Windows 本機運作的 Python 桌面程式。它會從系統與目前
使用者的字型登錄、`C:\Windows\Fonts` 及使用者字型資料夾讀取已安裝字型，
再以字型的 Unicode cmap 篩出真正含中文字形的字型。

## 主要功能

- 列出所有實際含 CJK 漢字的 TTF、OTF、TTC 字型面與樣式。
- 可依字型名稱、家族、樣式或檔名搜尋。
- 支援 16×16、24×24、32×32、48×48 固定字模。
- 以真正 128×64 像素模擬 OLED，僅放大一倍成 256×128 顯示，
  維持精確 2:1 比例，並自動換行、裁切超出畫面的內容。
- 只擷取輸入文字中的不同字元，不會建立整套龐大中文字庫。
- 使用 U8g2 官方 `bdfconv` 產生可直接 `#include` 的 `.h`。
- 動態顯示 Arduino `setFont()` 與 `drawUTF8()` 範例。
- 不需要遠端伺服器，不上傳字型、文字或任何個人資料。

## 安裝與桌面捷徑

以 PowerShell 執行：

```powershell
Set-ExecutionPolicy -Scope Process Bypass
.\setup_windows.ps1
```

安裝腳本會建立專案專用 `.venv`、安裝相依套件，並在桌面建立
`OLED U8g2 中文字型工具.lnk`。之後直接雙擊捷徑即可。

## 獨立執行版本

`release` 目錄可由 `packaging/build_release.ps1` 建立兩種不需安裝 Python 的
Windows x64 成品：

- `OLED_U8g2_Font_Tool_Portable_版本.zip`：解壓縮後直接執行，適合放在
  隨身碟或複製到其他 Windows 電腦。
- `OLED_U8g2_Font_Tool_Setup_版本.exe`：安裝精靈版本，會建立開始功能表
  捷徑，並可選擇建立桌面捷徑與正常解除安裝。

建置電腦需先在專案 `.venv` 安裝建置相依套件，並安裝 Inno Setup 6；一般
使用者的電腦不需要這些建置工具。執行以下指令即可同時產生兩種版本：

```powershell
.\.venv\Scripts\python -m pip install -r requirements-build.txt
powershell -ExecutionPolicy Bypass -File .\packaging\build_release.ps1
```

成品不包含任何使用者安裝的字型。程式會在每台電腦上重新讀取該電腦
Windows Fonts 清單，因此不同電腦顯示的中文字型數量可能不同。
`release\SHA256SUMS.txt` 可用來確認安裝版與可攜版在複製後沒有損壞。

## Arduino 使用

1. 在 Arduino IDE 函式庫管理員安裝 `U8g2`。
2. 把程式產生的 `.h` 放在 `.ino` 同一資料夾。
3. 在程式開頭 include：

```cpp
#include <U8g2lib.h>
#include "u8g2_chinese_24.h"
```

4. 設定字型並使用 UTF-8 顯示：

```cpp
u8g2.setFont(u8g2_font_zh_custom_24);
u8g2.setFontPosTop();
u8g2.drawUTF8(0, 0, "溫度正常");
```

只有建立字型庫時輸入過的字元能顯示。程式碼與 `.ino` 請使用 UTF-8 編碼。

## 程式架構

- `app.py`：Tkinter 視窗、操作流程、128×64 OLED 預覽與 Arduino 教學。
- `font_scanner.py`：Windows 登錄、字型資料夾、TTC 字型面及 CJK cmap 掃描。
- `font_generator.py`：固定字格點陣化、BDF、bdfconv 與 `.h` 產生。
- `tools/bdfconv.exe`：從 U8g2 官方原始碼自行編譯的本機轉換器。
- `setup_windows.ps1`：建立虛擬環境與桌面捷徑。

主要函式均附詳細中文 docstring 與行內註解，方便後續維護。
