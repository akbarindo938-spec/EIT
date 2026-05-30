"""
=============================================================================
  DESAIN 3D PHANTOM PANGGUL — Deteksi Kanker Serviks
  16 Elektroda Melingkar Eksternal (Belt)
=============================================================================

Phantom berbentuk panggul (pelvis) dengan organ internal
dan 16 elektroda EIT melingkar di permukaan luar.

Cara menjalankan:
  python3 phantom_pelvis_3d.py
=============================================================================
"""

import numpy as np
import matplotlib.pyplot as plt
from mpl_toolkits.mplot3d import Axes3D
import os

# ─── Konfigurasi (mm) ─────────────────────────────────────────────────

# Panggul (ellipsoid — lebar di samping, sempit depan-belakang)
PELVIS_A = 130    # semi-axis X (kiri-kanan, lebar)
PELVIS_B = 100    # semi-axis Y (depan-belakang, sempit)
PELVIS_HEIGHT = 120

# Uterus
UTERUS_A = 25
UTERUS_B = 18
UTERUS_HEIGHT = 50
UTERUS_Z = 40

# Serviks
CERVIX_R = 12
CERVIX_H = 18
CERVIX_Z = 22

# Anomali (tumor)
TUMOR_R = 6
TUMOR_POS = (10, 0, 32)

# Kandung kemih
BLADDER_A = 25
BLADDER_B = 20
BLADDER_Z = 55

# Rektum
RECTUM_R = 15
RECTUM_Z_CENTER = 50

# Elektroda
N_ELECTRODES = 16
ELECTRODE_Z = 60    # ketinggian ring elektroda

OUTPUT = "phantom_pelvis_3d.png"


# ─── Geometri ──────────────────────────────────────────────────────────

def ellipse_radius(a, b, theta):
    """Radius ellips pada sudut theta."""
    return (a * b) / np.sqrt((b * np.cos(theta))**2 + (a * np.sin(theta))**2)


def pelvis_surface(a, b, height, n_theta=80, n_z=40):
    """Buat permukaan panggul (ellipsoidal bowl)."""
    theta = np.linspace(0, 2 * np.pi, n_theta)
    z = np.linspace(0, height, n_z)
    T, Z = np.meshgrid(theta, z)

    # Radius bervariasi: lebih lebar di atas, menyempit di bawah (seperti mangkok)
    frac = Z / height
    taper = 0.6 + 0.4 * frac  # 60% di dasar, 100% di atas
    # Sedikit flare di bagian atas (tulang ilium)
    flare = 1.0 + 0.15 * np.maximum(0, frac - 0.7) / 0.3

    R = np.zeros_like(T)
    for i in range(n_z):
        for j in range(n_theta):
            R[i, j] = ellipse_radius(a, b, T[i, j]) * taper[i, j] * flare[i, j]

    X = R * np.cos(T)
    Y = R * np.sin(T)
    return X, Y, Z


def make_ellipsoid(a, b, c, center=(0, 0, 0), n=30):
    """Buat mesh ellipsoid."""
    u = np.linspace(0, 2 * np.pi, n)
    v = np.linspace(0, np.pi, n)
    x = center[0] + a * np.outer(np.cos(u), np.sin(v))
    y = center[1] + b * np.outer(np.sin(u), np.sin(v))
    z = center[2] + c * np.outer(np.ones_like(u), np.cos(v))
    return x, y, z


def make_cylinder(r, h, z0=0, n=40, ellipse_a=None, ellipse_b=None):
    """Buat mesh silinder / elliptic cylinder."""
    theta = np.linspace(0, 2 * np.pi, n)
    z = np.linspace(z0, z0 + h, 2)
    T, Z = np.meshgrid(theta, z)
    if ellipse_a and ellipse_b:
        X = ellipse_a * np.cos(T)
        Y = ellipse_b * np.sin(T)
    else:
        X = r * np.cos(T)
        Y = r * np.sin(T)
    return X, Y, Z


def make_circle(r, z, n=60, ellipse_a=None, ellipse_b=None):
    """Buat lingkaran."""
    theta = np.linspace(0, 2 * np.pi, n)
    if ellipse_a and ellipse_b:
        x = ellipse_a * np.cos(theta)
        y = ellipse_b * np.sin(theta)
    else:
        x = r * np.cos(theta)
        y = r * np.sin(theta)
    return x, y, np.full_like(x, z)


