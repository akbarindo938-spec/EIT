"""
main.py — AD5933 Oscilloscope Test untuk ESP32-S3
==================================================
Upload HANYA file ini ke ESP32-S3, langsung jalan otomatis.

Wiring ESP32-S3 → AD5933:
  GPIO 8  (SDA) → AD5933 SDA
  GPIO 9  (SCL) → AD5933 SCL
  GND           → AD5933 GND
  5V / 3.3V     → AD5933 VCC  (sesuai modul)

Osiloskop:
  Merah → pin tengah SMA "DDS-OUT"
  Hitam → ring luar SMA "DDS-OUT" (GND)
"""

# ═══════════════════════════════════════════════════════
#  KONFIGURASI — SESUAIKAN DI SINI
# ═══════════════════════════════════════════════════════
SDA_PIN        = 8        # GPIO SDA ESP32-S3
SCL_PIN        = 9        # GPIO SCL ESP32-S3
TARGET_FREQ_HZ = 50_000   # Frekuensi output: 50 kHz
# ═══════════════════════════════════════════════════════


# ── Import platform ────────────────────────────────────
try:
    from machine import I2C, Pin
    import utime as time
    _MP = True
except ImportError:
    import time as _t
    _MP = False
    class _TC:
        sleep_ms  = staticmethod(lambda ms: _t.sleep(ms/1000))
        ticks_ms  = staticmethod(lambda: int(_t.time()*1000))
        ticks_add = staticmethod(lambda t,d: t+d)
        ticks_diff= staticmethod(lambda e,n: e-n)
    time = _TC()

import math


# ═══════════════════════════════════════════════════════
#  DRIVER AD5933
# ═══════════════════════════════════════════════════════

# Alamat & Register
AD5933_ADDR      = 0x0D
REG_CTRL_HIGH    = 0x80
REG_CTRL_LOW     = 0x81
REG_FREQ_START_H = 0x82
REG_FREQ_INC_H   = 0x85
REG_NUM_INC_H    = 0x88
REG_NUM_INC_L    = 0x89
REG_SETTLING_H   = 0x8A
REG_SETTLING_L   = 0x8B
REG_STATUS       = 0x8F
REG_TEMP_H       = 0x92
REG_TEMP_L       = 0x93
REG_REAL_H       = 0x94
REG_IMAG_H       = 0x96

# Perintah Control Register
CTRL_INIT_START_FREQ  = 0x10
CTRL_START_FREQ_SWEEP = 0x20
CTRL_INCREMENT_FREQ   = 0x30
CTRL_MEASURE_TEMP     = 0x90
CTRL_POWER_DOWN       = 0xA0
CTRL_STANDBY          = 0xB0

# Tegangan & Gain
VOLTAGE_2Vpp    = 0x00
VOLTAGE_1Vpp    = 0x06
VOLTAGE_400mVpp = 0x04
VOLTAGE_200mVpp = 0x02
PGA_GAIN_X1     = 0x01
PGA_GAIN_X5     = 0x00
CLK_INTERNAL    = 0x00
MCLK_HZ         = 16_776_000

# Status bits
STATUS_DATA_VALID = 0x02
STATUS_TEMP_VALID = 0x01


class AD5933Error(Exception):
    pass


