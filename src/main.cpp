/**
 * src/main.cpp  —  DIAGNOSTIC MODE + MUX CONTROL
 * ===================================
 * WIRING:
 *  ESP32-S3 GPIO8  → AD5933 SDA
 *  ESP32-S3 GPIO9  → AD5933 SCL
 *  ESP32-S3 3.3V   → AD5933 VCC
 *  ESP32-S3 GND    → AD5933 GND
 *  AD5933 VOUT     → MUX SIG/COM (via kabel SMA)
 *
 *  ESP32-S3 GPIO4  → MUX S0
 *  ESP32-S3 GPIO5  → MUX S1
 *  ESP32-S3 GPIO6  → MUX S2
 *  ESP32-S3 GPIO7  → MUX S3
 *  ESP32-S3 3.3V   → MUX VCC
 *  ESP32-S3 GND    → MUX GND
 *  MUX EN          → GND (selalu aktif)
 *  MUX C0~C15      → 16 Elektroda
 */

#include <Arduino.h>
#include <Wire.h>

#define SDA_PIN         8
#define SCL_PIN         9
#define AD5933_ADDR     0x0D

// MUX CD74HC4067 control pins
#define MUX_S0          4
#define MUX_S1          5
#define MUX_S2          6
#define MUX_S3          7

#define REG_CTRL_HIGH   0x80
#define REG_CTRL_LOW    0x81
#define REG_FREQ_H      0x82
#define REG_FREQ_M      0x83
#define REG_FREQ_L      0x84
#define REG_INC_H       0x85
#define REG_INC_M       0x86
#define REG_INC_L       0x87
#define REG_NUM_INC_H   0x88
#define REG_NUM_INC_L   0x89
#define REG_SETTLING_H  0x8A
#define REG_SETTLING_L  0x8B
#define REG_STATUS      0x8F
#define REG_TEMP_H      0x92
#define REG_TEMP_L      0x93

#define CMD_STANDBY     0xB0
#define CMD_INIT_FREQ   0x10
#define CMD_START_SWEEP 0x20
#define CMD_MEASURE_TEMP 0x90
#define CMD_POWER_DOWN  0xA0

// CTRL_BASE: 2Vpp + PGA×1
// bit3:bit2 (D11:D10) = 00 → 2Vpp
// bit1 (D9) = 1 → PGA×1
// bit0 (D8) = 0 → reserved
#define CTRL_BASE       0x02

#define CLK_INTERNAL    0x00
#define MCLK_HZ         16776000UL
#define TARGET_FREQ     50000UL

// MUX state
static uint8_t current_channel = 0;
static bool auto_sweep = false;

// ─── Low-level I2C ───────────────────────────────────────────
bool ad_write(uint8_t reg, uint8_t val) {
    Wire.beginTransmission(AD5933_ADDR);
    Wire.write(reg);
    Wire.write(val);
    uint8_t err = Wire.endTransmission();
    if (err != 0) {
        Serial.printf("  [ERR] I2C write 0x%02X=0x%02X err=%d\n", reg, val, err);
        return false;
    }
    return true;
}

uint8_t ad_read(uint8_t reg) {
    Wire.beginTransmission(AD5933_ADDR);
    Wire.write(reg);
    Wire.endTransmission(false);
    Wire.requestFrom((uint8_t)AD5933_ADDR, (uint8_t)1);
    return Wire.available() ? Wire.read() : 0xFF;
}

bool ad_detect() {
    Wire.beginTransmission(AD5933_ADDR);
    return Wire.endTransmission() == 0;
}

// ─── I2C Scanner ─────────────────────────────────────────────
void i2c_scan() {
    Serial.println("\n  [SCAN] Scanning I2C bus...");
    int found = 0;
    for (uint8_t addr = 1; addr < 127; addr++) {
        Wire.beginTransmission(addr);
        if (Wire.endTransmission() == 0) {
            Serial.printf("  [SCAN] 0x%02X", addr);
            if (addr == AD5933_ADDR) Serial.print("  <<< AD5933");
            Serial.println();
            found++;
        }
    }
    if (!found) Serial.println("  [SCAN] Tidak ada device!");
    Serial.printf("  [SCAN] Total: %d\n", found);
}

// ─── Tulis frekuensi 50kHz ───────────────────────────────────
void write_freq_50k() {
    double c = ((double)TARGET_FREQ / ((double)MCLK_HZ / 4.0)) * (double)(1UL << 27);
    uint32_t code = ((uint32_t)c) & 0xFFFFFF;
    Serial.printf("  [FREQ] code=0x%06lX (%lu Hz)\n", code, TARGET_FREQ);

    ad_write(REG_FREQ_H, (code >> 16) & 0xFF);
    ad_write(REG_FREQ_M, (code >>  8) & 0xFF);
    ad_write(REG_FREQ_L,  code        & 0xFF);

    ad_write(REG_INC_H, 0); ad_write(REG_INC_M, 0); ad_write(REG_INC_L, 0);
    ad_write(REG_NUM_INC_H, 0); ad_write(REG_NUM_INC_L, 0);
    ad_write(REG_SETTLING_H, 0x00);
    ad_write(REG_SETTLING_L, 15);
}

// ─── Start DDS output ────────────────────────────────────────
void start_dds() {
    Serial.println("  [DDS] Standby...");
    ad_write(REG_CTRL_HIGH, CMD_STANDBY | CTRL_BASE);
    ad_write(REG_CTRL_LOW,  CLK_INTERNAL);
    delay(10);

    Serial.println("  [DDS] Init freq → DDS OUTPUT AKTIF");
    ad_write(REG_CTRL_HIGH, CMD_INIT_FREQ | CTRL_BASE);
    delay(20);

    uint8_t ctrl   = ad_read(REG_CTRL_HIGH);
    uint8_t status = ad_read(REG_STATUS);
    Serial.printf("  [DDS] CTRL_H=0x%02X STATUS=0x%02X\n", ctrl, status);
    Serial.println("\n  Cek osiloskop di MUX output — harus ada sine 50kHz");
}

