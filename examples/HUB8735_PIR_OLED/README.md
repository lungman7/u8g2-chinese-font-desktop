# HUB-8735 Ultra 人體感測器 OLED 範例

此範例使用 U8g2 在 128x64 I2C OLED 顯示中文，並以 HUB-8735 Ultra 的第 20 腳讀取人體紅外線感測器。

## 接線

| HUB-8735 Ultra | OLED / PIR |
|---|---|
| D4（第 4 腳） | OLED SCL |
| D3（第 3 腳） | OLED SDA |
| D20（第 20 腳） | PIR OUT |
| 3.3V、GND | OLED 與 PIR 電源、接地 |

本板核心的 I2C 預設腳位就是 D3（SDA）與 D4（SCL），所以程式使用 `oled.begin()`，不需要呼叫 ESP32 專用的 `Wire.begin(SDA, SCL)`。

## Arduino IDE 設定

1. 安裝 U8g2 library。
2. 開啟 `HUB8735_PIR_OLED.ino`。
3. 開發板選 `HUB-8735_ultra`，連接埠選實際的 COM 埠（例如 COM7）。
4. 若上傳時出現 `NOR flashloader loading fail`，關閉序列監控器，按住板上 Function，按一下 RST 後放開 RST，再放開 Function，重新按 Upload。

## 顯示內容

- 開機前 5 秒以仿宋 16x16 顯示「大家好 人體感測器，龍維明製作」及等待提示。
- 感測畫面以仿宋 16x16 顯示標題，以隸書 32x32 顯示「有人」或「無人」。
- PIR 模組輸出 HIGH 時判定為有人；若模組為低電位觸發，請把程式中的 `== HIGH` 改成 `== LOW`。

## 命令列編譯與上傳

```text
arduino-cli compile --fqbn ideasHatch:AmebaPro2:Ameba_HUB-8735_ultra HUB8735_PIR_OLED
arduino-cli upload -p COM7 --fqbn ideasHatch:AmebaPro2:Ameba_HUB-8735_ultra HUB8735_PIR_OLED
```

兩個 `.h` 檔是由本專案的中文字型產生器輸出，檔案內以註解列出字型來源與包含的中文字元；只要把它們與 `.ino` 放在同一個 Arduino 草稿資料夾即可。