class AD5933:
    def __init__(self, sda_pin=8, scl_pin=9, i2c_id=0,
                 i2c_freq=400_000, address=AD5933_ADDR,
                 voltage=VOLTAGE_2Vpp, gain=PGA_GAIN_X1,
                 settling=10, simulate=False):

        self.address  = address
        self.simulate = simulate
        self._ctrl_base = (voltage << 1) | gain
        self._settling  = settling
        self._gain_factor = None
        self._start_hz = 0
        self._inc_hz   = 0
        self._n_inc    = 0

        if simulate:
            self._i2c = None
            print("[AD5933] SIMULASI aktif")
        elif not _MP:
            raise AD5933Error("Bukan MicroPython! Gunakan simulate=True.")
        else:
            self._i2c = I2C(i2c_id, sda=Pin(sda_pin),
                            scl=Pin(scl_pin), freq=i2c_freq)
            devs = self._i2c.scan()
            if address not in devs:
                raise AD5933Error(
                    "AD5933 tidak terdeteksi! "
                    "Perangkat ditemukan: {}".format([hex(d) for d in devs])
                )
            print("[AD5933] Chip ditemukan di 0x{:02X} OK".format(address))

    # ── I2C rendah ────────────────────────────────────
    def _wr(self, reg, val):
        if self.simulate: return
        self._i2c.writeto_mem(self.address, reg, bytes([val & 0xFF]))

    def _rd(self, reg):
        if self.simulate: return 0x00
        return self._i2c.readfrom_mem(self.address, reg, 1)[0]

    def _rd16s(self, reg):
        if self.simulate:
            import random; return random.randint(-8000, 8000)
        d = self._i2c.readfrom_mem(self.address, reg, 2)
        v = (d[0] << 8) | d[1]
        return v - 0x10000 if v >= 0x8000 else v

    # ── Frekuensi ──────────────────────────────────────
    def _freq_code(self, hz):
        return int(round((hz / (MCLK_HZ / 4)) * (2**27))) & 0xFFFFFF

    def _set_freq_reg(self, reg, hz):
        c = self._freq_code(hz)
        self._wr(reg,     (c >> 16) & 0xFF)
        self._wr(reg + 1, (c >> 8)  & 0xFF)
        self._wr(reg + 2,  c        & 0xFF)

    # ── Konfigurasi ────────────────────────────────────
    def set_frequency(self, hz):
        self._start_hz = hz; self._inc_hz = 0; self._n_inc = 0
        self._set_freq_reg(REG_FREQ_START_H, hz)
        self._set_freq_reg(REG_FREQ_INC_H,   0)
        self._wr(REG_NUM_INC_H, 0); self._wr(REG_NUM_INC_L, 0)
        self._wr(REG_SETTLING_H, (self._settling >> 8) & 0x07)
        self._wr(REG_SETTLING_L,  self._settling & 0xFF)

    def configure_sweep(self, start_hz, inc_hz=0, n_inc=0):
        if n_inc > 511: raise AD5933Error("n_inc maks 511")
        self._start_hz = start_hz; self._inc_hz = inc_hz; self._n_inc = n_inc
        self._set_freq_reg(REG_FREQ_START_H, start_hz)
        self._set_freq_reg(REG_FREQ_INC_H,   inc_hz)
        self._wr(REG_NUM_INC_H, (n_inc >> 8) & 0x01)
        self._wr(REG_NUM_INC_L,  n_inc & 0xFF)
        self._wr(REG_SETTLING_H, (self._settling >> 8) & 0x07)
        self._wr(REG_SETTLING_L,  self._settling & 0xFF)

    # ── Perintah ───────────────────────────────────────
    def _cmd(self, cmd):
        self._wr(REG_CTRL_HIGH, cmd | self._ctrl_base)

    def reset(self):
        self._wr(REG_CTRL_HIGH, CTRL_STANDBY | self._ctrl_base)
        self._wr(REG_CTRL_LOW,  CLK_INTERNAL)
        time.sleep_ms(2)

    def power_down(self):
        self._cmd(CTRL_POWER_DOWN)

    def start_output(self):
        """Hanya keluarkan sinyal DDS di VOUT — tanpa mulai ADC measurement."""
        self._cmd(CTRL_STANDBY)
        time.sleep_ms(2)
        self._cmd(CTRL_INIT_START_FREQ)   # ← VOUT aktif di sini

    def start_sweep(self):
        """Keluarkan sinyal DAN mulai measurement."""
        self._cmd(CTRL_STANDBY)
        time.sleep_ms(1)
        self._cmd(CTRL_INIT_START_FREQ)
        time.sleep_ms(1)
        self._cmd(CTRL_START_FREQ_SWEEP)

    def increment_freq(self):
        self._cmd(CTRL_INCREMENT_FREQ)

    # ── Status & Data ──────────────────────────────────
    def status(self):
        return self._rd(REG_STATUS)

    def wait_data(self, timeout_ms=1000):
        if self.simulate: return True
        end = time.ticks_add(time.ticks_ms(), timeout_ms)
        while time.ticks_diff(end, time.ticks_ms()) > 0:
            if self.status() & STATUS_DATA_VALID: return True
            time.sleep_ms(1)
        return False

    def read_raw(self):
        return self._rd16s(REG_REAL_H), self._rd16s(REG_IMAG_H)

    # ── Suhu ───────────────────────────────────────────
    def temperature(self):
        self._cmd(CTRL_MEASURE_TEMP)
        if self.simulate: return 25.0
        end = time.ticks_add(time.ticks_ms(), 1000)
        while time.ticks_diff(end, time.ticks_ms()) > 0:
            if self.status() & STATUS_TEMP_VALID: break
            time.sleep_ms(1)
        hi = self._rd(REG_TEMP_H); lo = self._rd(REG_TEMP_L)
        raw = ((hi & 0x1F) << 8) | lo
        if hi & 0x10: raw -= 8192
        return raw / 32.0

    # ── Kalibrasi & Ukur ──────────────────────────────
    def calibrate(self, R_cal, avg=5):
        mags = []
        for _ in range(avg):
            self.start_sweep()
            if not self.wait_data(): raise AD5933Error("Timeout kalibrasi")
            r, im = self.read_raw()
            mags.append(math.sqrt(r*r + im*im))
        avg_mag = sum(mags) / len(mags)
        if avg_mag == 0: raise AD5933Error("Magnitude nol")
        self._gain_factor = 1.0 / (avg_mag * R_cal)
        print("[AD5933] Kalibrasi OK | gf={:.4e}".format(self._gain_factor))
        return self._gain_factor

    def measure(self, avg=1):
        if not self._gain_factor: raise AD5933Error("Panggil calibrate() dulu")
        rs, ims = [], []
        for _ in range(avg):
            self.start_sweep()
            if not self.wait_data(): raise AD5933Error("Timeout ukur")
            r, im = self.read_raw(); rs.append(r); ims.append(im)
        ra = sum(rs)/len(rs); ia = sum(ims)/len(ims)
        mag = math.sqrt(ra*ra + ia*ia)
        if mag == 0: return float("inf"), 0.0
        return 1.0/(self._gain_factor*mag), math.degrees(math.atan2(ia, ra))

    def scan_i2c(self):
        if self.simulate or not _MP:
            print("[I2C Scan] Simulasi — skip"); return []
        d = self._i2c.scan()
        print("[I2C Scan] {}".format([hex(x) for x in d])); return d


