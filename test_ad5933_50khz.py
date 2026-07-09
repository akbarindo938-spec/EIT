"""
test_ad5933_50khz.py
====================
Script uji AD5933 pada 50 kHz untuk ESP32-S3 (MicroPython).

Upload file ini + ad5933.py ke ESP32-S3 via Thonny atau mpremote.

Wiring ESP32-S3 ↔ AD5933:
  ESP32-S3 GPIO 8  (SDA) ── AD5933 SDA
  ESP32-S3 GPIO 9  (SCL) ── AD5933 SCL
  ESP32-S3 3.3V          ── AD5933 VDD
  ESP32-S3 GND           ── AD5933 GND
  AD5933 VOUT ──[R_cal 10kΩ]── AD5933 VIN   (untuk kalibrasi)

Cara jalankan:
  Di Thonny: buka file ini, tekan F5
  Via mpremote: mpremote run test_ad5933_50khz.py
  Mode simulasi di PC: python3 test_ad5933_50khz.py --simulate
"""

# Cek apakah berjalan di MicroPython atau PC biasa
try:
    from machine import I2C, Pin
    import utime as _time
    _MICROPYTHON = True
except ImportError:
    import time as _time
    _MICROPYTHON = False

import math
import sys

from ad5933 import (
    AD5933,
    AD5933Error,
    MCLK_INTERNAL_HZ,
    PGA_GAIN_X1,
    VOLTAGE_2Vpp,
)

# ─── Konfigurasi ──────────────────────────────────────────────────────────────

# Pin ESP32-S3 (ubah sesuai board kamu)
SDA_PIN = 8
SCL_PIN = 9

TARGET_FREQ_HZ  = 50_000    # 50 kHz
R_CAL_OHM       = 10_000    # Resistor kalibrasi 10 kΩ
SETTLING_CYCLES = 15

# Parameter sweep
SWEEP_START_HZ  = 45_000
SWEEP_INC_HZ    = 500
SWEEP_STEPS     = 20        # 45 kHz → 55 kHz

# ─── Utilitas ─────────────────────────────────────────────────────────────────

def sep(c="─", w=55):
    print(c * w)

def hdr(title):
    sep("═")
    print("  " + title)
    sep("═")

def sec(title):
    print()
    sep()
    print("  " + title)
    sep()

def fmt_z(Z, phase):
    if Z == float("inf"):
        return "Z = INF (open circuit)"
    if Z >= 1_000_000:
        return "Z = {:.3f} MOhm  ph = {:.2f} deg".format(Z / 1e6, phase)
    if Z >= 1_000:
        return "Z = {:.3f} kOhm  ph = {:.2f} deg".format(Z / 1e3, phase)
    return "Z = {:.3f} Ohm  ph = {:.2f} deg".format(Z, phase)


# ─── Tes ──────────────────────────────────────────────────────────────────────

def tes_koneksi(ad):
    sec("TES 1: Koneksi I2C")
    try:
        devs = ad.scan_i2c()
        st = ad.get_status()
        print("  Status Register : 0x{:02X}".format(st))
        print("  Alamat AD5933   : 0x{:02X}".format(ad.address))
        print("  SDA GPIO        : {}".format(SDA_PIN))
        print("  SCL GPIO        : {}".format(SCL_PIN))
        print("  [OK] Koneksi berhasil")
        return True
    except Exception as e:
        print("  [GAGAL] {}".format(e))
        return False


def tes_suhu(ad):
    sec("TES 2: Suhu Chip")
    try:
        t = ad.measure_temperature()
        print("  Suhu : {:.2f} C".format(t))
        if 10 <= t <= 85:
            print("  [OK] Normal")
        else:
            print("  [WARN] Di luar rentang normal 10-85 C")
        return True
    except Exception as e:
        print("  [GAGAL] {}".format(e))
        return False


