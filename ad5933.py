"""
ad5933.py
=========
Driver MicroPython untuk AD5933 Network Analyzer (Impedance Analyzer)
menggunakan antarmuka I2C pada ESP32-S3.

Wiring (AD5933 ke ESP32-S3):
  AD5933 VDD  -> ESP32-S3 3.3V
  AD5933 GND  -> ESP32-S3 GND
  AD5933 SDA  -> GPIO 8  (atau sesuai konfigurasi)
  AD5933 SCL  -> GPIO 9  (atau sesuai konfigurasi)
  AD5933 VOUT -[R_cal/DUT]- AD5933 VIN

Catatan:
  - MCLK internal = 16.776 MHz (default)
  - Rumus frekuensi: freq_code = (freq / (MCLK / 4)) * 2^27
  - Alamat I2C default: 0x0D

Referensi: AD5933 Datasheet - Analog Devices
MicroPython machine.I2C docs: https://docs.micropython.org/en/latest/library/machine.I2C.html
"""

import time
import math

# Coba import machine (MicroPython), fallback mode simulasi
try:
    from machine import I2C, Pin
    import utime as time   # MicroPython punya utime
    _MICROPYTHON = True
except ImportError:
    import time as _time_pc
    _MICROPYTHON = False   # Berjalan di PC biasa (simulasi)

    # ── Compatibility shim: tirukan API utime MicroPython di PC ──────────────
    class _TimeCompat:
        """Wrapper agar kode MicroPython bisa jalan di PC tanpa ubah kode."""
        @staticmethod
        def sleep_ms(ms):        _time_pc.sleep(ms / 1000)
        @staticmethod
        def sleep_us(us):        _time_pc.sleep(us / 1_000_000)
        @staticmethod
        def ticks_ms():          return int(_time_pc.time() * 1000)
        @staticmethod
        def ticks_us():          return int(_time_pc.time() * 1_000_000)
        @staticmethod
        def ticks_add(t, d):     return t + d
        @staticmethod
        def ticks_diff(end, now): return end - now

    time = _TimeCompat()


# ─── Konstanta Alamat I2C ────────────────────────────────────────────────────
AD5933_ADDR = 0x0D

# ─── Alamat Register ─────────────────────────────────────────────────────────
REG_CTRL_HIGH    = 0x80   # Control Register D15–D8
REG_CTRL_LOW     = 0x81   # Control Register D7–D0
REG_FREQ_START_H = 0x82   # Start Frequency [23:16]
REG_FREQ_START_M = 0x83   # Start Frequency [15:8]
REG_FREQ_START_L = 0x84   # Start Frequency [7:0]
REG_FREQ_INC_H   = 0x85   # Frequency Increment [23:16]
REG_FREQ_INC_M   = 0x86   # Frequency Increment [15:8]
REG_FREQ_INC_L   = 0x87   # Frequency Increment [7:0]
REG_NUM_INC_H    = 0x88   # Number of Increments [8]
REG_NUM_INC_L    = 0x89   # Number of Increments [7:0]
REG_SETTLING_H   = 0x8A   # Settling Time Cycles [10:8]
REG_SETTLING_L   = 0x8B   # Settling Time Cycles [7:0]
REG_STATUS       = 0x8F   # Status Register
REG_TEMP_H       = 0x92   # Temperature Data MSB
REG_TEMP_L       = 0x93   # Temperature Data LSB
REG_REAL_H       = 0x94   # Real Data [15:8]
REG_REAL_L       = 0x95   # Real Data [7:0]
REG_IMAG_H       = 0x96   # Imaginary Data [15:8]
REG_IMAG_L       = 0x97   # Imaginary Data [7:0]

# ─── Perintah Control Register ───────────────────────────────────────────────
CTRL_INIT_START_FREQ  = 0x10
CTRL_START_FREQ_SWEEP = 0x20
CTRL_INCREMENT_FREQ   = 0x30
CTRL_REPEAT_FREQ      = 0x40
CTRL_MEASURE_TEMP     = 0x90
CTRL_POWER_DOWN       = 0xA0
CTRL_STANDBY          = 0xB0

# ─── Tegangan Eksitasi Output ─────────────────────────────────────────────────
VOLTAGE_2Vpp    = 0x00
VOLTAGE_1Vpp    = 0x06
VOLTAGE_400mVpp = 0x04
VOLTAGE_200mVpp = 0x02

# ─── PGA Gain ─────────────────────────────────────────────────────────────────
PGA_GAIN_X1 = 0x01
PGA_GAIN_X5 = 0x00

# ─── Status Bits ──────────────────────────────────────────────────────────────
STATUS_TEMP_VALID  = 0x01
STATUS_DATA_VALID  = 0x02
STATUS_SWEEP_DONE  = 0x04

