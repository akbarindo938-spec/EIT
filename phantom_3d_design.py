"""
=============================================================================
  DESAIN 3D PHANTOM EIT — Deteksi Kanker Serviks
  Hybrid Belt (8 elektroda) + Vaginal Ring (8 elektroda)
=============================================================================

Phantom ini mensimulasikan anatomi pelvis untuk validasi
sistem EIT 16 elektroda sebelum pengujian klinis.

Komponen phantom:
  1. Tank Luar (Pelvis)     — silinder akrilik, diisi saline
  2. Uterus Phantom         — silinder kecil, konduktivitas berbeda
  3. Serviks Phantom         — target, di dasar uterus
  4. Anomali (Tumor/CIN)    — objek kecil konduktivitas tinggi
  5. Belt Electrodes (E1-E8) — di dinding luar tank
  6. Ring Electrodes (e1-e8) — ring kecil di dalam, mengelilingi serviks

Cara menjalankan:
  python3 phantom_3d_design.py
=============================================================================
"""

import numpy as np
import matplotlib.pyplot as plt
from mpl_toolkits.mplot3d import Axes3D
from mpl_toolkits.mplot3d.art3d import Poly3DCollection
from matplotlib.patches import FancyArrowPatch
import os

# ─── Konfigurasi Phantom ───────────────────────────────────────────────
# Semua ukuran dalam mm

# Tank Luar (simulasi pelvis)
TANK_RADIUS = 100      # radius 100mm = diameter 200mm
TANK_HEIGHT = 150      # tinggi 150mm

# Uterus Phantom
UTERUS_RADIUS = 30     # radius 30mm
UTERUS_HEIGHT = 60     # tinggi 60mm
UTERUS_Z_OFFSET = 50   # posisi dari dasar tank

# Serviks Phantom (di dasar uterus)
CERVIX_RADIUS = 12     # radius 12mm (Ø~25mm, sesuai serviks asli)
CERVIX_HEIGHT = 20     # tinggi 20mm
CERVIX_Z_OFFSET = 30   # posisi dari dasar tank

# Anomali (tumor/CIN) — di permukaan serviks
ANOMALY_RADIUS = 5     # radius 5mm
ANOMALY_POS = (8, 0, 40)  # posisi (x, y, z) mm — di permukaan serviks

# Belt Electrodes — 8 elektroda di dinding luar
BELT_Z = 75            # ketinggian belt (tengah tank)
N_BELT = 8

# Ring Electrodes — 8 elektroda di ring kecil
RING_RADIUS = 15       # radius ring (sedikit lebih besar dari serviks)
RING_Z = 40            # ketinggian ring (mengelilingi serviks)
N_RING = 8

# Output
OUTPUT_IMAGE = "phantom_3d_design.png"

# ─── Fungsi Bantu ──────────────────────────────────────────────────────

def create_cylinder(radius, height, z_offset=0, n_points=50):
    """Buat mesh silinder."""
    theta = np.linspace(0, 2 * np.pi, n_points)
    z = np.linspace(z_offset, z_offset + height, 2)
    Theta, Z = np.meshgrid(theta, z)
    X = radius * np.cos(Theta)
    Y = radius * np.sin(Theta)
    return X, Y, Z


def create_circle(radius, z, n_points=50):
    """Buat lingkaran (tutup silinder)."""
    theta = np.linspace(0, 2 * np.pi, n_points)
    x = radius * np.cos(theta)
    y = radius * np.sin(theta)
    return x, y, np.full_like(x, z)


def create_sphere(radius, center, n_points=20):
    """Buat mesh bola."""
    u = np.linspace(0, 2 * np.pi, n_points)
    v = np.linspace(0, np.pi, n_points)
    x = center[0] + radius * np.outer(np.cos(u), np.sin(v))
    y = center[1] + radius * np.outer(np.sin(u), np.sin(v))
    z = center[2] + radius * np.outer(np.ones_like(u), np.cos(v))
    return x, y, z


def electrode_positions_circle(radius, z, n, angle_offset=0):
    """Hitung posisi elektroda pada lingkaran."""
    angles = np.linspace(0, 2 * np.pi, n, endpoint=False) + angle_offset
    x = radius * np.cos(angles)
    y = radius * np.sin(angles)
    z_arr = np.full(n, z)
    return x, y, z_arr, angles


# ─── Plot 3D ───────────────────────────────────────────────────────────

