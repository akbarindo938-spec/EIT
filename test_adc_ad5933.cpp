#include <Arduino.h>
#include <Wire.h>

// Pin I2C ESP32-S3
#define SDA_PIN 8
#define SCL_PIN 9
#define AD5933_ADDR 0x0D

#define MCLK_HZ 16776000UL
#define TARGET_FREQ 50000UL // Uji pada 50 kHz

// ---------------------------------------------------------
// KONFIGURASI MULTIPLEXER (HC, LC, HP, LP)
// ---------------------------------------------------------
const uint8_t MUX_HC[4] = {4, 5, 6, 7};
const uint8_t MUX_LC[4] = {10, 11, 12, 13};
const uint8_t MUX_HP[4] = {14, 15, 16, 17};
const uint8_t MUX_LP[4] = {18, 19, 20, 21};

// Tentukan channel mana yang akan dites (0-15)
// Ubah angka di sini sesuai dengan nomor elektroda/port 
// di mana Anda memasang resistor pengujian.
const uint8_t CH_HC = 0;
const uint8_t CH_LC = 1;
const uint8_t CH_HP = 2;
const uint8_t CH_LP = 3;

// Register AD5933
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
#define REG_REAL_H 0x94
#define REG_REAL_L 0x95
#define REG_IMAG_H 0x96
#define REG_IMAG_L 0x97

// Commands (2Vpp output, PGA x1)
#define CTRL_PGA1 0x01 
#define CMD_STANDBY 0xB0
#define CMD_INIT_FREQ 0x10
#define CMD_START_SWEEP 0x20
#define CMD_RESET 0x10

void set_mux(const uint8_t pins[4], uint8_t ch) {
  for (int i = 0; i < 4; i++) {
    digitalWrite(pins[i], (ch >> i) & 1);
  }
}

void ad_write(uint8_t reg, uint8_t val) {
  Wire.beginTransmission(AD5933_ADDR);
  Wire.write(reg);
  Wire.write(val);
  Wire.endTransmission();
}

uint8_t ad_read(uint8_t reg) {
  Wire.beginTransmission(AD5933_ADDR);
  Wire.write(0xB0);
  Wire.write(reg);
  Wire.endTransmission(false);
  Wire.requestFrom((uint8_t)AD5933_ADDR, (uint8_t)1);
  return Wire.available() ? Wire.read() : 0xFF;
}

void write_freq(uint32_t hz) {
  uint32_t code = (uint32_t)(((double)hz / ((double)MCLK_HZ / 4.0)) * (double)(1UL << 27)) & 0xFFFFFF;
  ad_write(REG_FREQ_H, (code >> 16) & 0xFF);
  ad_write(REG_FREQ_M, (code >> 8) & 0xFF);
  ad_write(REG_FREQ_L, code & 0xFF);
}

void setup() {
  Serial.begin(115200);
  
  // Setup Pin MUX sebagai OUTPUT
  for (int i = 0; i < 4; i++) {
    pinMode(MUX_HC[i], OUTPUT);
    pinMode(MUX_LC[i], OUTPUT);
    pinMode(MUX_HP[i], OUTPUT);
    pinMode(MUX_LP[i], OUTPUT);
  }

  Wire.begin(SDA_PIN, SCL_PIN);
  Wire.setClock(100000);
  
  delay(2000);
  Serial.println("\n==============================================");
  Serial.println("  Tes ADC AD5933 + Rangkaian Multiplexer EIT");
  Serial.println("==============================================");
  Serial.printf("  HC -> Elektroda %d\n", CH_HC);
  Serial.printf("  LC -> Elektroda %d\n", CH_LC);
  Serial.printf("  HP -> Elektroda %d\n", CH_HP);
  Serial.printf("  LP -> Elektroda %d\n", CH_LP);
  Serial.println("==============================================\n");
  
  Wire.beginTransmission(AD5933_ADDR);
  if (Wire.endTransmission() == 0) {
    Serial.println("[INFO] Modul AD5933 terdeteksi!");
  } else {
    Serial.println("[ERROR] Modul AD5933 TIDAK terdeteksi.");
    while(1);
  }

  // 1. Reset
  ad_write(REG_CTRL_L, CMD_RESET);
  delay(10);
  ad_write(REG_CTRL_L, 0x00);
  
  // 2. Masuk Standby
  ad_write(REG_CTRL_H, CMD_STANDBY | CTRL_PGA1);
  delay(10);
  
  // 3. Set Frekuensi Start
  write_freq(TARGET_FREQ);
  
  // 4. Increment frekuensi = 0 (kita hanya tes 1 frekuensi)
  ad_write(REG_INC_H, 0);
  ad_write(REG_INC_M, 0);
  ad_write(REG_INC_L, 0);
  ad_write(REG_NINC_H, 0);
  ad_write(REG_NINC_L, 0);
  
  // 5. Settling Cycles
  ad_write(REG_SETT_H, 0x00);
  ad_write(REG_SETT_L, 0x0F); // 15 cycles
}

