# 第三方元件說明

## U8g2 bdfconv

`tools/bdfconv.exe` 由 U8g2 官方原始碼自行編譯，原始版本：

- 專案：https://github.com/olikraus/u8g2
- Commit：`ab9e48b2228351e9476682a70b7f3ee4909cd585`
- 工具目錄：`tools/font/bdfconv`
- 授權：BSD-2-Clause（依上游專案 LICENSE）

此執行檔只在本機把程式產生的 BDF 點陣轉成 U8g2 C 陣列，不會連線或
上傳任何資料。

## Python 套件

- Pillow：HPND License
- fontTools：MIT License

詳細版本固定在 `requirements.txt`。
