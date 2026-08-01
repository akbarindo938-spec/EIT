// EIT 4-MUX — AD5933 + ESP32-S3 + 4x CD74HC4067
// WIRING: SDA=GPIO8, SCL=GPIO9
//   MUX_HC: GPIO 4,5,6,7   MUX_LC: GPIO 10,11,12,13
//  MUX_HP: GPIO 14,15,16,17  MUX_LP: GPIO 18,19,20,21
// COMMANDS: hc N / lc N / hp N / lp N / inj A B / m / e / c R / status / scan /
// r / t / ?
#include <Arduino.h>
#include <Wire.h>
#include <math.h>

#define SDA_PIN 8
#define SCL_PIN 9
#define AD5933_ADDR 0x0D
#define MCLK_HZ 16776000UL
#define TARGET_FREQ 50000UL

// Registers
#define REG_CTRL_H 0x80
#define REG_CTRL_L 0x81
#define REG_FREQ_H 0x82
#define REG_FREQ_M 0x83
#define REG_FREQ_L 0x84
#define REG_INC_H 0x85
#define REG_INC_M 0x86
#define REG_INC_L 0x87
#define REG_NINC_H 0x88
#define REG_NINC_L 0x89
#define REG_SETT_H 0x8A
#define REG_SETT_L 0x8B
#define REG_STATUS 0x8F
#define REG_TEMP_H 0x92
#define REG_TEMP_L 0x93
#define REG_REAL_H 0x94
#define REG_REAL_L 0x95
#define REG_IMAG_H 0x96
#define REG_IMAG_L 0x97

// AD5933 Control High Byte commands (2Vpp output, PGA x1)
// D15-D12=cmd, D10-D9=00(2Vpp), D8=1(PGAx1)
#define CTRL_PGA1 0x01 // low nibble: 2Vpp + PGA x1
#define CMD_STANDBY 0xB0
#define CMD_INIT_FREQ 0x10
#define CMD_START_SWEEP 0x20
#define CMD_REPEAT_FREQ 0x40
#define CMD_TEMP 0x90
#define CMD_POWER_DOWN 0xA0
#define CMD_RESET_BIT 0x10 // CTRL_L bit4 = reset

// MUX pins
const uint8_t MUX_HC[4] = {4, 5, 6, 7};
const uint8_t MUX_LC[4] = {10, 11, 12, 13};
const uint8_t MUX_HP[4] = {14, 15, 16, 17};
const uint8_t MUX_LP[4] = {18, 19, 20, 21};

static uint8_t ch_hc = 0, ch_lc = 1, ch_hp = 2, ch_lp = 3;
static double gain_factor = 1.0;
static bool calibrated = false;
static bool ad_found = false;

// ── I2C ──────────────────────────────────────────────────────────

bool ad_write(uint8_t reg, uint8_t val) {
  Wire.beginTransmission(AD5933_ADDR);
  Wire.write(reg);
  Wire.write(val);
  return Wire.endTransmission() == 0;
}

uint8_t ad_read(uint8_t reg) {
  Wire.beginTransmission(AD5933_ADDR);
  Wire.write(0xB0);
  Wire.write(reg);
  Wire.endTransmission(false);
  Wire.requestFrom((uint8_t)AD5933_ADDR, (uint8_t)1);
  return Wire.available() ? Wire.read() : 0xFF;
}

// Write CTRL register (both bytes) — required per AD5933 datasheet
void ad_ctrl(uint8_t cmd_h) {
  ad_write(REG_CTRL_H, cmd_h | CTRL_PGA1);
  ad_write(REG_CTRL_L, 0x00);
}

bool ad_detect() {
  Wire.beginTransmission(AD5933_ADDR);
  return Wire.endTransmission() == 0;
}

void i2c_scan() {
  Serial.println("\n[I2C] Scanning...");
  int n = 0;
  for (uint8_t a = 1; a < 127; a++) {
    Wire.beginTransmission(a);
    if (Wire.endTransmission() == 0) {
      Serial.printf("  0x%02X", a);
      if (a == AD5933_ADDR)
        Serial.print(" <- AD5933");
      Serial.println();
      n++;
    }
  }
  if (!n)
    Serial.println("  Tidak ada device.");
}

// ── AD5933 DDS ───────────────────────────────────────────────────

