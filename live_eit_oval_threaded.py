"""
live_eit_oval_threaded.py
=========================
Program Pencitraan EIT Live / Real-Time (OVAL) dengan Multithreading.
"""

import os
import time
import numpy as np
import matplotlib.pyplot as plt
from matplotlib.widgets import Button
import threading

import pyeit.mesh as mesh
from pyeit.mesh.shape import ellipse
import pyeit.eit.protocol as protocol
import pyeit.eit.greit as greit
import pyeit.eit.jac as jac

try:
    import serial
    import serial.tools.list_ports
    HAS_SERIAL = True
except ImportError:
    HAS_SERIAL = False

def find_data_path():
    for p in ["1203914/data_mat_files", "data_mat_files", "../1203914/data_mat_files"]:
        if os.path.exists(p): return p
    return None

class EITLiveApp:
    def __init__(self):
        self.n_el = 16
        self.is_running = True
        self.use_hardware = False
        self.method = "GREIT"
        self.ref_status = "Sintetis"
        self.frame_count = 0
        self.fps = 0.0
        self.last_time = time.time()
        self.ser = None
        self.port_name = None
        
        self.v0 = np.ones(208)
        self.v1 = np.ones(208)
        self.v_smooth = np.ones(208)
        self.alpha = 0.25
        
        self.latest_hw_data = None
        self.hw_thread = None
        self.hw_running = False

        def fd_ellipse(pts):
            return ellipse(pts, pc=[0, 0], ab=[1.0, 1.35])

        self.mesh_obj = mesh.create(16, h0=0.06, fd=fd_ellipse, bbox=[[-1.0, -1.35], [1.0, 1.35]])
        self.protocol_obj = protocol.create(16, dist_exc=1, step_meas=1, parser_meas="std")
        
        self.eit_greit = greit.GREIT(self.mesh_obj, self.protocol_obj)
        self.eit_greit.setup(p=0.30, lamb=0.001, perm=1, jac_normalized=True)
        self.eit_jac = jac.JAC(self.mesh_obj, self.protocol_obj)
        self.eit_jac.setup(p=0.5, lamb=0.01, method="bp")

        self.load_initial_baseline()
        self.auto_connect_hardware()
        self.setup_gui()

    def load_initial_baseline(self):
        if os.path.exists("baseline_hw.npy"):
            try:
                self.v0 = np.load("baseline_hw.npy")
                self.v1 = np.copy(self.v0)
                self.ref_status = "Dari CLI (baseline_hw)"
                return
            except: pass

    def capture_reference(self):
        if self.v1 is not None and len(self.v1) == 208:
            self.v0 = np.copy(self.v1)
            self.ref_status = f"Diambil ({time.strftime('%H:%M:%S')})"
            try:
                np.save("baseline_hw.npy", self.v0)
            except: pass
            self.update_status_display()

    def auto_connect_hardware(self):
        if not HAS_SERIAL: return
        ports = list(serial.tools.list_ports.comports())
        target_port = None
        for p in ports:
            if "usbmodem" in p.device.lower() or "usbserial" in p.device.lower() or "COM" in p.device:
                target_port = p.device
                break
        if target_port:
            try:
                self.ser = serial.Serial(target_port, 115200, timeout=0.5)
                self.port_name = target_port
                self.use_hardware = True
                
                # Start Thread
                self.hw_running = True
                self.hw_thread = threading.Thread(target=self.hardware_worker, daemon=True)
                self.hw_thread.start()
            except Exception as e:
                print(f"[ERR] {e}")

    def hardware_worker(self):
        """Thread terpisah untuk komunikasi Serial tanpa memblokir GUI."""
        while self.hw_running:
            if not self.ser or not self.ser.is_open:
                time.sleep(1)
                continue
                
            try:
                self.ser.reset_input_buffer()
                self.ser.write(b"e\n")
                
                data_vals = [np.nan] * 208
                valid_count = 0
                start_t = time.time()
                while time.time() - start_t < 3.0:
                    line = self.ser.readline()
                    if not line: continue
                    lstr = line.decode("utf-8", errors="ignore").strip()
                    if "SWEEP END" in lstr:
                        break
                    parts = lstr.split(",")
                    if len(parts) >= 8 and parts[0].isdigit():
                        try:
                            idx = int(parts[0])
                            mag = float(parts[7])
                            if 0 <= idx < 208:
                                data_vals[idx] = mag
                                valid_count += 1
                        except: pass
                
                if valid_count > 50:
                    v_new = np.array(data_vals, dtype=float)
                    mask = np.isnan(v_new)
                    if np.any(mask):
                        v_new[mask] = np.nanmean(v_new)
                    self.latest_hw_data = v_new
                
            except Exception as e:
                time.sleep(0.5)

    def get_next_frame(self):
        if self.use_hardware and self.latest_hw_data is not None:
            return self.latest_hw_data
            
        # Simulasi
        self.frame_count += 1
        t = self.frame_count * 0.15
        delta = 0.25 * np.sin(t + np.linspace(0, 2*np.pi, 208))
        return self.v0 * (1.0 + delta)

    def setup_gui(self):
        plt.ion()
        self.fig = plt.figure(figsize=(13, 8))
        self.fig.suptitle("PENCITRAAN EIT LIVE (SUPER FAST THREADED)", fontsize=14, fontweight="bold")
        gs = self.fig.add_gridspec(2, 3, width_ratios=[1.8, 1.2, 1.0], height_ratios=[1.8, 1.0])
        self.ax_img = self.fig.add_subplot(gs[:, 0])
        self.ax_sig = self.fig.add_subplot(gs[0, 1])
        self.ax_stat = self.fig.add_subplot(gs[1, 1])
        self.ax_stat.axis("off")

        ds_init = self.eit_greit.solve(self.v1, self.v0, normalize=True)
        xg, yg, img_init = self.eit_greit.mask_value(ds_init, mask_value=np.nan)
        self.im_display = self.ax_img.imshow(np.real(img_init), cmap="viridis", extent=[xg.min(), xg.max(), yg.min(), yg.max()], origin="lower")
        self.fig.colorbar(self.im_display, ax=self.ax_img, label="Conductivity Change")

        self.line_v0, = self.ax_sig.plot(self.v0, "k--", alpha=0.5, label="v0 (Ref)")
        self.line_v1, = self.ax_sig.plot(self.v1, "r-", alpha=0.85, label="v1 (Live)")
        self.ax_sig.legend(loc="upper right", fontsize=8)

        ax_btn_ref = self.fig.add_axes([0.76, 0.78, 0.20, 0.08])
        self.btn_ref = Button(ax_btn_ref, "Ambil Reference", color="#27ae60", hovercolor="#2ecc71")
        self.btn_ref.on_clicked(lambda e: self.capture_reference())

        ax_btn_run = self.fig.add_axes([0.76, 0.67, 0.20, 0.07])
        self.btn_run = Button(ax_btn_run, "Pause / Start", color="#2980b9", hovercolor="#3498db")
        self.btn_run.on_clicked(lambda e: self.toggle_running())

        ax_btn_meth = self.fig.add_axes([0.76, 0.56, 0.20, 0.07])
        self.btn_meth = Button(ax_btn_meth, f"Metode: GREIT", color="#8e44ad", hovercolor="#9b59b6")
        self.btn_meth.on_clicked(lambda e: self.toggle_method())

        self.update_status_display()
        self.fig.subplots_adjust(left=0.06, right=0.73, top=0.92, bottom=0.08, wspace=0.25, hspace=0.30)

    def update_status_display(self):
        self.ax_stat.clear(); self.ax_stat.axis("off")
        status_text = (f"┌──────────────────────────────┐\n"
                       f"│ Domain   : Oval (20x27 cm)   │\n"
                       f"│ Status Ref: {self.ref_status[:15]:<15}│\n"
                       f"│ FPS GUI  : {self.fps:<5.1f} Hz            │\n"
                       f"└──────────────────────────────┘")
        self.ax_stat.text(0.05, 0.5, status_text, fontsize=9.5, fontfamily="monospace", va="center", bbox=dict(boxstyle="round", facecolor="#f8f9fa", alpha=0.9))

    def toggle_running(self): self.is_running = not self.is_running
    def toggle_method(self):
        self.method = "JAC" if self.method == "GREIT" else "GREIT"
        self.btn_meth.label.set_text(f"Metode: {self.method}")

    def update_loop(self):
        now = time.time()
        dt = now - self.last_time
        self.last_time = now
        if dt > 0: self.fps = 0.9 * self.fps + 0.1 * (1.0 / dt)

        if self.is_running:
            v_next = self.get_next_frame()
            if v_next is not None:
                self.v_smooth = self.alpha * v_next + (1.0 - self.alpha) * self.v_smooth
                self.v1 = self.v_smooth

            if self.method == "GREIT":
                ds = self.eit_greit.solve(self.v1, self.v0, normalize=True)
            else:
                ds = self.eit_jac.solve(self.v1, self.v0, normalize=True)
            xg, yg, img_rec = self.eit_greit.mask_value(ds, mask_value=np.nan)
            self.im_display.set_data(np.real(img_rec))
            self.im_display.set_clim(vmin=np.nanmin(img_rec), vmax=np.nanmax(img_rec))

            self.line_v0.set_ydata(self.v0)
            self.line_v1.set_ydata(self.v1)
            self.ax_sig.relim()
            self.ax_sig.autoscale_view()
            self.update_status_display()

            self.fig.canvas.draw_idle()
            self.fig.canvas.flush_events()

    def run(self):
        try:
            while plt.fignum_exists(self.fig.number):
                self.update_loop()
                plt.pause(0.01) # Super fast GUI loop
        except KeyboardInterrupt: pass
        finally:
            self.hw_running = False
            if self.ser: self.ser.close()
            plt.close("all")

if __name__ == "__main__":
    app = EITLiveApp()
    app.run()
