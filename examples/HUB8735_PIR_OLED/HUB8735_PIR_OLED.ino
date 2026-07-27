/*
 * HUB-8735 Ultra 人體感測 OLED 範例
 *
 * 硬體接線：
 *   HUB-8735 Ultra D4（SCL） -> OLED SCL
 *   HUB-8735 Ultra D3（SDA） -> OLED SDA
 *   HUB-8735 Ultra D20       -> 人體紅外線感測器 OUT
 *   HUB-8735 Ultra 3.3V/GND  -> OLED 與感測器的電源/GND
 *
 * 字型配置：
 *   - font_lishu_32.h：隸書體 32×32，只收錄「有人／無人」，用於大字狀態。
 *   - font_fangsong_16.h：仿宋體 16×16，用於開機標題、感測器說明與提示。
 *
 * Arduino IDE 設定：
 *   開發板：HUB-8735_ultra
 *   連接埠：使用者目前的 COM7
 *   函式庫：U8g2（Monochrome LCD, OLED and eInk Library）
 *
 * 注意：HUB-8735 Ultra 官方 variant 已將 Wire 的 I2C0 設為 D3/D4，
 * 因此本程式使用硬體 I2C，不呼叫 ESP32 專用的 Wire.begin(SDA, SCL)。
 */

#include <Arduino.h>
#include <U8g2lib.h>

#include "font_lishu_32.h"
#include "font_fangsong_16.h"
#include "font_fangsong_24.h"

// 人體紅外線感測器的數位輸出接在 HUB-8735 Ultra D20。
constexpr uint8_t PIR_PIN = 20;

// HUB-8735 Ultra 的 128×64 OLED 使用 I2C，實際 SDA/SCL 由官方 variant 設定。
U8G2_SSD1306_128X64_NONAME_F_HW_I2C oled(U8G2_R0, U8X8_PIN_NONE);

// 避免感測器輸出在邊緣抖動時頻繁重繪畫面。
bool lastPresence = false;
bool hasPreviousReading = false;

void drawStartupScreen() {
  // 開機畫面使用 24×24 字型；三行以 20 像素間距排列，完整落在 64 像素高度內。
  oled.clearBuffer();
  oled.setFont(u8g2_font_fangsong_24);
  oled.setFontPosTop();
  oled.drawUTF8(0, 0, "大家好");
  oled.drawUTF8(0, 20, "人體感測器");
  oled.drawUTF8(0, 40, "龍維明製作");
  oled.sendBuffer();
}

void drawPresenceScreen(bool presenceDetected) {
  const char* statusText = presenceDetected ? "有人" : "無人";

  oled.clearBuffer();

  // 上方以隸書 16×16 顯示設備名稱，避免與下方 32×32 大字重疊。
  oled.setFont(u8g2_font_fangsong_16);
  oled.setFontPosTop();
  const char* deviceText = "人體感測器，";
  int deviceWidth = oled.getUTF8Width(deviceText);
  oled.drawUTF8((128 - deviceWidth) / 2, 0, deviceText);

  // 「有人／無人」兩字使用 32×32 隸書並水平置中，方便遠距離辨識。
  oled.setFont(u8g2_font_lishu_32);
  oled.setFontPosBaseline();
  int statusWidth = oled.getUTF8Width(statusText);
  oled.drawUTF8((128 - statusWidth) / 2, 50, statusText);

  // 底部保留一行小字，讓使用者知道畫面正在持續讀取 PIR 感測器。
  oled.setFont(u8g2_font_fangsong_16);
  oled.drawUTF8(0, 52, "感測中");
  oled.sendBuffer();
}

void setup() {
  // PIR 模組通常已經有輸出電阻，使用一般 INPUT 可兼容 3.3V 輸出模組。
  pinMode(PIR_PIN, INPUT);

  Serial.begin(115200);
  oled.begin();
  oled.enableUTF8Print();

  drawStartupScreen();
  delay(5000);
}

void loop() {
  // 人體紅外線模組輸出 HIGH 代表偵測到移動中的人體。
  const bool presenceDetected = digitalRead(PIR_PIN) == HIGH;

  if (!hasPreviousReading || presenceDetected != lastPresence) {
    lastPresence = presenceDetected;
    hasPreviousReading = true;
    drawPresenceScreen(presenceDetected);

    Serial.print("PIR: ");
    Serial.println(presenceDetected ? "有人" : "無人");
  }

  // 100 ms 輪詢足以應付 PIR 感測器，同時降低 OLED 與 CPU 不必要的更新。
  delay(100);
}