void write_freq(uint32_t hz) {
  uint32_t code =
      (uint32_t)(((double)hz / ((double)MCLK_HZ / 4.0)) * (double)(1UL << 27)) &
      0xFFFFFF;
  ad_write(REG_FREQ_H, (code >> 16) & 0xFF);
  ad_write(REG_FREQ_M, (code >> 8) & 0xFF);
  ad_write(REG_FREQ_L, code & 0xFF);
  ad_write(REG_INC_H, 0);
  ad_write(REG_INC_M, 0);
  ad_write(REG_INC_L, 0);
  ad_write(REG_NINC_H, 0);
  ad_write(REG_NINC_L, 0);
  ad_write(REG_SETT_H, 0x00);
  ad_write(REG_SETT_L, 0x64); // 100 settling cycles
}

bool start_dds() {
  if (!ad_found)
    return false;
  // 1. Reset
  ad_write(REG_CTRL_L, CMD_RESET_BIT);
  delay(10);
  ad_write(REG_CTRL_L, 0x00);
  delay(10);
  // 2. Standby
  ad_ctrl(CMD_STANDBY);
  delay(10);
  // 3. Program frequency
  write_freq(TARGET_FREQ);
  delay(5);
  // 4. Init start frequency
  ad_ctrl(CMD_INIT_FREQ);
  delay(100);
  // 5. Start sweep
  ad_ctrl(CMD_START_SWEEP);
  delay(10);
  uint8_t st = ad_read(REG_STATUS);
  Serial.printf("[DDS] OK STATUS=0x%02X\n", st);
  return (st != 0xFF);
}

// ── MUX ─────────────────────────────────────────────────────────

void set_mux(const uint8_t pins[4], uint8_t ch) {
  for (int i = 0; i < 4; i++)
    digitalWrite(pins[i], (ch >> i) & 1);
}

void set_hc(uint8_t c) {
  ch_hc = c & 0xF;
  set_mux(MUX_HC, ch_hc);
  Serial.printf("[MUX1] HC->E%d\n", ch_hc);
}
void set_lc(uint8_t c) {
  ch_lc = c & 0xF;
  set_mux(MUX_LC, ch_lc);
  Serial.printf("[MUX2] LC->E%d\n", ch_lc);
}
void set_hp(uint8_t c) {
  ch_hp = c & 0xF;
  set_mux(MUX_HP, ch_hp);
  Serial.printf("[MUX3] HP->E%d\n", ch_hp);
}
void set_lp(uint8_t c) {
  ch_lp = c & 0xF;
  set_mux(MUX_LP, ch_lp);
  Serial.printf("[MUX4] LP->E%d\n", ch_lp);
}

void set_injection(uint8_t hc, uint8_t lc) {
  set_hc(hc);
  set_lc(lc);
  uint8_t hp = (hc + 1) % 16;
  for (int k = 0; k < 16 && (hp == hc || hp == lc); k++)
    hp = (hp + 1) % 16;
  uint8_t lp = (lc + 15) % 16;
  for (int k = 0; k < 16 && (lp == hc || lp == lc || lp == hp); k++)
    lp = (lp + 15) % 16;
  set_hp(hp);
  set_lp(lp);
  Serial.printf("[INJ] HC=%d LC=%d HP=%d LP=%d\n", ch_hc, ch_lc, ch_hp, ch_lp);
}

// ── MEASURE ─────────────────────────────────────────────────────

struct Imp {
  int16_t re, im;
  double mag, z;
  bool ok;
};

Imp measure() {
  Imp d = {0, 0, 0, 0, false};
  if (!ad_found) {
    Serial.println("[ERR] AD5933 tidak tersambung");
    return d;
  }
  ad_ctrl(CMD_REPEAT_FREQ);
  delay(3);
  uint32_t t0 = millis();
  while (millis() - t0 < 50) {
    if (ad_read(REG_STATUS) & 0x02) {
      d.re = (int16_t)((ad_read(REG_REAL_H) << 8) | ad_read(REG_REAL_L));
      d.im = (int16_t)((ad_read(REG_IMAG_H) << 8) | ad_read(REG_IMAG_L));
      d.mag = sqrt((double)d.re * d.re + (double)d.im * d.im);
      d.z = (d.mag > 0) ? (1.0 / (d.mag * gain_factor)) : 999999.0;
      d.ok = true;
      return d;
    }
    delay(5);
  }
  Serial.println("[ERR] Timeout pengukuran");
  return d;
}

// ── CALIBRATE ───────────────────────────────────────────────────