def make_sphere(r, center, n=20):
    """Buat mesh bola."""
    u = np.linspace(0, 2 * np.pi, n)
    v = np.linspace(0, np.pi, n)
    x = center[0] + r * np.outer(np.cos(u), np.sin(v))
    y = center[1] + r * np.outer(np.sin(u), np.sin(v))
    z = center[2] + r * np.outer(np.ones_like(u), np.cos(v))
    return x, y, z


def electrode_on_ellipse(a, b, z, n, taper=1.0, flare=1.0):
    """Posisi elektroda pada ellips."""
    angles = np.linspace(0, 2 * np.pi, n, endpoint=False)
    x, y, za = [], [], []
    for ang in angles:
        r = ellipse_radius(a, b, ang) * taper * flare
        x.append(r * np.cos(ang))
        y.append(r * np.sin(ang))
        za.append(z)
    return np.array(x), np.array(y), np.array(za), angles


# ─── Plotting ──────────────────────────────────────────────────────────

def draw_view(ax, elev, azim, title, show_labels=True):
    """Gambar satu view phantom."""

    # ── Panggul (transparan) ───────────────────────────────────
    X, Y, Z = pelvis_surface(PELVIS_A, PELVIS_B, PELVIS_HEIGHT)
    ax.plot_surface(X, Y, Z, alpha=0.06, color='#6699cc',
                    edgecolor='#4477aa', linewidth=0.1)
    # Garis atas dan bawah
    cx, cy, cz = make_circle(0, 0, n=80,
                              ellipse_a=PELVIS_A * 0.6, ellipse_b=PELVIS_B * 0.6)
    ax.plot(cx, cy, cz, color='#4477aa', alpha=0.3, lw=1)
    frac_top = 1.0
    taper_top = 0.6 + 0.4 * frac_top
    flare_top = 1.0 + 0.15
    cx2, cy2, cz2 = make_circle(0, PELVIS_HEIGHT, n=80,
                                 ellipse_a=PELVIS_A * taper_top * flare_top,
                                 ellipse_b=PELVIS_B * taper_top * flare_top)
    ax.plot(cx2, cy2, cz2, color='#4477aa', alpha=0.4, lw=1.5)

    # ── Uterus ─────────────────────────────────────────────────
    X, Y, Z = make_cylinder(0, UTERUS_HEIGHT, UTERUS_Z,
                             ellipse_a=UTERUS_A, ellipse_b=UTERUS_B)
    ax.plot_surface(X, Y, Z, alpha=0.3, color='#ff8888',
                    edgecolor='#ee5555', linewidth=0.5)
    # Top cap (fundus uteri) — dome
    ux, uy, uz = make_ellipsoid(UTERUS_A, UTERUS_B, 12,
                                 center=(0, 0, UTERUS_Z + UTERUS_HEIGHT))
    # Only upper half
    mask = uz >= UTERUS_Z + UTERUS_HEIGHT
    ax.plot_surface(ux, uy, np.where(mask, uz, np.nan),
                    alpha=0.3, color='#ff8888', edgecolor='#ee5555', linewidth=0.3)
    # Outline
    cx, cy, cz = make_circle(0, UTERUS_Z, ellipse_a=UTERUS_A, ellipse_b=UTERUS_B)
    ax.plot(cx, cy, cz, color='#ee5555', alpha=0.6, lw=1.5)
    cx, cy, cz = make_circle(0, UTERUS_Z + UTERUS_HEIGHT,
                              ellipse_a=UTERUS_A, ellipse_b=UTERUS_B)
    ax.plot(cx, cy, cz, color='#ee5555', alpha=0.6, lw=1.5)

    # ── Serviks ────────────────────────────────────────────────
    X, Y, Z = make_cylinder(CERVIX_R, CERVIX_H, CERVIX_Z)
    ax.plot_surface(X, Y, Z, alpha=0.45, color='#ffaa44',
                    edgecolor='#dd8800', linewidth=0.5)
    cx, cy, cz = make_circle(CERVIX_R, CERVIX_Z)
    ax.plot(cx, cy, cz, color='#dd8800', alpha=0.7, lw=1.5)
    cx, cy, cz = make_circle(CERVIX_R, CERVIX_Z + CERVIX_H)
    ax.plot(cx, cy, cz, color='#dd8800', alpha=0.7, lw=1.5)

    # ── Tumor (anomali) ───────────────────────────────────────
    X, Y, Z = make_sphere(TUMOR_R, TUMOR_POS)
    ax.plot_surface(X, Y, Z, alpha=0.85, color='#ff0000',
                    edgecolor='#cc0000', linewidth=0.3)

    # ── Kandung Kemih (di depan uterus) ───────────────────────
    bx, by, bz = make_ellipsoid(BLADDER_A, BLADDER_B, 18,
                                 center=(0, -40, BLADDER_Z))
    ax.plot_surface(bx, by, bz, alpha=0.15, color='#44ddff',
                    edgecolor='#22aacc', linewidth=0.3)

    # ── Rektum (di belakang uterus) ───────────────────────────
    rx, ry, rz = make_ellipsoid(RECTUM_R, 12, 30,
                                 center=(0, 45, RECTUM_Z_CENTER))
    ax.plot_surface(rx, ry, rz, alpha=0.15, color='#aa8866',
                    edgecolor='#886644', linewidth=0.3)

    # ── 16 Elektroda Melingkar ─────────────────────────────────
    frac = ELECTRODE_Z / PELVIS_HEIGHT
    taper = 0.6 + 0.4 * frac
    flare = 1.0 + 0.15 * max(0, (frac - 0.7) / 0.3) if frac > 0.7 else 1.0

    ex, ey, ez, angles = electrode_on_ellipse(
        PELVIS_A, PELVIS_B, ELECTRODE_Z, N_ELECTRODES,
        taper=taper, flare=flare
    )
    ax.scatter(ex, ey, ez, s=150, c='#00ff88', marker='s',
               edgecolors='white', linewidth=2, zorder=10,
               label=f'Elektroda (E1-E{N_ELECTRODES})')

    if show_labels:
        for i in range(N_ELECTRODES):
            offset = 1.12
            ax.text(ex[i] * offset, ey[i] * offset, ez[i] + 3,
                    f'E{i+1}', color='#00ff88', fontsize=6,
                    ha='center', fontweight='bold')

    # Belt line
    belt_theta = np.linspace(0, 2 * np.pi, 100)
    beltx, belty = [], []
    for t in belt_theta:
        r = ellipse_radius(PELVIS_A, PELVIS_B, t) * taper * flare
        beltx.append(r * np.cos(t))
        belty.append(r * np.sin(t))
    ax.plot(beltx, belty, [ELECTRODE_Z]*100, color='#00ff88',
            alpha=0.4, lw=2, linestyle='--')

    # ── Axis settings ──────────────────────────────────────────
    lim = 160
    ax.set_xlim([-lim, lim])
    ax.set_ylim([-lim, lim])
    ax.set_zlim([0, PELVIS_HEIGHT + 20])
    ax.view_init(elev=elev, azim=azim)
    ax.set_xlabel('X — Kiri/Kanan (mm)', color='gray', fontsize=7)
    ax.set_ylabel('Y — Depan/Belakang (mm)', color='gray', fontsize=7)
    ax.set_zlabel('Z — Atas/Bawah (mm)', color='gray', fontsize=7)
    ax.set_title(title, color='white', fontsize=11, pad=8)
    ax.tick_params(colors='gray', labelsize=5)
    ax.xaxis.pane.fill = False
    ax.yaxis.pane.fill = False
    ax.zaxis.pane.fill = False
    ax.xaxis.pane.set_edgecolor('#333355')
    ax.yaxis.pane.set_edgecolor('#333355')
    ax.zaxis.pane.set_edgecolor('#333355')
    ax.legend(loc='upper left', fontsize=7, framealpha=0.3,
              facecolor='#12122a', edgecolor='gray', labelcolor='white')


