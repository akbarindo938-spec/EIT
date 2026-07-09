"""
osiloskop_test.py
=================
Script untuk verifikasi sinyal VOUT AD5933 menggunakan osiloskop.

Apa yang dilakukan:
  - Output sinyal sinus 50 kHz TERUS-MENERUS di pin VOUT
  - Tidak melakukan pengukuran impedansi
  - Bisa ganti frekuensi tanpa restart

Cara pakai:
  1. Upload ke ESP32-S3
  2. Probe osiloskop ke pin VOUT AD5933
  3. Probe ground osiloskop ke GND
  4. Jalankan script ini
  5. Amati sinyal di osiloskop

Yang diharapkan di osiloskop:
  - Bentuk gelombang : SINUS
  - Frekuensi        : 50 kHz  (period = 20 us)
  - Amplitudo        : ~2 Vpp  (tergantung setting VOLTAGE_*)
  - Offset DC        : ~VDD/2 = ~1.65V (internal bias AD5933)
"""

try:
    from machine import I2C, Pin
    import utime as time
    _MP = True
except ImportError:
    import time as _t
    _MP = False
    class _TimeCompat:
        sleep_ms  = staticmethod(lambda ms: _t.sleep(ms/1000))
        sleep_us  = staticmethod(lambda us: _t.sleep(us/1_000_000))
        ticks_ms  = staticmethod(lambda: int(_t.time()*1000))
        ticks_add = staticmethod(lambda t, d: t+d)
        ticks_diff= staticmethod(lambda e, n: e-n)
    time = _TimeCompat()

import math
from ad5933 import (
    AD5933, AD5933Error,
    MCLK_INTERNAL_HZ,
    VOLTAGE_2Vpp, VOLTAGE_1Vpp, VOLTAGE_400mVpp, VOLTAGE_200mVpp,
    PGA_GAIN_X1, PGA_GAIN_X5,
    # Register & perintah langsung
    REG_CTRL_HIGH, REG_CTRL_LOW, REG_FREQ_START_H,
    CTRL_STANDBY, CTRL_INIT_START_FREQ, CTRL_POWER_DOWN,
    CLK_INTERNAL,
    AD5933_ADDR,
)

# ─── Konfigurasi ───────────────────────────────────────────────────────────────
SDA_PIN   = 8
SCL_PIN   = 9

# Frekuensi yang ingin diuji (bisa dibuat list untuk cek beberapa sekaligus)
FREK_LIST = [
    10_000,   # 10 kHz
    50_000,   # 50 kHz  ← target utama
    100_000,  # 100 kHz
]

VOLTAGE = VOLTAGE_2Vpp   # Ubah ke VOLTAGE_1Vpp / VOLTAGE_400mVpp / VOLTAGE_200mVpp
PGA     = PGA_GAIN_X1    # PGA_GAIN_X1 atau PGA_GAIN_X5

# ─── Fungsi Bantu ──────────────────────────────────────────────────────────────

def hitung_periode(freq_hz):
    """Konversi frekuensi ke periode untuk dibaca di osiloskop."""
    T_us = 1_000_000 / freq_hz
    if T_us >= 1000:
        return "{:.3f} ms".format(T_us / 1000)
    return "{:.2f} us".format(T_us)

def hitung_freq_code(freq_hz):
    code = int(round((freq_hz / (MCLK_INTERNAL_HZ / 4)) * (2**27)))
    return code & 0xFFFFFF


def output_sinyal_terus(ad, freq_hz):
    """
    Keluarkan sinyal sinus TERUS-MENERUS di VOUT pada frekuensi freq_hz.

    Menggunakan mode CTRL_INIT_START_FREQ:
    - DDS aktif, VOUT output sinyal
    - Tidak memulai pengukuran (ADC tidak jalan)
    - Lebih hemat untuk sekadar cek sinyal
    """
    ad.reset()
    ad.set_frequency(freq_hz)

    # Urutan: Standby → Init Start Freq (sinyal VOUT aktif)
    ad._write_reg(REG_CTRL_HIGH, CTRL_STANDBY | ad._ctrl_high_base)
    ad._write_reg(REG_CTRL_LOW,  CLK_INTERNAL)
    time.sleep_ms(2)
    ad._write_reg(REG_CTRL_HIGH, CTRL_INIT_START_FREQ | ad._ctrl_high_base)
    # ↑ Pada titik ini VOUT sudah output sinyal sinus freq_hz Hz