// ─── Suhu ────────────────────────────────────────────────────
bool check_temperature() {
    ad_write(REG_CTRL_HIGH, CMD_MEASURE_TEMP | CTRL_BASE);
    uint32_t t0 = millis();
    while (millis() - t0 < 1000) {
        if (ad_read(REG_STATUS) & 0x01) {
            uint8_t hi = ad_read(REG_TEMP_H), lo = ad_read(REG_TEMP_L);
            int16_t raw = (int16_t)(((hi & 0x1F) << 8) | lo);
            if (hi & 0x10) raw -= 8192;
            Serial.printf("  [TEMP] %.1f C  → Chip OK\n", raw / 32.0f);
            return true;
        }
        delay(10);
    }
    Serial.println("  [TEMP] Timeout!");
    return false;
}

// ─── MUX Channel Select ──────────────────────────────────────
void select_channel(uint8_t ch) {
    if (ch > 15) ch = 0;
    current_channel = ch;

    digitalWrite(MUX_S0,  ch       & 0x01);
    digitalWrite(MUX_S1, (ch >> 1) & 0x01);
    digitalWrite(MUX_S2, (ch >> 2) & 0x01);
    digitalWrite(MUX_S3, (ch >> 3) & 0x01);

    Serial.printf("  [MUX] Channel → C%d (S3:S2:S1:S0 = %d%d%d%d)\n",
                  ch,
                  (ch >> 3) & 1, (ch >> 2) & 1, (ch >> 1) & 1, ch & 1);
}

// ════════════════════════════════════════════════════════════
// SETUP
// ════════════════════════════════════════════════════════════
void setup() {
    Serial.begin(115200);
    uint32_t t0 = millis();
    while (!Serial && millis() - t0 < 5000) delay(10);
    delay(500);

    Serial.println("\n==============================================");
    Serial.println("  AD5933 — DDS OUTPUT 50kHz + MUX 16-CH");
    Serial.println("==============================================");

    // MUX pins init
    pinMode(MUX_S0, OUTPUT);
    pinMode(MUX_S1, OUTPUT);
    pinMode(MUX_S2, OUTPUT);
    pinMode(MUX_S3, OUTPUT);
    select_channel(0);

    Wire.begin(SDA_PIN, SCL_PIN);
    Wire.setClock(100000);
    delay(200);

    i2c_scan();

    Serial.print("\n  Menunggu AD5933");
    while (!ad_detect()) { Serial.print("."); delay(500); }
    Serial.println(" FOUND!");

    // Standby dulu sebelum ukur suhu
    ad_write(REG_CTRL_HIGH, CMD_STANDBY | CTRL_BASE);
    ad_write(REG_CTRL_LOW,  CLK_INTERNAL);
    delay(5);
    check_temperature();

    write_freq_50k();
    start_dds();

    Serial.println("\n==============================================");
    Serial.println("  DDS AKTIF — Serial Commands:");
    Serial.println("    0-15  → Pilih channel MUX");
    Serial.println("    r     → Restart DDS");
    Serial.println("    a     → Auto sweep C0-C15 (toggle)");
    Serial.println("==============================================\n");
}

// ════════════════════════════════════════════════════════════
// LOOP — DDS terus aktif, MUX bisa dikontrol via Serial
// ════════════════════════════════════════════════════════════
static uint32_t last_print = 0;
static uint32_t last_sweep = 0;
static uint32_t count = 0;

void loop() {
    // Re-issue INIT_FREQ tiap 2 detik agar DDS tidak mati
    if (millis() - last_print >= 2000) {
        last_print = millis();
        count++;

        // Refresh DDS
        ad_write(REG_CTRL_HIGH, CMD_INIT_FREQ | CTRL_BASE);

        uint8_t ctrl   = ad_read(REG_CTRL_HIGH);
        uint8_t status = ad_read(REG_STATUS);
        Serial.printf("  [%02lu] DDS aktif | CTRL=0x%02X STATUS=0x%02X | MUX=C%d\n",
                      count, ctrl, status, current_channel);
    }

    // Auto sweep: ganti channel tiap 500ms
    if (auto_sweep && millis() - last_sweep >= 500) {
        last_sweep = millis();
        uint8_t next = (current_channel + 1) % 16;
        select_channel(next);
    }

    // Serial command handler
    if (Serial.available()) {
        char c = Serial.read();
        delay(50);  // tunggu karakter kedua (untuk angka 10-15)
        char c2 = 0;
        if (Serial.available()) {
            c2 = Serial.read();
        }
        while (Serial.available()) Serial.read();  // flush sisa

        if (c == 'r' || c == 'R') {
            Serial.println("\n  [CMD] Restart DDS...");
            write_freq_50k();
            start_dds();
        }
        else if (c == 'a' || c == 'A') {
            auto_sweep = !auto_sweep;
            Serial.printf("\n  [CMD] Auto sweep: %s\n",
                          auto_sweep ? "ON (C0→C15 tiap 500ms)" : "OFF");
        }
        else if (c >= '0' && c <= '9') {
            int ch = c - '0';
            if (c2 >= '0' && c2 <= '9') {
                ch = ch * 10 + (c2 - '0');
            }
            if (ch >= 0 && ch <= 15) {
                auto_sweep = false;  // matikan auto sweep saat manual
                select_channel((uint8_t)ch);
            } else {
                Serial.printf("  [MUX] Channel %d invalid (0-15)\n", ch);
            }
        }
    }
}