def tes_kalibrasi(ad):
    sec("TES 3: Kalibrasi @ {} kHz".format(TARGET_FREQ_HZ // 1000))
    print("  R_cal = {} Ohm ({} kOhm)".format(R_CAL_OHM, R_CAL_OHM // 1000))
    print("  Pastikan R_cal terpasang antara VOUT dan VIN!")
    try:
        ad.reset()
        ad.set_frequency(TARGET_FREQ_HZ)
        gf = ad.calibrate(R_cal=R_CAL_OHM, averages=5)
        print("  Gain Factor : {:.4e}".format(gf))
        print("  [OK] Kalibrasi berhasil")
        return True
    except AD5933Error as e:
        print("  [GAGAL] {}".format(e))
        return False


def tes_single(ad):
    sec("TES 4: Pengukuran Single @ {} kHz (rata-rata 10x)".format(
        TARGET_FREQ_HZ // 1000))
    try:
        ad.set_frequency(TARGET_FREQ_HZ)
        Z, ph = ad.measure_impedance(averages=10)
        print("  Freq   : {} kHz".format(TARGET_FREQ_HZ // 1000))
        print("  {}".format(fmt_z(Z, ph)))

        # Estimasi komponen
        w = 2 * math.pi * TARGET_FREQ_HZ
        if abs(ph) > 5:
            if ph > 0:
                L = Z * math.sin(math.radians(ph)) / w
                R = Z * math.cos(math.radians(ph))
                print("  Estimasi: R={:.2f}Ohm + L={:.3f}uH".format(
                    R, L * 1e6))
            else:
                C = -1.0 / (w * Z * math.sin(math.radians(ph)))
                R = Z * math.cos(math.radians(ph))
                print("  Estimasi: R={:.2f}Ohm + C={:.3f}nF".format(
                    R, C * 1e9))
        else:
            print("  Estimasi: Resistif R={:.2f}Ohm".format(Z))

        print("  [OK] Pengukuran berhasil")
        return True
    except AD5933Error as e:
        print("  [GAGAL] {}".format(e))
        return False


def tes_sweep(ad):
    sec("TES 5: Frequency Sweep {} kHz > {} kHz, step {} Hz".format(
        SWEEP_START_HZ // 1000,
        (SWEEP_START_HZ + SWEEP_INC_HZ * SWEEP_STEPS) // 1000,
        SWEEP_INC_HZ))
    try:
        ad.reset()
        ad.configure_sweep(
            start_freq_hz=SWEEP_START_HZ,
            freq_inc_hz=SWEEP_INC_HZ,
            num_increments=SWEEP_STEPS,
        )
        ad.calibrate(R_cal=R_CAL_OHM, averages=3)

        results = ad.run_sweep()

        print("\n  {:>10}  {:>14}  {:>10}".format("Freq(kHz)", "|Z| (Ohm)", "Phase(deg)"))
        sep("-", 40)
        for freq, Z, ph in results:
            if Z >= 1000:
                zs = "{:.3f}k".format(Z / 1e3)
            else:
                zs = "{:.3f}".format(Z)
            print("  {:>10.2f}  {:>14}  {:>10.3f}".format(
                freq / 1e3, zs, ph))
        sep("-", 40)

        # Cari min/max
        valid = [(f, z, p) for f, z, p in results if z != float("inf")]
        if valid:
            mn = min(valid, key=lambda x: x[1])
            mx = max(valid, key=lambda x: x[1])
            print("  Z min: {} @ {:.2f} kHz".format(fmt_z(mn[1], mn[2]), mn[0]/1e3))
            print("  Z max: {} @ {:.2f} kHz".format(fmt_z(mx[1], mx[2]), mx[0]/1e3))

        print("  [OK] Sweep selesai ({} titik)".format(len(results)))
        return True
    except AD5933Error as e:
        print("  [GAGAL] {}".format(e))
        return False


def tes_powerdown(ad):
    sec("TES 6: Power-Down")
    try:
        ad.power_down()
        print("  [OK] Chip dimatikan")
        return True
    except Exception as e:
        print("  [GAGAL] {}".format(e))
        return False


# ─── Main ─────────────────────────────────────────────────────────────────────

def main():
    # Deteksi mode simulasi (argparse tidak ada di MicroPython)
    simulate = False
    if not _MICROPYTHON:
        simulate = "--simulate" in sys.argv

    hdr("AD5933 TEST SUITE | ESP32-S3 | 50 kHz")
    print("  Platform   : {}".format("ESP32-S3 MicroPython" if _MICROPYTHON else "PC Simulasi"))
    print("  SDA GPIO   : {}".format(SDA_PIN))
    print("  SCL GPIO   : {}".format(SCL_PIN))
    print("  Target Freq: {} kHz".format(TARGET_FREQ_HZ // 1000))
    print("  R_cal      : {} kOhm".format(R_CAL_OHM // 1000))
    print("  MCLK       : {:.3f} MHz".format(MCLK_INTERNAL_HZ / 1e6))

    # Hitung freq code untuk info
    fc = int(round((TARGET_FREQ_HZ / (MCLK_INTERNAL_HZ / 4)) * (2 ** 27)))
    print("  Freq code  : 0x{:06X} ({})".format(fc, fc))

    try:
        ad = AD5933(
            sda_pin=SDA_PIN,
            scl_pin=SCL_PIN,
            voltage_range=VOLTAGE_2Vpp,
            pga_gain=PGA_GAIN_X1,
            settling_cycles=SETTLING_CYCLES,
            simulate=simulate,
        )
    except AD5933Error as e:
        print("\n[ERROR] Inisialisasi gagal: {}".format(e))
        return

    hasil = {}

    hasil["Koneksi I2C"]    = tes_koneksi(ad)
    if not hasil["Koneksi I2C"]:
        print("\n[STOP] Koneksi gagal.")
        return

    hasil["Suhu Chip"]      = tes_suhu(ad)
    hasil["Kalibrasi"]      = tes_kalibrasi(ad)

    if not hasil["Kalibrasi"]:
        print("\n[STOP] Kalibrasi gagal.")
        ad.power_down()
        return

    hasil["Single 50kHz"]   = tes_single(ad)
    hasil["Freq Sweep"]     = tes_sweep(ad)
    hasil["Power-Down"]     = tes_powerdown(ad)

    # Ringkasan
    sec("RINGKASAN")
    semua_lulus = True
    for nama, ok in hasil.items():
        status = "LULUS" if ok else "GAGAL"
        print("  {:<25} {}".format(nama, status))
        if not ok:
            semua_lulus = False

    print()
    if semua_lulus:
        sep("═")
        print("  SEMUA TES LULUS - AD5933 OK di ESP32-S3")
        sep("═")
    else:
        sep("═")
        print("  ADA TES GAGAL - Cek wiring / hardware")
        sep("═")


# Jalankan
main()