def draw_specs(ax):
    """Panel spesifikasi."""
    ax.set_xlim([0, 10])
    ax.set_ylim([0, 10])
    ax.axis('off')
    for spine in ax.spines.values():
        spine.set_edgecolor('#333355')

    txt = """SPESIFIKASI PHANTOM PANGGUL

━━ TANK PANGGUL ━━━━━━━━━━━━━━━━
  Bentuk   : Ellipsoidal bowl
  Lebar    : 260 mm (kiri-kanan)
  Kedalaman: 200 mm (depan-belakang)
  Tinggi   : 120 mm
  Material : Akrilik transparan
  Isi      : Saline 0.9% (σ ≈ 1.5 S/m)

━━ UTERUS PHANTOM ━━━━━━━━━━━━━
  Bentuk   : Elliptic cylinder + dome
  Ukuran   : 50×36×50 mm
  Material : Agar 2% + NaCl 0.5%
  σ        : ≈ 0.5 S/m

━━ SERVIKS PHANTOM ━━━━━━━━━━━━━
  Bentuk   : Silinder
  Diameter : 24 mm  |  Tinggi: 18 mm
  Material : Agar 3% + NaCl 0.3%
  σ        : ≈ 0.3 S/m

━━ ANOMALI (TUMOR/CIN) ━━━━━━━━
  Bentuk   : Bola Ø12 mm
  Material : Agar 1% + NaCl 2%
  σ        : ≈ 3.0 S/m (konduktif tinggi)
  Posisi   : Permukaan serviks

━━ KANDUNG KEMIH ━━━━━━━━━━━━━━━
  Bentuk   : Ellipsoid (depan uterus)
  Material : Saline 2% (σ ≈ 2.0 S/m)

━━ REKTUM ━━━━━━━━━━━━━━━━━━━━━
  Bentuk   : Ellipsoid (belakang uterus)
  Material : Agar 1.5% + NaCl 0.4%

━━ 16 ELEKTRODA (BELT) ━━━━━━━━━
  Jumlah   : 16 (melingkar)
  Tipe     : Ag/AgCl, Ø20 mm
  Posisi   : Z = 60 mm (tengah panggul)
  Layout   : Elliptical ring
  Mode     : Adjacent tetrapolar

━━ KODE WARNA ━━━━━━━━━━━━━━━━━
  Biru muda : Tank panggul (saline)
  Merah     : Uterus
  Orange    : Serviks
  Merah tua : Anomali (tumor)
  Cyan      : Kandung kemih
  Cokelat   : Rektum
  Hijau ■   : Elektroda (E1-E16)"""

    ax.text(0.3, 9.8, txt, transform=ax.transData,
            fontsize=7, color='white', fontfamily='monospace',
            verticalalignment='top',
            bbox=dict(boxstyle='round,pad=0.4', facecolor='#1a1a2e',
                      edgecolor='#333355', alpha=0.95))