void loop() {
  Serial.println("----------------------------------------------");
  Serial.printf("Mengaktifkan Jalur MUX (HC=%d, LC=%d, HP=%d, LP=%d)...\n", CH_HC, CH_LC, CH_HP, CH_LP);
  
  // Aktifkan Multiplexer sesuai Channel
  set_mux(MUX_HC, CH_HC);
  set_mux(MUX_LC, CH_LC);
  set_mux(MUX_HP, CH_HP);
  set_mux(MUX_LP, CH_LP);
  delay(10); // Beri waktu MUX untuk stabil (settling)
  
  Serial.println("Membaca impedansi pada elektroda...");
  
  // 6. Initialize Start Frequency
  ad_write(REG_CTRL_H, CMD_INIT_FREQ | CTRL_PGA1);
  delay(20); // Tunggu settling time AD5933
  
  // 7. Start Frequency Sweep (baca ADC dan mulai DFT)
  ad_write(REG_CTRL_H, CMD_START_SWEEP | CTRL_PGA1);
  
  // 8. Polling bit Status untuk Data Valid
  bool valid_data = false;
  uint32_t t0 = millis();
  while(millis() - t0 < 500) {
    if (ad_read(REG_STATUS) & 0x02) { // Mengecek bit 1 (Valid Real/Imag Data)
      valid_data = true;
      break;
    }
    delay(5);
  }
  
  // 9. Evaluasi hasil ADC (DFT)
  if (valid_data) {
    int16_t real = (ad_read(REG_REAL_H) << 8) | ad_read(REG_REAL_L);
    int16_t imag = (ad_read(REG_IMAG_H) << 8) | ad_read(REG_IMAG_L);
    
    double mag = sqrt(pow((double)real, 2) + pow((double)imag, 2));
    
    Serial.println("[STATUS] Pembacaan ADC via MUX BERHASIL!");
    Serial.printf("[HASIL]  Nilai Real : %d\n", real);
    Serial.printf("[HASIL]  Nilai Imag : %d\n", imag);
    Serial.printf("[HASIL]  Magnitude  : %.2f\n", mag);
    
    if (mag > 10.0) {
      Serial.println("[KESIMPULAN] Resistor terdeteksi. Sinyal berhasil lewat MUX HC/LC -> Resistor -> MUX HP/LP -> ADC.");
    } else {
      Serial.println("[KESIMPULAN] Magnitude sangat kecil. Apakah MUX belum aktif / kabel elektroda terputus?");
    }
    
    // Matikan output (Standby) untuk menghemat daya
    ad_write(REG_CTRL_H, CMD_STANDBY | CTRL_PGA1);
    
  } else {
    Serial.println("[STATUS] Pembacaan GAGAL / TIMEOUT!");
    Serial.println("[KESIMPULAN] ADC / DSP pada AD5933 tidak merespon.");
  }
  
  delay(3000); // Ulangi pembacaan setiap 3 detik
}