# ═══════════════════════════════════════════════════════
#  SCRIPT UJI OSILOSKOP
# ═══════════════════════════════════════════════════════

def periode_str(hz):
    T = 1_000_000 / hz
    return "{:.2f} ms".format(T/1000) if T >= 1000 else "{:.2f} us".format(T)

def main():
    print()
    print("=" * 50)
    print("  AD5933 - UJI SINYAL OSILOSKOP")
    print("  Platform: {}".format("ESP32-S3" if _MP else "Simulasi PC"))
    print("=" * 50)
    print()
    print("  Wiring:")
    print("  ESP32-S3 GPIO{} -> AD5933 SDA".format(SDA_PIN))
    print("  ESP32-S3 GPIO{} -> AD5933 SCL".format(SCL_PIN))
    print("  ESP32-S3 5V/3V3 -> AD5933 VCC")
    print("  ESP32-S3 GND    -> AD5933 GND")
    print()
    print("  Osiloskop:")
    print("  Merah -> pin tengah SMA DDS-OUT")
    print("  Hitam -> ring luar SMA DDS-OUT (GND)")
    print()

    # Inisialisasi chip
    try:
        ad = AD5933(
            sda_pin=SDA_PIN,
            scl_pin=SCL_PIN,
            voltage=VOLTAGE_2Vpp,
            gain=PGA_GAIN_X1,
            settling=15,
            simulate=(not _MP),
        )
    except AD5933Error as e:
        print("[ERROR] {}".format(e))
        return

    # Suhu
    try:
        t = ad.temperature()
        print("[INFO] Suhu chip: {:.1f} C".format(t))
    except Exception:
        pass

    # Output sinyal terus-menerus
    print()
    print("=" * 50)
    print("  Output {} kHz di VOUT".format(TARGET_FREQ_HZ // 1000))
    print("  Periode : {}".format(periode_str(TARGET_FREQ_HZ)))
    fc = int(round((TARGET_FREQ_HZ / (MCLK_HZ / 4)) * (2**27))) & 0xFFFFFF
    print("  FreqCode: 0x{:06X}".format(fc))
    print("=" * 50)
    print()
    print("  Setting Osiloskop:")
    print("  - Time/Div : {} (tampil 4 periode)".format(
        periode_str(TARGET_FREQ_HZ * 4).replace("us","µs")))
    print("  - Volt/Div : 500 mV atau 1 V")
    print("  - Coupling : AC")
    print("  - Trigger  : Auto")
    print()
    print("  Tekan Ctrl+C untuk berhenti")
    print()

    ad.reset()
    ad.set_frequency(TARGET_FREQ_HZ)
    ad.start_output()   # ← VOUT sekarang output sinyal 50 kHz

    count = 0
    try:
        while True:
            time.sleep_ms(1000)
            count += 1
            print("  [{}s] Sinyal {} kHz aktif di VOUT...".format(
                count, TARGET_FREQ_HZ // 1000))
    except KeyboardInterrupt:
        print()
        print("  Berhenti. Power-down chip.")
        ad.power_down()


main()