void calibrate(double r_ref) {
  if (!ad_found) {
    Serial.println("[ERR] AD5933 tidak tersambung");
    return;
  }
  Serial.printf("\n[CAL] R_ref=%.1f Ohm\n", r_ref);
  set_hc(0);
  set_lc(1);
  set_hp(2);
  set_lp(3);
  delay(100);
  double sum = 0;
  int ok = 0;
  for (int i = 0; i < 10; i++) {
    Imp d = measure();
    if (d.ok && d.mag > 10.0) {
      sum += d.mag;
      ok++;
    }
    delay(30);
  }
  if (ok >= 5) {
    gain_factor = (1.0 / r_ref) / (sum / ok);
    calibrated = true;
    Serial.printf("[CAL] OK! GF=%.4e (%d sampel)\n", gain_factor, ok);
  } else {
    Serial.println("[CAL] Gagal - sinyal lemah");
  }
}

// ── EIT SWEEP ───────────────────────────────────────────────────

void eit_sweep() {
  if (!ad_found) {
    Serial.println("[ERR] AD5933 tidak tersambung");
    return;
  }
  Serial.println("\n--- EIT SWEEP START ---");
  Serial.println("idx,HC,LC,HP,LP,Real,Imag,Mag,Z");
  uint32_t t0 = millis();
  int cnt = 0;
  int meas_idx = 0;

  for (uint8_t inj = 0; inj < 16; inj++) {
    uint8_t hc = inj, lc = (inj + 1) % 16;
    set_mux(MUX_HC, hc);
    set_mux(MUX_LC, lc);
    delay(1);

    for (uint8_t v = 0; v < 16; v++) {
      uint8_t hp = v, lp = (v + 1) % 16;
      if (hp == hc || hp == lc || lp == hc || lp == lc || hp == lp)
        continue;
      set_mux(MUX_HP, hp);
      set_mux(MUX_LP, lp);
      delay(1);
      Imp d = measure();
      if (d.ok) {
        Serial.printf("%d,%d,%d,%d,%d,%d,%d,%.2f,%.4f\n", meas_idx, hc, lc, hp,
                      lp, d.re, d.im, d.mag, calibrated ? d.z : 0.0);
        cnt++;
      }
      meas_idx++;
    }
  }
  // Restore
  ch_hc = 0;
  ch_lc = 1;
  ch_hp = 2;
  ch_lp = 3;
  set_mux(MUX_HC, ch_hc);
  set_mux(MUX_LC, ch_lc);
  set_mux(MUX_HP, ch_hp);
  set_mux(MUX_LP, ch_lp);
  Serial.printf("--- SWEEP END: %d data, %lums ---\n\n", cnt, millis() - t0);
}

/**
 * sim_sweep — Sweep khusus untuk GREIT simulasi (256 titik).
 * Pengukuran pada elektroda injeksi TIDAK DILEWATI.
 */
void sim_sweep() {
  if (!ad_found) {
    Serial.println("[ERR] AD5933 tidak tersambung");
    return;
  }
  Serial.println("\n=== SIM SWEEP START ===");
  Serial.println("meas_idx,HC,LC,HP,LP,Re,Im,Mag,Z_ohm");
  uint32_t t0 = millis();
  int cnt = 0;
  int meas_idx = 0;

  for (uint8_t inj = 0; inj < 16; inj++) {
    uint8_t hc = inj;
    uint8_t lc = (inj + 1) % 16;
    set_mux(MUX_HC, hc);
    set_mux(MUX_LC, lc);
    delay(5);

    for (uint8_t v = 0; v < 16; v++) {
      uint8_t hp = v;
      uint8_t lp = (v + 1) % 16;
      if (hp == lp)
        continue;
      set_mux(MUX_HP, hp);
      set_mux(MUX_LP, lp);
      delay(3);
      Imp d = measure();
      if (d.ok) {
        Serial.printf("%d,%d,%d,%d,%d,%d,%d,%.2f,%.4f\n", meas_idx, hc, lc, hp,
                      lp, d.re, d.im, d.mag, calibrated ? d.z : 0.0);
        cnt++;
      } else {
        Serial.printf("%d,%d,%d,%d,%d,NaN,NaN,NaN,-1.0000\n", meas_idx, hc, lc,
                      hp, lp);
      }
      meas_idx++;
    }
  }
  // Restore
  ch_hc = 0;
  ch_lc = 1;
  ch_hp = 2;
  ch_lp = 3;
  set_mux(MUX_HC, ch_hc);
  set_mux(MUX_LC, ch_lc);
  set_mux(MUX_HP, ch_hp);
  set_mux(MUX_LP, ch_lp);
  Serial.printf("=== SIM SWEEP END: %d data valid dari %d total, %lums ===\n\n",
                cnt, meas_idx, millis() - t0);
}