def info_osiloskop(freq_hz, voltage_setting):
    """Cetak setting osiloskop yang disarankan."""
    periode = hitung_periode(freq_hz)
    code    = hitung_freq_code(freq_hz)

    volt_labels = {
        VOLTAGE_2Vpp:    "2 Vpp (~1.0 V/div)",
        VOLTAGE_1Vpp:    "1 Vpp (~0.5 V/div)",
        VOLTAGE_400mVpp: "400 mVpp (~200 mV/div)",
        VOLTAGE_200mVpp: "200 mVpp (~100 mV/div)",
    }
    volt_str = volt_labels.get(voltage_setting, "?")

    print()
    print("=" * 50)
    print("  SETTING OSILOSKOP YANG DISARANKAN")
    print("=" * 50)
    print("  Probe ke   : VOUT AD5933")
    print("  Ground ke  : GND AD5933")
    print()
    print("  Frekuensi  : {} Hz ({} kHz)".format(freq_hz, freq_hz//1000))
    print("  Periode    : {}".format(periode))
    print("  Freq Code  : 0x{:06X}".format(code))
    print()
    print("  --- Setting Time/Div ---")
    T_us = 1_000_000 / freq_hz
    time_div_us = T_us / 4   # tampilkan ~4 periode dalam layar
    if time_div_us >= 1000:
        print("  Time/Div   : {:.2f} ms  (tampil ~4 periode)".format(
            time_div_us / 1000))
    else:
        print("  Time/Div   : {:.1f} us  (tampil ~4 periode)".format(
            time_div_us))

    print()
    print("  --- Setting Volt/Div ---")
    print("  Volt/Div   : {}".format(volt_str))
    print("  Coupling   : AC  (atau DC untuk lihat offset)")
    print("  Trigger    : Auto / Rising Edge / CH1")
    print()
    print("  --- Yang Diharapkan ---")
    print("  Bentuk     : SINUS (smooth)")
    print("  Offset DC  : ~1.65V (VDD/2, pakai coupling DC)")
    print("=" * 50)


# ─── Main ──────────────────────────────────────────────────────────────────────

def main():
    print()
    print("=" * 50)
    print("  AD5933 — UJI SINYAL DENGAN OSILOSKOP")
    print("  Platform: {}".format("ESP32-S3" if _MP else "Simulasi PC"))
    print("=" * 50)
    print()
    print("  Wiring:")
    print("  ESP32-S3 GPIO{}  -> AD5933 SDA".format(SDA_PIN))
    print("  ESP32-S3 GPIO{}  -> AD5933 SCL".format(SCL_PIN))
    print("  AD5933 VOUT  -> Probe Osiloskop CH1")
    print("  AD5933 GND   -> Ground Osiloskop")
    print()

    # Inisialisasi
    try:
        ad = AD5933(
            sda_pin=SDA_PIN,
            scl_pin=SCL_PIN,
            voltage_range=VOLTAGE,
            pga_gain=PGA,
            settling_cycles=10,
            simulate=(not _MP),
        )
    except AD5933Error as e:
        print("[ERROR] {}".format(e))
        return

    # Uji setiap frekuensi dalam daftar
    for freq in FREK_LIST:
        print()
        print("-" * 50)
        print("  >>> Output {} kHz di VOUT...".format(freq // 1000))
        print("-" * 50)

        output_sinyal_terus(ad, freq)
        info_osiloskop(freq, VOLTAGE)

        print()
        print("  [Sinyal aktif selama 10 detik — amati osiloskop]")

        # Tahan selama 10 detik, chip terus output sinyal
        for i in range(10, 0, -1):
            print("  Sisa: {} detik...".format(i), end="\r")
            time.sleep_ms(1000)
        print()
        print("  Selesai untuk {} kHz".format(freq // 1000))

    # Setelah semua frekuensi selesai, output frekuensi utama terus-menerus
    print()
    print("=" * 50)
    print("  Mode LOOP: Output 50 kHz terus-menerus")
    print("  Tekan Ctrl+C untuk berhenti")
    print("=" * 50)

    output_sinyal_terus(ad, 50_000)
    info_osiloskop(50_000, VOLTAGE)

    try:
        count = 0
        while True:
            time.sleep_ms(1000)
            count += 1
            print("  [{}s] Sinyal 50 kHz aktif di VOUT...".format(count))
    except KeyboardInterrupt:
        print()
        print("  Dihentikan. Chip power-down.")
        ad.power_down()


main()
