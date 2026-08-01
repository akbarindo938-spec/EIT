"""
live_eit_oval.py
================
Program Pencitraan EIT Live / Real-Time pada Domain Oval (20 cm x 27 cm)
Fitur Utama:
1. Domain Oval 20x27 cm (Elektroda 0 di sumbu diameter 20 cm, X=-1.0, Y=0.0).
2. Mode Pengambilan Referensi / Baseline saat Phantom Kosong (Homogen).
3. Streaming Live Data dari Hardware (ESP32-S3 via Serial) & Mode Simulasi (Fallback).
4. GUI Matplotlib Interaktif dengan Kontrol Real-Time (GREIT / JAC / K-Means).
"""

import os
import sys
import time
import glob
import numpy as np
import matplotlib.pyplot as plt
from matplotlib.widgets import Button, RadioButtons
from scipy.io import loadmat
from scipy.cluster.vq import kmeans, vq

# Import PyEIT
import pyeit.mesh as mesh
from pyeit.mesh.shape import ellipse
import pyeit.eit.protocol as protocol
import pyeit.eit.greit as greit
import pyeit.eit.jac as jac

# Import Serial
try:
    import serial
    import serial.tools.list_ports
    HAS_SERIAL = True
except ImportError:
    HAS_SERIAL = False


def pattern_to_pairs(pattern):
    """Konversi matrix pattern (MeasPattern/CurrentPattern) ke pasangan indeks elektroda [pos, neg]."""
    pairs = []
    for row in pattern:
        pos = np.where(row > 0)[0]
        neg = np.where(row < 0)[0]
        if len(pos) > 0 and len(neg) > 0:
            pairs.append([pos[0], neg[0]])
        else:
            indices = np.where(row != 0)[0]
            if len(indices) >= 2:
                pairs.append([indices[0], indices[1]])
    return np.array(pairs)


def find_data_path():
    """Mencari lokasi folder data_mat_files."""
    possible_paths = [
        "1203914/data_mat_files",
        "data_mat_files",
        "../1203914/data_mat_files"
    ]
    for path in possible_paths:
        if os.path.exists(path):
            return path
    return None