# ─── Clock ────────────────────────────────────────────────────────────────────
MCLK_INTERNAL_HZ = 16_776_000   # 16.776 MHz
CLK_INTERNAL     = 0x00
CLK_EXTERNAL     = 0x08


class AD5933Error(Exception):
    pass


class AD5933:
    """
    Driver AD5933 untuk MicroPython (ESP32-S3).

    Contoh:
        from ad5933 import AD5933
        ad = AD5933(sda_pin=8, scl_pin=9)
        ad.reset()
        ad.set_frequency(50_000)
        ad.calibrate(R_cal=10_000)
        Z, phase = ad.measure_impedance()
        print("Z =", Z, "Ohm")
        ad.power_down()
    """

    def __init__(
        self,
        sda_pin: int = 8,
        scl_pin: int = 9,
        i2c_freq: int = 400_000,
        i2c_id: int = 0,
        address: int = AD5933_ADDR,
        mclk_hz: int = MCLK_INTERNAL_HZ,
        voltage_range=VOLTAGE_2Vpp,
        pga_gain=PGA_GAIN_X1,
        settling_cycles: int = 10,
        simulate: bool = False,
    ):
        """
        Args:
            sda_pin       : Nomor GPIO untuk SDA (default 8).
            scl_pin       : Nomor GPIO untuk SCL (default 9).
            i2c_freq      : Kecepatan I2C Hz (default 400 kHz).
            i2c_id        : ID hardware I2C ESP32 (0 atau 1).
            address       : Alamat I2C chip AD5933 (default 0x0D).
            mclk_hz       : Frekuensi clock chip (default internal 16.776 MHz).
            voltage_range : Tegangan eksitasi VOUT (VOLTAGE_*).
            pga_gain      : Gain PGA (PGA_GAIN_X1 atau PGA_GAIN_X5).
            settling_cycles: Jumlah siklus settling.
            simulate      : True = mode simulasi tanpa hardware.
        """
        self.address       = address
        self.mclk_hz       = mclk_hz
        self.voltage_range = voltage_range
        self.pga_gain      = pga_gain
        self.settling_cycles = settling_cycles
        self.simulate      = simulate

        self._gain_factor    = None
        self._start_freq_hz  = 0
        self._freq_inc_hz    = 0
        self._num_increments = 0

        # Byte dasar REG_CTRL_HIGH (tanpa perintah)
        self._ctrl_high_base = (voltage_range << 1) | pga_gain

        if simulate:
            self._i2c = None
            print("[AD5933] Mode SIMULASI — tidak ada hardware.")
        elif not _MICROPYTHON:
            raise AD5933Error(
                "Bukan MicroPython! Gunakan simulate=True untuk tes di PC."
            )
        else:
            # Inisialisasi I2C hardware ESP32-S3
            self._i2c = I2C(
                i2c_id,
                sda=Pin(sda_pin),
                scl=Pin(scl_pin),
                freq=i2c_freq,
            )
            # Cek apakah chip terdeteksi
            devices = self._i2c.scan()
            if address not in devices:
                raise AD5933Error(
                    f"AD5933 tidak ditemukan di bus I2C! "
                    f"Periksa wiring SDA(GPIO{sda_pin}) SCL(GPIO{scl_pin}). "
                    f"Perangkat terdeteksi: {[hex(d) for d in devices]}"
                )
            print(f"[AD5933] Chip ditemukan di 0x{address:02X} ✓")

    # ──────────────────────────────────────────────────────────────────────────
    # I2C tingkat rendah (MicroPython machine.I2C)
    # ──────────────────────────────────────────────────────────────────────────

    def _write_reg(self, reg: int, value: int):
        """Tulis 1 byte ke register via I2C."""
        if self.simulate:
            return
        # MicroPython: writeto_mem(addr, register, data_bytes)
        self._i2c.writeto_mem(self.address, reg, bytes([value & 0xFF]))

    def _read_reg(self, reg: int) -> int:
        """Baca 1 byte dari register via I2C."""
        if self.simulate:
            return 0x00
        # MicroPython: readfrom_mem(addr, register, nbytes)
        data = self._i2c.readfrom_mem(self.address, reg, 1)
        return data[0]

    def _read_reg16_signed(self, reg_high: int) -> int:
        """Baca 2 byte berurutan sebagai signed 16-bit integer."""
        if self.simulate:
            # Nilai acak untuk simulasi
            import random
            return random.randint(-10000, 10000)
        data = self._i2c.readfrom_mem(self.address, reg_high, 2)
        raw = (data[0] << 8) | data[1]
        if raw >= 0x8000:
            raw -= 0x10000
        return raw

    # ──────────────────────────────────────────────────────────────────────────
    # Konversi Frekuensi
    # ──────────────────────────────────────────────────────────────────────────

    def _freq_to_code(self, freq_hz: float) -> int:
        """
        Konversi Hz → 24-bit frequency code.
        Rumus dari datasheet: code = (freq / (MCLK/4)) × 2^27
        """
        code = int(round((freq_hz / (self.mclk_hz / 4)) * (2 ** 27)))
        return code & 0xFFFFFF

    def _set_freq_register(self, reg_h: int, freq_hz: float):
        """Tulis frekuensi ke 3 register berurutan (24 bit)."""
        code = self._freq_to_code(freq_hz)
        self._write_reg(reg_h,     (code >> 16) & 0xFF)
        self._write_reg(reg_h + 1, (code >> 8)  & 0xFF)
        self._write_reg(reg_h + 2,  code        & 0xFF)

    # ──────────────────────────────────────────────────────────────────────────
    # Kirim Perintah
    # ──────────────────────────────────────────────────────────────────────────

    def _send_command(self, cmd: int):
        self._write_reg(REG_CTRL_HIGH, cmd | self._ctrl_high_base)

    # ──────────────────────────────────────────────────────────────────────────
    # Konfigurasi
    # ──────────────────────────────────────────────────────────────────────────

    def configure_sweep(
        self,
        start_freq_hz: float,
        freq_inc_hz: float = 0,
        num_increments: int = 0,
    ):
        """
        Atur parameter frequency sweep.

        Args:
            start_freq_hz  : Frekuensi awal (Hz).
            freq_inc_hz    : Kenaikan per langkah (Hz).
            num_increments : Jumlah langkah (maks 511).
        """
        if num_increments > 511:
            raise AD5933Error("num_increments maksimum 511.")

        self._start_freq_hz  = start_freq_hz
        self._freq_inc_hz    = freq_inc_hz
        self._num_increments = num_increments

        self._set_freq_register(REG_FREQ_START_H, start_freq_hz)
        self._set_freq_register(REG_FREQ_INC_H,   freq_inc_hz)

        self._write_reg(REG_NUM_INC_H, (num_increments >> 8) & 0x01)
        self._write_reg(REG_NUM_INC_L,  num_increments       & 0xFF)

        self._write_reg(REG_SETTLING_H, (self.settling_cycles >> 8) & 0x07)
        self._write_reg(REG_SETTLING_L,  self.settling_cycles       & 0xFF)

    def set_frequency(self, freq_hz: float):
        """Shortcut: atur single-frequency (tanpa sweep)."""
        self.configure_sweep(
            start_freq_hz=freq_hz,
            freq_inc_hz=0,
            num_increments=0,
        )

    # ──────────────────────────────────────────────────────────────────────────
    # Kontrol Operasi
    # ──────────────────────────────────────────────────────────────────────────

    def reset(self):
        """Reset chip ke kondisi awal (standby + clock internal)."""
        self._write_reg(REG_CTRL_HIGH, CTRL_STANDBY | self._ctrl_high_base)
        self._write_reg(REG_CTRL_LOW,  CLK_INTERNAL)
        time.sleep_ms(1)

    def power_down(self):
        """Matikan chip (power-down mode)."""
        self._send_command(CTRL_POWER_DOWN)

    def standby(self):
        """Chip ke mode standby."""
        self._send_command(CTRL_STANDBY)

    def start_sweep(self):
        """
        Mulai pengukuran. Urutan wajib sesuai datasheet:
        Standby → Init Start Freq → Start Freq Sweep
        """
        self._send_command(CTRL_STANDBY)
        time.sleep_ms(1)
        self._send_command(CTRL_INIT_START_FREQ)
        time.sleep_ms(1)
        self._send_command(CTRL_START_FREQ_SWEEP)  # ← sinyal VOUT aktif

    def increment_frequency(self):
        self._send_command(CTRL_INCREMENT_FREQ)

    # ──────────────────────────────────────────────────────────────────────────
    # Status & Data
    # ──────────────────────────────────────────────────────────────────────────

    def get_status(self) -> int:
        return self._read_reg(REG_STATUS)

    def wait_for_data(self, timeout_ms: int = 1000) -> bool:
        """Tunggu data valid. Return True jika berhasil, False jika timeout."""
        if self.simulate:
            return True
        t_end = time.ticks_add(time.ticks_ms(), timeout_ms)
        while time.ticks_diff(t_end, time.ticks_ms()) > 0:
            if self.get_status() & STATUS_DATA_VALID:
                return True
            time.sleep_ms(1)
        return False

    def read_raw(self):
        """Baca nilai Real dan Imaginary mentah dari chip."""
        real = self._read_reg16_signed(REG_REAL_H)
        imag = self._read_reg16_signed(REG_IMAG_H)
        return real, imag

    # ──────────────────────────────────────────────────────────────────────────
    # Kalibrasi
    # ──────────────────────────────────────────────────────────────────────────

    def calibrate(self, R_cal: float, averages: int = 5) -> float:
        """
        Kalibrasi menggunakan resistor referensi.
        Pasang R_cal antara VOUT dan VIN sebelum memanggil ini.

        Args:
            R_cal    : Nilai resistor kalibrasi (Ohm), mis. 10000 untuk 10 kΩ.
            averages : Jumlah rata-rata pengukuran.
        """
        magnitudes = []
        for _ in range(averages):
            self.start_sweep()
            if not self.wait_for_data():
                raise AD5933Error("Timeout saat kalibrasi.")
            real, imag = self.read_raw()
            magnitudes.append(math.sqrt(real**2 + imag**2))

        avg_mag = sum(magnitudes) / len(magnitudes)
        if avg_mag == 0:
            raise AD5933Error("Magnitude nol — periksa kabel VOUT-VIN.")

        self._gain_factor = 1.0 / (avg_mag * R_cal)
        print("[AD5933] Kalibrasi OK | R_cal={} Ohm | gain_factor={:.4e}".format(
            R_cal, self._gain_factor
        ))
        return self._gain_factor

    # ──────────────────────────────────────────────────────────────────────────
    # Pengukuran Impedansi
    # ──────────────────────────────────────────────────────────────────────────

    def measure_impedance(self, averages: int = 1):
        """
        Ukur impedansi. calibrate() harus dipanggil dulu.

        Returns:
            (Z_ohm, phase_deg)
        """
        if self._gain_factor is None:
            raise AD5933Error("Panggil calibrate() dulu!")

        reals, imags = [], []
        for _ in range(averages):
            self.start_sweep()
            if not self.wait_for_data():
                raise AD5933Error("Timeout saat pengukuran.")
            r, im = self.read_raw()
            reals.append(r)
            imags.append(im)

        real_avg = sum(reals)  / len(reals)
        imag_avg = sum(imags)  / len(imags)
        mag      = math.sqrt(real_avg**2 + imag_avg**2)

        if mag == 0:
            return float("inf"), 0.0

        Z         = 1.0 / (self._gain_factor * mag)
        phase_deg = math.degrees(math.atan2(imag_avg, real_avg))
        return Z, phase_deg

    # ──────────────────────────────────────────────────────────────────────────
    # Frequency Sweep
    # ──────────────────────────────────────────────────────────────────────────

    def run_sweep(self):
        """
        Jalankan sweep penuh sesuai configure_sweep().

        Returns:
            list of (freq_hz, Z_ohm, phase_deg)
        """
        if self._gain_factor is None:
            raise AD5933Error("Panggil calibrate() dulu!")

        results = []
        self.start_sweep()
        freq = self._start_freq_hz

        for i in range(self._num_increments + 1):
            if not self.wait_for_data():
                raise AD5933Error("Timeout di titik ke-{}".format(i))

            real, imag = self.read_raw()
            mag = math.sqrt(real**2 + imag**2)
            Z   = 1.0 / (self._gain_factor * mag) if mag > 0 else float("inf")
            ph  = math.degrees(math.atan2(imag, real))
            results.append((freq, Z, ph))

            if i < self._num_increments:
                self.increment_frequency()
                freq += self._freq_inc_hz

        return results

    # ──────────────────────────────────────────────────────────────────────────
    # Suhu
    # ──────────────────────────────────────────────────────────────────────────

    def measure_temperature(self) -> float:
        """Baca suhu chip internal (°C)."""
        self._send_command(CTRL_MEASURE_TEMP)
        if self.simulate:
            return 25.0
        t_end = time.ticks_add(time.ticks_ms(), 1000)
        while time.ticks_diff(t_end, time.ticks_ms()) > 0:
            if self.get_status() & STATUS_TEMP_VALID:
                break
            time.sleep_ms(1)
        hi  = self._read_reg(REG_TEMP_H)
        lo  = self._read_reg(REG_TEMP_L)
        raw = ((hi & 0x1F) << 8) | lo
        if hi & 0x10:
            raw -= 8192
        return raw / 32.0

    # ──────────────────────────────────────────────────────────────────────────
    # Scan I2C (utilitas debug)
    # ──────────────────────────────────────────────────────────────────────────

    def scan_i2c(self):
        """Tampilkan semua perangkat I2C yang terdeteksi di bus."""
        if self.simulate or not _MICROPYTHON:
            print("[I2C Scan] Mode simulasi — tidak ada scan nyata.")
            return []
        devices = self._i2c.scan()
        print("[I2C Scan] Ditemukan: {}".format([hex(d) for d in devices]))
        return devices