def plot_phantom_3d():
    fig = plt.figure(figsize=(20, 16), facecolor='#0d0d1a')
    
    # Layout: 2x2
    # [0,0] = 3D Isometric View
    # [0,1] = 3D Top View
    # [1,0] = 3D Side View (Cross-section)
    # [1,1] = Spesifikasi & Info

    # ── 1. Isometric 3D View ────────────────────────────────────────
    ax1 = fig.add_subplot(221, projection='3d', facecolor='#0d0d1a')
    draw_phantom_3d(ax1, elev=25, azim=45, title="Tampak Isometrik")

    # ── 2. Top View ─────────────────────────────────────────────────
    ax2 = fig.add_subplot(222, projection='3d', facecolor='#0d0d1a')
    draw_phantom_3d(ax2, elev=90, azim=0, title="Tampak Atas")

    # ── 3. Side View ────────────────────────────────────────────────
    ax3 = fig.add_subplot(223, projection='3d', facecolor='#0d0d1a')
    draw_phantom_3d(ax3, elev=0, azim=0, title="Tampak Samping")

    # ── 4. Info Panel ───────────────────────────────────────────────
    ax4 = fig.add_subplot(224, facecolor='#12122a')
    draw_info_panel(ax4)

    fig.suptitle(
        "DESAIN 3D PHANTOM EIT — Deteksi Kanker Serviks\n"
        "Hybrid Belt (8 Elektroda) + Vaginal Ring (8 Elektroda)",
        color='white', fontsize=14, fontweight='bold', y=0.98
    )

    plt.tight_layout(rect=[0, 0, 1, 0.94])
    plt.savefig(OUTPUT_IMAGE, dpi=150, bbox_inches='tight',
                facecolor=fig.get_facecolor())
    print(f"\n✓ Desain phantom disimpan: {OUTPUT_IMAGE}")
    plt.show()


def draw_phantom_3d(ax, elev=30, azim=45, title=""):
    """Gambar phantom 3D pada axes tertentu."""

    # ── Tank Luar (transparan) ──────────────────────────────────
    X, Y, Z = create_cylinder(TANK_RADIUS, TANK_HEIGHT)
    ax.plot_surface(X, Y, Z, alpha=0.08, color='#4488ee', 
                    edgecolor='#4488ee', linewidth=0.3)
    
    # Garis tepi tank
    cx, cy, cz = create_circle(TANK_RADIUS, 0)
    ax.plot(cx, cy, cz, color='#4488ee', alpha=0.4, linewidth=1)
    cx, cy, cz = create_circle(TANK_RADIUS, TANK_HEIGHT)
    ax.plot(cx, cy, cz, color='#4488ee', alpha=0.4, linewidth=1)

    # ── Uterus Phantom ─────────────────────────────────────────
    X, Y, Z = create_cylinder(UTERUS_RADIUS, UTERUS_HEIGHT, UTERUS_Z_OFFSET)
    ax.plot_surface(X, Y, Z, alpha=0.25, color='#ff8888',
                    edgecolor='#ff4444', linewidth=0.5)
    cx, cy, cz = create_circle(UTERUS_RADIUS, UTERUS_Z_OFFSET + UTERUS_HEIGHT)
    ax.plot(cx, cy, cz, color='#ff4444', alpha=0.6, linewidth=1.5)

    # ── Serviks Phantom ────────────────────────────────────────
    X, Y, Z = create_cylinder(CERVIX_RADIUS, CERVIX_HEIGHT, CERVIX_Z_OFFSET)
    ax.plot_surface(X, Y, Z, alpha=0.35, color='#ffaa66',
                    edgecolor='#ff8800', linewidth=0.5)
    cx, cy, cz = create_circle(CERVIX_RADIUS, CERVIX_Z_OFFSET)
    ax.plot(cx, cy, cz, color='#ff8800', alpha=0.7, linewidth=1.5)
    cx, cy, cz = create_circle(CERVIX_RADIUS, CERVIX_Z_OFFSET + CERVIX_HEIGHT)
    ax.plot(cx, cy, cz, color='#ff8800', alpha=0.7, linewidth=1.5)

    # ── Anomali (Tumor/CIN) ────────────────────────────────────
    X, Y, Z = create_sphere(ANOMALY_RADIUS, ANOMALY_POS)
    ax.plot_surface(X, Y, Z, alpha=0.8, color='#ff0000',
                    edgecolor='#cc0000', linewidth=0.3)

    # ── Belt Electrodes (E1-E8) ────────────────────────────────
    ex, ey, ez, angles = electrode_positions_circle(
        TANK_RADIUS, BELT_Z, N_BELT, angle_offset=np.pi/8
    )
    ax.scatter(ex, ey, ez, s=120, c='#00ff88', marker='s',
               edgecolors='white', linewidth=1.5, zorder=10,
               label=f'Belt (E1-E{N_BELT})')
    
    for i in range(N_BELT):
        ax.text(ex[i] * 1.15, ey[i] * 1.15, ez[i] + 3,
                f'E{i+1}', color='#00ff88', fontsize=7,
                ha='center', fontweight='bold')

    # Garis belt
    bx, by, bz = create_circle(TANK_RADIUS + 1, BELT_Z)
    ax.plot(bx, by, bz, color='#00ff88', alpha=0.5, linewidth=2,
            linestyle='--')

    # ── Ring Electrodes (e1-e8) ────────────────────────────────
    rx, ry, rz, rangles = electrode_positions_circle(
        RING_RADIUS, RING_Z, N_RING
    )
    ax.scatter(rx, ry, rz, s=80, c='#ffff00', marker='o',
               edgecolors='white', linewidth=1.5, zorder=10,
               label=f'Ring (e1-e{N_RING})')
    
    for i in range(N_RING):
        ax.text(rx[i] * 1.8, ry[i] * 1.8, rz[i] - 2,
                f'e{i+1}', color='#ffff00', fontsize=6,
                ha='center', fontweight='bold')

    # Garis ring
    ringx, ringy, ringz = create_circle(RING_RADIUS, RING_Z)
    ax.plot(ringx, ringy, ringz, color='#ffff00', alpha=0.6,
            linewidth=2, linestyle='--')

    # ── Pengaturan Axes ────────────────────────────────────────
    ax.set_xlim([-130, 130])
    ax.set_ylim([-130, 130])
    ax.set_zlim([0, 160])
    ax.view_init(elev=elev, azim=azim)
    
    ax.set_xlabel('X (mm)', color='gray', fontsize=8)
    ax.set_ylabel('Y (mm)', color='gray', fontsize=8)
    ax.set_zlabel('Z (mm)', color='gray', fontsize=8)
    ax.set_title(title, color='white', fontsize=11, pad=10)
    
    ax.tick_params(colors='gray', labelsize=6)
    ax.xaxis.pane.fill = False
    ax.yaxis.pane.fill = False
    ax.zaxis.pane.fill = False
    ax.xaxis.pane.set_edgecolor('#333355')
    ax.yaxis.pane.set_edgecolor('#333355')
    ax.zaxis.pane.set_edgecolor('#333355')
    
    ax.legend(loc='upper left', fontsize=7, framealpha=0.3,
              facecolor='#12122a', edgecolor='gray',
              labelcolor='white')