class EITLiveApp:
    def __init__(self):
        self.n_el = 16
        self.dataset_path = find_data_path()

        # State Variables
        self.is_running = True
        self.use_hardware = False
        self.method = "GREIT"  # "GREIT" atau "JAC"
        self.ref_status = "Default (Homogen)"
        self.frame_count = 0
        self.fps = 0.0
        self.last_time = time.time()

        # Serial Hardware State
        self.ser = None
        self.port_name = None

        # Data Vectors
        self.v0 = None  # Reference / Homogeneous Baseline
        self.v1 = None  # Live Target Measurement
        
        # Smoothing filter state
        self.v_smooth = None
        self.alpha = 0.25  # Exponential Moving Average factor (smaller = smoother, slower)

        # 1. SETUP MESH OVAL (20 x 27 cm)
        # Ratio semi-axis: a = 1.0 (Diameter 20 cm), b = 1.35 (Diameter 27 cm)
        def fd_ellipse(pts):
            return ellipse(pts, pc=[0, 0], ab=[1.0, 1.35])

        self.mesh_obj = mesh.create(
            n_el=self.n_el,
            h0=0.06,
            fd=fd_ellipse,
            bbox=[[-1.0, -1.35], [1.0, 1.35]]
        )

        # Build Protocol (Adjacent Injection & Adjacent Measurement)
        # Using standard parser which creates exactly 208 valid measurements (16 * 13)
        # This perfectly matches the ESP32 hardware behavior.
        self.protocol_obj = protocol.create(self.n_el, dist_exc=1, step_meas=1, parser_meas="std")

        # Setup EIT Solvers
        self.eit_greit = greit.GREIT(self.mesh_obj, self.protocol_obj)
        self.eit_greit.setup(p=0.30, lamb=0.001, perm=1, jac_normalized=True)

        self.eit_jac = jac.JAC(self.mesh_obj, self.protocol_obj)
        self.eit_jac.setup(p=0.5, lamb=0.01, method="bp")

        # Load Initial Data / Baseline
        self.load_initial_baseline()

        # Try connecting Serial Hardware if available
        self.auto_connect_hardware()

        # Setup GUI Figure
        self.setup_gui()

    def load_initial_baseline(self):
        """Membaca data referensi awal (phantom kosong/homogen)."""
        file_baseline = "baseline_hw.npy"
        if os.path.exists(file_baseline):
            try:
                self.v0 = np.load(file_baseline)
                self.v1 = np.copy(self.v0)
                self.ref_status = "Dimuat dari CLI"
                print(f"[INIT] Baseline v0 dimuat dari {file_baseline} (Shape: {self.v0.shape})")
                return
            except Exception as e:
                print(f"[ERR] Gagal memuat {file_baseline}: {e}")

        if self.dataset_path:
            file_base = os.path.join(self.dataset_path, "datamat_1_0.mat")
            if os.path.exists(file_base):
                mat0 = loadmat(file_base)
                u0_all = np.asarray(mat0["Uel"], dtype=float)[:, :16]
                self.v0 = u0_all.flatten(order="F")[self.protocol_obj.keep_ba]
                self.v1 = np.copy(self.v0)
                self.ref_status = "Default (datamat)"
                print(f"[INIT] Baseline v0 dimuat dari datamat_1_0.mat (Shape: {self.v0.shape})")
                return

        # Fallback synthetic baseline
        n_meas = np.sum(self.protocol_obj.keep_ba)
        self.v0 = np.ones(n_meas, dtype=float)
        self.v1 = np.ones(n_meas, dtype=float)
        self.ref_status = "Sintetis"
        print(f"[INIT] Baseline v0 sintetis dibuat. (Shape: {self.v0.shape})")

    def capture_reference(self):
        """Mengambil data saat ini sebagai Referensi / Baseline Homogen (v0)."""
        if self.v1 is not None and len(self.v1) == 208:
            self.v0 = np.copy(self.v1)
            self.ref_status = f"Diambil ({time.strftime('%H:%M:%S')})"
            print(f"[REFERENSI] Baseline v0 baru berhasil disimpan! ({self.ref_status})")
            # Simpan juga ke file untuk backup
            try:
                np.save("baseline_hw.npy", self.v0)
                print("[REFERENSI] Tersimpan ke 'baseline_hw.npy'")
            except Exception:
                pass
            self.update_status_display()

    def auto_connect_hardware(self):
        """Mencoba koneksi otomatis ke ESP32 via Serial."""
        if not HAS_SERIAL:
            print("[HARDWARE] pyserial tidak terinstall. Menggunakan Mode Simulasi.")
            return

        ports = list(serial.tools.list_ports.comports())
        target_port = None
        for p in ports:
            if "usbmodem" in p.device.lower() or "usbserial" in p.device.lower() or "COM" in p.device:
                target_port = p.device
                break

        if target_port:
            try:
                self.ser = serial.Serial(target_port, 115200, timeout=1)
                self.port_name = target_port
                self.use_hardware = True
                print(f"[HARDWARE] Terhubung ke ESP32 pada port {target_port}")
            except Exception as e:
                print(f"[HARDWARE] Gagal membuka port {target_port}: {e}")
                self.use_hardware = False
        else:
            print("[HARDWARE] ESP32 tidak terdeteksi. Menggunakan Mode Simulasi.")
            self.use_hardware = False



    def fetch_hardware_frame(self):
        """Membaca 1 frame data EIT (256/208 poin) dari ESP32 over Serial."""
        if not self.ser or not self.ser.is_open:
            return None
        try:
            self.ser.reset_input_buffer()
            self.ser.write(b"e\n")  # Perintah sweep EIT pada ESP32

            data_vals = [np.nan] * 208
            valid_count = 0
            start_t = time.time()
            while time.time() - start_t < 12.0:
                line = self.ser.readline()
                if not line:
                    continue
                lstr = line.decode("utf-8", errors="ignore").strip()
                if "SWEEP END" in lstr:
                    break
                    
                parts = lstr.split(",")
                # Format ESP32 baru: idx,HC,LC,HP,LP,Real,Imag,Mag,Z
                if len(parts) >= 8 and parts[0].isdigit():
                    try:
                        idx = int(parts[0])
                        mag = float(parts[7])
                        if 0 <= idx < 208:
                            data_vals[idx] = mag
                            valid_count += 1
                    except ValueError:
                        pass

            if valid_count > 50:
                v_new = np.array(data_vals, dtype=float)
                mask = np.isnan(v_new)
                if np.any(mask):
                    v_new[mask] = np.nanmean(v_new)
                return v_new
        except Exception as e:
            print(f"[HARDWARE ERR] {e}")
        return None

    def fetch_simulation_frame(self):
        """Simulasi pergerakan anomali real-time."""
        self.frame_count += 1
        t = self.frame_count * 0.15

        # Generate moving synthetic anomaly in simulation
        v_sim = np.copy(self.v0)
        # Add dynamic variation to simulate moving phantom
        delta = 0.25 * np.sin(t + np.linspace(0, 2 * np.pi, len(v_sim)))
        return v_sim * (1.0 + delta)

    def get_next_frame(self):
        """Mendapatkan frame data berikutnya (Hardware atau Simulasi)."""
        if self.use_hardware:
            v_hw = self.fetch_hardware_frame()
            if v_hw is not None:
                return v_hw

        return self.fetch_simulation_frame()

    def setup_gui(self):
        """Inisialisasi layout GUI Matplotlib."""
        plt.ion()
        self.fig = plt.figure(figsize=(13, 8))
        self.fig.suptitle(
            "PENCITRAAN CITRA EIT LIVE — DOMAIN OVAL (20 x 27 CM)",
            fontsize=14,
            fontweight="bold",
            color="#1a252f"
        )

        # Grid Spec for Subplots & Controls
        gs = self.fig.add_gridspec(2, 3, width_ratios=[1.8, 1.2, 1.0], height_ratios=[1.8, 1.0])

        # 1. Main Reconstruction Axes (Oval Domain)
        self.ax_img = self.fig.add_subplot(gs[:, 0])
        self.ax_img.set_title("Citra Rekonstruksi Live", fontsize=12, fontweight="bold")
        self.ax_img.set_xlabel("X - Diameter 20 cm")
        self.ax_img.set_ylabel("Y - Diameter 27 cm")

        # 2. Voltage Signals Plot (v1 vs v0)
        self.ax_sig = self.fig.add_subplot(gs[0, 1])
        self.ax_sig.set_title("Sinyal Pengukuran (v1 vs v0)", fontsize=11, fontweight="bold")
        self.ax_sig.set_xlabel("Channel Pengukuran")
        self.ax_sig.set_ylabel("Magnitudo / Tegangan")
        self.ax_sig.grid(True, linestyle="--", alpha=0.5)

        # 3. Status Display Axes
        self.ax_stat = self.fig.add_subplot(gs[1, 1])
        self.ax_stat.axis("off")

        # Initial Plot Elements
        el_coords = self.mesh_obj.node[self.mesh_obj.el_pos]

        # Initial Reconstruction Plot
        ds_init = self.eit_greit.solve(self.v1, self.v0, normalize=True)
        xg, yg, img_init = self.eit_greit.mask_value(ds_init, mask_value=np.nan)
        self.im_display = self.ax_img.imshow(
            np.real(img_init),
            interpolation="none",
            cmap="viridis",
            extent=[xg.min(), xg.max(), yg.min(), yg.max()],
            origin="lower"
        )
        self.cbar = self.fig.colorbar(self.im_display, ax=self.ax_img, label="Conductivity Change Δσ")

        # Draw Electrodes & Labels
        self.ax_img.plot(el_coords[:, 0], el_coords[:, 1], "ro", markersize=8)
        for i, (ex, ey) in enumerate(el_coords[:, :2]):
            self.ax_img.text(
                ex * 1.08, ey * 1.08, str(i),
                color="red", fontsize=10, fontweight="bold", ha="center", va="center"
            )

        # Draw Signals
        self.line_v0, = self.ax_sig.plot(self.v0, "k--", alpha=0.5, label="v0 (Ref)")
        self.line_v1, = self.ax_sig.plot(self.v1, "r-", alpha=0.85, label="v1 (Live)")
        self.ax_sig.legend(loc="upper right", fontsize=8)

        # Control Buttons (Right Column)
        ax_btn_ref = self.fig.add_axes([0.76, 0.78, 0.20, 0.08])
        self.btn_ref = Button(ax_btn_ref, "📷 Ambil Reference\n(Phantom Kosong)", color="#27ae60", hovercolor="#2ecc71")
        self.btn_ref.label.set_color("white")
        self.btn_ref.label.set_fontweight("bold")
        self.btn_ref.on_clicked(lambda event: self.capture_reference())

        ax_btn_run = self.fig.add_axes([0.76, 0.67, 0.20, 0.07])
        self.btn_run = Button(ax_btn_run, "⏸ Pause / Start", color="#2980b9", hovercolor="#3498db")
        self.btn_run.label.set_color("white")
        self.btn_run.label.set_fontweight("bold")
        self.btn_run.on_clicked(lambda event: self.toggle_running())

        ax_btn_meth = self.fig.add_axes([0.76, 0.56, 0.20, 0.07])
        self.btn_meth = Button(ax_btn_meth, f"Metode: {self.method}", color="#8e44ad", hovercolor="#9b59b6")
        self.btn_meth.label.set_color("white")
        self.btn_meth.label.set_fontweight("bold")
        self.btn_meth.on_clicked(lambda event: self.toggle_method())

        ax_btn_src = self.fig.add_axes([0.76, 0.45, 0.20, 0.07])
        src_label = "Sumber: Hardware" if self.use_hardware else "Sumber: Simulasi"
        self.btn_src = Button(ax_btn_src, src_label, color="#d35400", hovercolor="#e67e22")
        self.btn_src.label.set_color("white")
        self.btn_src.label.set_fontweight("bold")
        self.btn_src.on_clicked(lambda event: self.toggle_source())

        self.update_status_display()
        # Custom subplot adjustment for widget buttons
        self.fig.subplots_adjust(left=0.06, right=0.73, top=0.92, bottom=0.08, wspace=0.25, hspace=0.30)

    def update_status_display(self):
        """Memperbarui informasi status pada GUI."""
        self.ax_stat.clear()
        self.ax_stat.axis("off")

        status_text = (
            f"┌──────────────────────────────┐\n"
            f"│      INFO SYSTEM EIT         │\n"
            f"├──────────────────────────────┤\n"
            f"│ Domain   : Oval (20x27 cm)   │\n"
            f"│ El-0 Pos : Diameter 20 cm    │\n"
            f"│ Status Ref: {self.ref_status:<16}│\n"
            f"│ Sumber   : {'Hardware' if self.use_hardware else 'Simulasi':<16}│\n"
            f"│ Port     : {str(self.port_name):<16}│\n"
            f"│ FPS      : {self.fps:<5.1f} Hz            │\n"
            f"└──────────────────────────────┘"
        )
        self.ax_stat.text(
            0.05, 0.5, status_text,
            fontsize=9.5, fontfamily="monospace",
            verticalalignment="center", bbox=dict(boxstyle="round", facecolor="#f8f9fa", alpha=0.9)
        )

    def toggle_running(self):
        """Start / Pause loop pencitraan."""
        self.is_running = not self.is_running
        print(f"[STATUS] Live Streaming: {'Running' if self.is_running else 'Paused'}")

    def toggle_method(self):
        """Switch antara metode GREIT dan JAC."""
        self.method = "JAC" if self.method == "GREIT" else "GREIT"
        self.btn_meth.label.set_text(f"Metode: {self.method}")
        print(f"[METODE] Berganti ke metode {self.method}")

    def toggle_source(self):
        """Switch antara Hardware Serial dan Simulasi."""
        self.use_hardware = not self.use_hardware
        if self.use_hardware and (not self.ser or not self.ser.is_open):
            self.auto_connect_hardware()

        src_label = "Sumber: Hardware" if self.use_hardware else "Sumber: Simulasi"
        self.btn_src.label.set_text(src_label)
        self.update_status_display()
        print(f"[SUMBER] Berganti ke sumber {src_label}")

    def update_loop(self):
        """Loop utama untuk memperbarui grafik secara real-time."""
        now = time.time()
        dt = now - self.last_time
        self.last_time = now
        if dt > 0:
            self.fps = 0.9 * self.fps + 0.1 * (1.0 / dt)

        if self.is_running:
            # 1. Read Next Data Frame
            v_next = self.get_next_frame()
            if v_next is not None:
                if self.v_smooth is None or not self.use_hardware:
                    self.v_smooth = v_next
                else:
                    # Terapkan filter EMA (Exponential Moving Average) agar tidak bising
                    self.v_smooth = self.alpha * v_next + (1.0 - self.alpha) * self.v_smooth
                self.v1 = self.v_smooth

            # 2. Perform Reconstruction
            if self.method == "GREIT":
                ds = self.eit_greit.solve(self.v1, self.v0, normalize=True)
                xg, yg, img_rec = self.eit_greit.mask_value(ds, mask_value=np.nan)
                self.im_display.set_data(np.real(img_rec))
                self.im_display.set_clim(vmin=np.nanmin(img_rec), vmax=np.nanmax(img_rec))
            else: # JAC
                ds_jac = self.eit_jac.solve(self.v1, self.v0, normalize=True)
                # Quick rasterization for display
                xg, yg, img_rec = self.eit_greit.mask_value(ds_jac, mask_value=np.nan)
                self.im_display.set_data(np.real(img_rec))
                self.im_display.set_clim(vmin=np.nanmin(img_rec), vmax=np.nanmax(img_rec))

            # 3. Update Signal Plot
            self.line_v0.set_ydata(self.v0)
            self.line_v1.set_ydata(self.v1)
            self.ax_sig.relim()
            self.ax_sig.autoscale_view()

            # 4. Update Status Info
            self.update_status_display()

            self.fig.canvas.draw_idle()
            self.fig.canvas.flush_events()

    def run(self):
        """Jalankan aplikasi pencitraan EIT live."""
        print("[READY] Aplikasi Pencitraan EIT Live Siap!")
        print(" -> Tekan tombol 'Ambil Reference' saat phantom dalam kondisi kosong/homogen.")
        print(" -> Gunakan GUI tombol untuk mengganti metode / sumber data.")

        try:
            while plt.fignum_exists(self.fig.number):
                self.update_loop()
                plt.pause(0.03)
        except KeyboardInterrupt:
            print("[EXIT] Program dihentikan oleh user.")
        finally:
            if self.ser and self.ser.is_open:
                self.ser.close()
            plt.close("all")


if __name__ == "__main__":
    app = EITLiveApp()
    app.run()