# ─── Main ──────────────────────────────────────────────────────────────

def main():
    print("\n" + "=" * 55)
    print("  DESAIN 3D PHANTOM PANGGUL — Kanker Serviks EIT")
    print("  16 Elektroda Melingkar Eksternal")
    print("=" * 55)

    fig = plt.figure(figsize=(22, 16), facecolor='#0d0d1a')

    fig.suptitle(
        "DESAIN 3D PHANTOM PANGGUL — Deteksi Kanker Serviks EIT\n"
        "16 Elektroda Melingkar Eksternal (Belt)",
        color='white', fontsize=15, fontweight='bold', y=0.99
    )

    # 2x2 layout
    ax1 = fig.add_subplot(221, projection='3d', facecolor='#0d0d1a')
    draw_view(ax1, elev=25, azim=-60, title="Tampak Isometrik (3/4 Depan)")

    ax2 = fig.add_subplot(222, projection='3d', facecolor='#0d0d1a')
    draw_view(ax2, elev=88, azim=0, title="Tampak Atas (Top View)")

    ax3 = fig.add_subplot(223, projection='3d', facecolor='#0d0d1a')
    draw_view(ax3, elev=5, azim=0, title="Tampak Depan (Anterior)", show_labels=False)

    ax4 = fig.add_subplot(224, facecolor='#12122a')
    draw_specs(ax4)

    plt.tight_layout(rect=[0, 0, 1, 0.94])
    plt.savefig(OUTPUT, dpi=150, bbox_inches='tight',
                facecolor=fig.get_facecolor())
    print(f"\n✓ Desain phantom disimpan: {OUTPUT}")
    plt.show()


if __name__ == "__main__":
    main()