// ── TEMPERATURE ─────────────────────────────────────────────────

void read_temp() {
  if (!ad_found) {
    Serial.println("[ERR] AD5933 tidak tersambung");
    return;
  }
  ad_ctrl(CMD_STANDBY);
  delay(5);
  ad_ctrl(CMD_TEMP);
  uint32_t t0 = millis();
  while (millis() - t0 < 1000) {
    if (ad_read(REG_STATUS) & 0x01) {
      uint8_t hi = ad_read(REG_TEMP_H), lo = ad_read(REG_TEMP_L);
      int16_t raw = (int16_t)(((hi & 0x1F) << 8) | lo);
      if (hi & 0x10)
        raw -= 8192;
      Serial.printf("[TEMP] %.2f C\n", raw / 32.0f);
      start_dds();
      return;
    }
    delay(10);
  }
  Serial.println("[TEMP] Timeout");
  start_dds();
}

// ── STATUS & MENU ────────────────────────────────────────────────

void print_status() {
  Serial.println("\n+========================================+");
  Serial.println("|       4-MUX EIT STATUS                |");
  Serial.println("+========================================+");
  Serial.printf("| MUX1 HIGH CURRENT  : Elektroda %2d     |\n", ch_hc);
  Serial.printf("| MUX2 LOW CURRENT   : Elektroda %2d     |\n", ch_lc);
  Serial.printf("| MUX3 HIGH POTENTIAL: Elektroda %2d     |\n", ch_hp);
  Serial.printf("| MUX4 LOW POTENTIAL : Elektroda %2d     |\n", ch_lp);
  Serial.printf("| AD5933  : %-28s |\n",
                ad_found ? "TERSAMBUNG" : "TIDAK DITEMUKAN");
  if (ad_found)
    Serial.printf("| STATUS  : 0x%02X                        |\n",
                  ad_read(REG_STATUS));
  Serial.printf("| Kalibrasi: %-27s |\n", calibrated ? "YA" : "TIDAK");
  Serial.println("+========================================+\n");
}

void print_menu() {
  Serial.println("\n=== EIT 4-MUX PERINTAH ===");
  Serial.println("  hc N      - High Current electrode (0-15)");
  Serial.println("  lc N      - Low Current electrode  (0-15)");
  Serial.println("  hp N      - High Potential (0-15)");
  Serial.println("  lp N      - Low Potential  (0-15)");
  Serial.println("  inj A B   - Set HC=A LC=B, auto HP/LP");
  Serial.println("  m         - Ukur impedansi");
  Serial.println("  e         - Full EIT sweep");
  Serial.println("  sim       - *** Sweep GREIT simulasi (256 titik) ***");
  Serial.println("  c R       - Kalibrasi (contoh: c 1000)");
  Serial.println("  status    - Status channel");
  Serial.println("  scan      - Scan I2C bus");
  Serial.println("  r         - Restart DDS");
  Serial.println("  t         - Baca suhu");
  Serial.println("  ?         - Menu ini");
  Serial.println("==========================\n");
}

// ── SETUP ────────────────────────────────────────────────────────

void setup() {
  Serial.begin(115200);
  Serial.setTimeout(8000); // FIXED: set timeout here, not in loop
  delay(2000);

  Serial.println("\n==============================================");
  Serial.println("  EIT 4-MUX — AD5933 + ESP32-S3");
  Serial.println("==============================================");

  // Init MUX pins
  for (int i = 0; i < 4; i++) {
    pinMode(MUX_HC[i], OUTPUT);
    pinMode(MUX_LC[i], OUTPUT);
    pinMode(MUX_HP[i], OUTPUT);
    pinMode(MUX_LP[i], OUTPUT);
  }
  set_injection(0, 1);
  Serial.println("[INIT] 4 MUX GPIO siap");

  // I2C
  Wire.begin(SDA_PIN, SCL_PIN);
  Wire.setClock(100000);
  delay(200);
  i2c_scan();

  // Detect AD5933
  Serial.print("[INIT] Mencari AD5933");
  uint32_t t0 = millis();
  while (!ad_detect() && millis() - t0 < 5000) {
    Serial.print(".");
    delay(500);
  }
  if (ad_detect()) {
    ad_found = true;
    Serial.println(" DITEMUKAN!");
    if (start_dds())
      Serial.println("[INIT] DDS aktif 50kHz");
    else
      Serial.println("[WARN] DDS gagal start");
  } else {
    Serial.println("\n[WARN] AD5933 tidak ditemukan. MUX tetap aktif.");
  }

  print_menu();
  print_status();
  Serial.println(">> Ketik perintah lalu Enter <<\n");
}