def draw_info_panel(ax):
    """Gambar panel informasi spesifikasi phantom."""
    ax.set_xlim([0, 10])
    ax.set_ylim([0, 10])
    ax.axis('off')

    info_text = """SPESIFIKASI PHANTOM

━━━ TANK LUAR (Pelvis) ━━━
  Material  : Akrilik transparan
  Diameter  : 200 mm
  Tinggi    : 150 mm
  Isi       : Saline 0.9% (σ ≈ 1.5 S/m)

━━━ UTERUS PHANTOM ━━━
  Material  : Agar 2% + NaCl 0.5%
  Diameter  : 60 mm
  Tinggi    : 60 mm
  σ         : ≈ 0.5 S/m (lebih rendah)

━━━ SERVIKS PHANTOM ━━━
  Material  : Agar 3% + NaCl 0.3%
  Diameter  : 24 mm
  Tinggi    : 20 mm
  σ         : ≈ 0.3 S/m

━━━ ANOMALI (Tumor/CIN) ━━━
  Material  : Agar 1% + NaCl 2%
  Diameter  : 10 mm (bola)
  σ         : ≈ 3.0 S/m (6× lebih tinggi)
  Posisi    : Permukaan serviks

━━━ ELEKTRODA ━━━
  Belt (E1-E8)  : 8× Ag/AgCl, Ø20mm
                  Pada dinding tank, Z=75mm
  Ring (e1-e8)  : 8× stainless steel, Ø2mm
                  Ring Ø30mm, Z=40mm

━━━ KODE WARNA ━━━
  ██ Biru    : Tank luar (saline)
  ██ Merah   : Uterus phantom
  ██ Orange  : Serviks phantom
  ██ Merah tua: Anomali (tumor)
  ■  Hijau   : Belt electrodes (E1-E8)
  ●  Kuning  : Ring electrodes (e1-e8)"""

    ax.text(0.5, 9.5, info_text, transform=ax.transData,
            fontsize=7.5, color='white', fontfamily='monospace',
            verticalalignment='top', horizontalalignment='left',
            bbox=dict(boxstyle='round,pad=0.5', facecolor='#1a1a2e',
                      edgecolor='#333355', alpha=0.9))
    
    for spine in ax.spines.values():
        spine.set_edgecolor('#333355')


# ─── Main ──────────────────────────────────────────────────────────────

if __name__ == "__main__":
    print("\n" + "=" * 55)
    print("  DESAIN 3D PHANTOM EIT — Kanker Serviks")
    print("=" * 55)
    print(f"""
  Komponen Phantom:
    Tank Luar    : Ø{TANK_RADIUS*2}mm × {TANK_HEIGHT}mm (saline)
    Uterus       : Ø{UTERUS_RADIUS*2}mm × {UTERUS_HEIGHT}mm (agar)
    Serviks      : Ø{CERVIX_RADIUS*2}mm × {CERVIX_HEIGHT}mm (agar)
    Anomali      : Ø{ANOMALY_RADIUS*2}mm (bola, konduktivitas tinggi)
    Belt         : {N_BELT} elektroda di dinding tank
    Vaginal Ring : {N_RING} elektroda mengelilingi serviks
    Total        : {N_BELT + N_RING} elektroda
""")
    
    plot_phantom_3d()
    
    print("\n" + "=" * 55)
    print("  SELESAI ✓")
    print("=" * 55)