// ── LOOP (command parser) ────────────────────────────────────────

void loop() {
  if (!Serial.available())
    return;

  String cmd = Serial.readStringUntil('\n');
  cmd.replace("\r", "");
  cmd.trim();
  cmd.toLowerCase();
  if (cmd.length() == 0)
    return;

  Serial.printf("\n>> %s\n", cmd.c_str());

  // inj A B
  if (cmd.startsWith("inj")) {
    String rest = cmd.substring(3);
    rest.trim();
    rest.replace(",", " ");
    // collapse multiple spaces
    while (rest.indexOf("  ") >= 0)
      rest.replace("  ", " ");
    int sp = rest.indexOf(' ');
    if (sp > 0) {
      int a = rest.substring(0, sp).toInt();
      int b = rest.substring(sp + 1).toInt();
      if (a >= 0 && a <= 15 && b >= 0 && b <= 15 && a != b)
        set_injection(a, b);
      else
        Serial.println("ERR: channel 0-15 dan harus berbeda");
    } else {
      Serial.println("Format: inj 0 1");
    }
    return;
  }

  // hc N
  if (cmd.startsWith("hc")) {
    String n = cmd.substring(2);
    n.trim();
    int v = n.toInt();
    if (n.length() > 0 && v >= 0 && v <= 15)
      set_hc(v);
    else
      Serial.println("Format: hc 0 ... hc 15");
    return;
  }

  // lc N
  if (cmd.startsWith("lc")) {
    String n = cmd.substring(2);
    n.trim();
    int v = n.toInt();
    if (n.length() > 0 && v >= 0 && v <= 15)
      set_lc(v);
    else
      Serial.println("Format: lc 0 ... lc 15");
    return;
  }

  // hp N
  if (cmd.startsWith("hp")) {
    String n = cmd.substring(2);
    n.trim();
    int v = n.toInt();
    if (n.length() > 0 && v >= 0 && v <= 15)
      set_hp(v);
    else
      Serial.println("Format: hp 0 ... hp 15");
    return;
  }

  // lp N
  if (cmd.startsWith("lp")) {
    String n = cmd.substring(2);
    n.trim();
    int v = n.toInt();
    if (n.length() > 0 && v >= 0 && v <= 15)
      set_lp(v);
    else
      Serial.println("Format: lp 0 ... lp 15");
    return;
  }

  // m - measure
  if (cmd == "m") {
    Serial.printf("Elektroda HC=%d LC=%d HP=%d LP=%d\n", ch_hc, ch_lc, ch_hp,
                  ch_lp);
    Imp d = measure();
    if (d.ok) {
      Serial.printf("Real=%d Imag=%d Mag=%.2f\n", d.re, d.im, d.mag);
      if (calibrated)
        Serial.printf("Z = %.4f Ohm\n", d.z);
      else
        Serial.println("Z = [Belum kalibrasi - ketik: c <R_ref>]");
    }
    return;
  }

  // e - EIT sweep
  if (cmd == "e") {
    eit_sweep();
    return;
  }

  // sim - Sweep untuk GREIT simulasi (256 titik)
  if (cmd == "sim") {
    sim_sweep();
    return;
  }

  // c R - calibrate
  if (cmd.length() > 1 && cmd[0] == 'c' && cmd[1] != 'h') {
    String n = cmd.substring(1);
    n.trim();
    double r = n.toDouble();
    if (r > 0)
      calibrate(r);
    else
      Serial.println("Format: c 1000  (nilai resistor kalibrasi)");
    return;
  }

  // status
  if (cmd == "status") {
    print_status();
    return;
  }

  // scan
  if (cmd == "scan") {
    i2c_scan();
    return;
  }

  // r - restart DDS
  if (cmd == "r") {
    ad_found = ad_detect();
    if (start_dds())
      Serial.println("DDS restart OK");
    else
      Serial.println("DDS restart GAGAL (cek I2C)");
    return;
  }

  // t - temperature
  if (cmd == "t") {
    read_temp();
    return;
  }

  // ? - help
  if (cmd == "?") {
    print_menu();
    return;
  }

  Serial.printf("'%s' tidak dikenal. Ketik '?' untuk bantuan.\n", cmd.c_str());
}