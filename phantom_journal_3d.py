"""
3D Phantom Panggul EIT — Journal-Quality Design
Terinspirasi dari paper p-EIT gastric phantom
16 Elektroda Melingkar Eksternal
"""
import numpy as np
import matplotlib.pyplot as plt
from matplotlib.patches import FancyArrowPatch, Circle, Ellipse
from matplotlib.gridspec import GridSpec
import matplotlib.patheffects as pe

# ── Konfigurasi (mm) ──
TANK_R, TANK_H = 100, 150
PELVIS_A, PELVIS_B = 120, 90  # elliptical
WALL_T = 5  # ketebalan dinding pelvis phantom

UTERUS_A, UTERUS_B, UTERUS_H = 28, 20, 55
UTERUS_Z = 45
CERVIX_R, CERVIX_H, CERVIX_Z = 12, 20, 25
TUMOR_R, TUMOR_POS = 5, (10, 3, 35)

BLADDER_A, BLADDER_B = 22, 16
BLADDER_POS = (0, -35, 60)
RECTUM_R = 14
RECTUM_POS = (0, 40, 55)

N_ELEC = 16
ELEC_Z = 70
ELEC_SIZE = 8

# Konduktivitas (S/m)
SIGMA = {
    'saline': 1.5, 'pelvis_wall': 0.4, 'uterus': 0.5,
    'cervix': 0.3, 'tumor': 3.0, 'bladder': 2.0, 'rectum': 0.6
}

OUTPUT = "phantom_journal_3d.png"

# ── Helper ──
def ellipse_r(a, b, t):
    return (a*b) / np.sqrt((b*np.cos(t))**2 + (a*np.sin(t))**2)

def cylinder_surf(r, h, z0, n=60, ea=None, eb=None):
    t = np.linspace(0, 2*np.pi, n)
    z = np.linspace(z0, z0+h, 2)
    T, Z = np.meshgrid(t, z)
    X = (ea or r)*np.cos(T); Y = (eb or r)*np.sin(T)
    return X, Y, Z

def circle_xy(r, n=80, ea=None, eb=None):
    t = np.linspace(0, 2*np.pi, n)
    return (ea or r)*np.cos(t), (eb or r)*np.sin(t)

def sphere_surf(r, c, n=20):
    u, v = np.linspace(0,2*np.pi,n), np.linspace(0,np.pi,n)
    return (c[0]+r*np.outer(np.cos(u),np.sin(v)),
            c[1]+r*np.outer(np.sin(u),np.sin(v)),
            c[2]+r*np.outer(np.ones_like(u),np.cos(v)))

def elec_pos(a, b, z, n):
    ang = np.linspace(0, 2*np.pi, n, endpoint=False)
    rs = [ellipse_r(a, b, t) for t in ang]
    return [r*np.cos(t) for r,t in zip(rs,ang)], \
           [r*np.sin(t) for r,t in zip(rs,ang)], ang

# ── 3D View ──
def draw_3d(ax, elev=25, azim=-50):
    # Tank (outer wall)
    X,Y,Z = cylinder_surf(0, TANK_H, 0, ea=PELVIS_A, eb=PELVIS_B)
    ax.plot_surface(X,Y,Z, alpha=0.07, color='#6699cc', edgecolor='#4477aa', lw=0.15)
    # Inner wall
    Xi,Yi,Zi = cylinder_surf(0, TANK_H, 0, ea=PELVIS_A-WALL_T, eb=PELVIS_B-WALL_T)
    ax.plot_surface(Xi,Yi,Zi, alpha=0.04, color='#88aadd', edgecolor='#5588bb', lw=0.1)
    # Top/bottom rings
    for z in [0, TANK_H]:
        cx,cy = circle_xy(0, ea=PELVIS_A, eb=PELVIS_B)
        ax.plot(cx, cy, z, color='#4477aa', alpha=0.5, lw=1.2)
        ci,cj = circle_xy(0, ea=PELVIS_A-WALL_T, eb=PELVIS_B-WALL_T)
        ax.plot(ci, cj, z, color='#5588bb', alpha=0.3, lw=0.8)

    # Uterus
    X,Y,Z = cylinder_surf(0, UTERUS_H, UTERUS_Z, ea=UTERUS_A, eb=UTERUS_B)
    ax.plot_surface(X,Y,Z, alpha=0.35, color='#ff7777', edgecolor='#dd4444', lw=0.4)
    for z in [UTERUS_Z, UTERUS_Z+UTERUS_H]:
        cx,cy = circle_xy(0, ea=UTERUS_A, eb=UTERUS_B)
        ax.plot(cx, cy, z, color='#dd4444', alpha=0.6, lw=1.2)

    # Cervix
    X,Y,Z = cylinder_surf(CERVIX_R, CERVIX_H, CERVIX_Z)
    ax.plot_surface(X,Y,Z, alpha=0.5, color='#ffaa44', edgecolor='#cc7700', lw=0.4)
    for z in [CERVIX_Z, CERVIX_Z+CERVIX_H]:
        cx,cy = circle_xy(CERVIX_R)
        ax.plot(cx, cy, z, color='#cc7700', alpha=0.7, lw=1.2)

    # Tumor
    X,Y,Z = sphere_surf(TUMOR_R, TUMOR_POS)
    ax.plot_surface(X,Y,Z, alpha=0.9, color='#ff0000', edgecolor='#bb0000', lw=0.2)

    # Bladder
    X,Y,Z = sphere_surf(18, BLADDER_POS, n=16)
    ax.plot_surface(X,Y,Z, alpha=0.18, color='#44ddff', edgecolor='#22aacc', lw=0.2)

    # Rectum
    X,Y,Z = sphere_surf(14, RECTUM_POS, n=16)
    ax.plot_surface(X,Y,Z, alpha=0.18, color='#aa8866', edgecolor='#886644', lw=0.2)

    # Electrodes
    ex, ey, ang = elec_pos(PELVIS_A, PELVIS_B, ELEC_Z, N_ELEC)
    ax.scatter(ex, ey, [ELEC_Z]*N_ELEC, s=130, c='#00ff88', marker='s',
               edgecolors='white', lw=1.8, zorder=10)
    for i in range(N_ELEC):
        ax.text(ex[i]*1.13, ey[i]*1.13, ELEC_Z+3, f'{i+1}',
                color='#00ff88', fontsize=5.5, ha='center', fontweight='bold')
    # Belt ring
    bt = np.linspace(0, 2*np.pi, 120)
    bx = [ellipse_r(PELVIS_A,PELVIS_B,t)*np.cos(t) for t in bt]
    by = [ellipse_r(PELVIS_A,PELVIS_B,t)*np.sin(t) for t in bt]
    ax.plot(bx, by, [ELEC_Z]*120, color='#00ff88', alpha=0.35, lw=2, ls='--')

    # Height annotations
    for hi, label in [(0,'z=0'), (ELEC_Z,'z_e'), (TANK_H,f'z={TANK_H}')]:
        ax.text(PELVIS_A+15, 0, hi, label, color='gray', fontsize=6)

    ax.set_xlim([-155,155]); ax.set_ylim([-155,155]); ax.set_zlim([0,TANK_H+10])
    ax.view_init(elev=elev, azim=azim)
    ax.set_xlabel('X (mm)', color='gray', fontsize=7)
    ax.set_ylabel('Y (mm)', color='gray', fontsize=7)
    ax.set_zlabel('Z (mm)', color='gray', fontsize=7)
    ax.tick_params(colors='gray', labelsize=5)
    for p in [ax.xaxis.pane, ax.yaxis.pane, ax.zaxis.pane]:
        p.fill = False; p.set_edgecolor('#333355')

# ── Cross Section XY (axial) ──
def draw_cross_xy(ax):
    ax.set_aspect('equal')
    ax.set_facecolor('#12122a')

    # Tank outer wall
    e_out = Ellipse((0,0), 2*PELVIS_A, 2*PELVIS_B, fill=True,
                     fc='#1a2a40', ec='#4477aa', lw=2)
    ax.add_patch(e_out)
    # Inner wall
    e_in = Ellipse((0,0), 2*(PELVIS_A-WALL_T), 2*(PELVIS_B-WALL_T),
                    fill=True, fc='#0e1825', ec='#3366aa', lw=1.5, ls='--')
    ax.add_patch(e_in)

    # Saline label
    ax.annotate('σ_bg', xy=(60, 55), fontsize=9, color='#88bbee',
                fontweight='bold', ha='center')

    # Wall label
    ax.annotate('σ_w', xy=(105, 30), fontsize=8, color='#aaddff',
                ha='center')

    # Bladder
    bl = Ellipse((BLADDER_POS[0], BLADDER_POS[1]), 2*BLADDER_A, 2*BLADDER_B,
                  fc='#1a4455', ec='#44ddff', lw=1.5, alpha=0.7)
    ax.add_patch(bl)
    ax.text(BLADDER_POS[0], BLADDER_POS[1], 'σ_bl', color='#66eeff',
            fontsize=8, ha='center', va='center', fontweight='bold')

    # Rectum
    rc = Circle((RECTUM_POS[0], RECTUM_POS[1]), RECTUM_R,
                 fc='#332211', ec='#aa8866', lw=1.5, alpha=0.7)
    ax.add_patch(rc)
    ax.text(RECTUM_POS[0], RECTUM_POS[1], 'σ_rc', color='#ccaa88',
            fontsize=8, ha='center', va='center', fontweight='bold')

    # Uterus
    ut = Ellipse((0, 0), 2*UTERUS_A, 2*UTERUS_B,
                  fc='#441111', ec='#ff5555', lw=2, alpha=0.8)
    ax.add_patch(ut)
    ax.text(0, 10, 'σ_ut', color='#ff8888', fontsize=9, ha='center', fontweight='bold')

    # Cervix
    cx = Circle((0, 0), CERVIX_R, fc='#553300', ec='#ffaa44', lw=2, alpha=0.8)
    ax.add_patch(cx)
    ax.text(0, -2, 'σ_cx', color='#ffcc66', fontsize=8, ha='center', fontweight='bold')

    # Tumor
    tu = Circle((TUMOR_POS[0], TUMOR_POS[1]), TUMOR_R,
                 fc='#880000', ec='#ff0000', lw=2)
    ax.add_patch(tu)
    ax.text(TUMOR_POS[0]+10, TUMOR_POS[1]+8, 'σ_t', color='#ff4444',
            fontsize=8, fontweight='bold')
    ax.annotate('', xy=(TUMOR_POS[0], TUMOR_POS[1]),
                xytext=(TUMOR_POS[0]+9, TUMOR_POS[1]+7),
                arrowprops=dict(arrowstyle='->', color='#ff4444', lw=1))

    # Electrodes
    ex, ey, ang = elec_pos(PELVIS_A, PELVIS_B, ELEC_Z, N_ELEC)
    for i in range(N_ELEC):
        rect = plt.Rectangle((ex[i]-4, ey[i]-4), 8, 8, fc='#00ff88',
                               ec='white', lw=1, zorder=5)
        ax.add_patch(rect)
        offset = 1.15
        ax.text(ex[i]*offset, ey[i]*offset, f'{i+1}', color='#00ff88',
                fontsize=5.5, ha='center', va='center', fontweight='bold')

    # Dimension arrows
    # Width
    ax.annotate('', xy=(-PELVIS_A, -PELVIS_B-15), xytext=(PELVIS_A, -PELVIS_B-15),
                arrowprops=dict(arrowstyle='<->', color='white', lw=1))
    ax.text(0, -PELVIS_B-22, f'2a = {2*PELVIS_A} mm', color='white',
            fontsize=7, ha='center')
    # Depth
    ax.annotate('', xy=(PELVIS_A+15, -PELVIS_B), xytext=(PELVIS_A+15, PELVIS_B),
                arrowprops=dict(arrowstyle='<->', color='white', lw=1))
    ax.text(PELVIS_A+25, 0, f'2b = {2*PELVIS_B} mm', color='white',
            fontsize=7, ha='center', rotation=90)

    # Axes
    ax.axhline(0, color='gray', lw=0.3, ls=':')
    ax.axvline(0, color='gray', lw=0.3, ls=':')
    ax.text(-5, -PELVIS_B+8, 'Anterior', color='gray', fontsize=6, ha='center')
    ax.text(-5, PELVIS_B-8, 'Posterior', color='gray', fontsize=6, ha='center')
    ax.text(-PELVIS_A+12, 5, 'Kanan', color='gray', fontsize=6)
    ax.text(PELVIS_A-20, 5, 'Kiri', color='gray', fontsize=6)

    ax.set_xlim([-155, 155]); ax.set_ylim([-125, 125])
    ax.set_xlabel('X (mm)', color='gray', fontsize=7)
    ax.set_ylabel('Y (mm)', color='gray', fontsize=7)
    ax.tick_params(colors='gray', labelsize=5)
    for sp in ax.spines.values(): sp.set_edgecolor('#333355')

# ── Cross Section YZ (sagittal) ──
def draw_cross_yz(ax):
    ax.set_aspect('equal')
    ax.set_facecolor('#12122a')

    # Tank outer wall (rectangle in sagittal view)
    from matplotlib.patches import Rectangle, FancyBboxPatch
    # Outer wall
    ax.add_patch(Rectangle((-PELVIS_B, 0), 2*PELVIS_B, TANK_H,
                             fc='#1a2a40', ec='#4477aa', lw=2))
    # Inner wall
    ax.add_patch(Rectangle((-PELVIS_B+WALL_T, 0), 2*(PELVIS_B-WALL_T), TANK_H,
                             fc='#0e1825', ec='#3366aa', lw=1.5, ls='--'))

    # Uterus (rect in side view)
    ax.add_patch(Rectangle((-UTERUS_B, UTERUS_Z), 2*UTERUS_B, UTERUS_H,
                             fc='#441111', ec='#ff5555', lw=2, alpha=0.8))
    # Dome top
    dome_t = np.linspace(0, np.pi, 50)
    dome_x = UTERUS_B * np.cos(dome_t)
    dome_z = UTERUS_Z + UTERUS_H + 10*np.sin(dome_t)
    ax.plot(dome_x, dome_z, color='#ff5555', lw=2)
    ax.fill_between(dome_x, UTERUS_Z+UTERUS_H, dome_z, color='#441111', alpha=0.8)

    # Cervix
    ax.add_patch(Rectangle((-CERVIX_R, CERVIX_Z), 2*CERVIX_R, CERVIX_H,
                             fc='#553300', ec='#ffaa44', lw=2, alpha=0.8))

    # Tumor
    tu = Circle((TUMOR_POS[1], TUMOR_POS[2]), TUMOR_R,
                 fc='#880000', ec='#ff0000', lw=2)
    ax.add_patch(tu)

    # Bladder
    bl = Ellipse((BLADDER_POS[1], BLADDER_POS[2]), 2*BLADDER_B, 36,
                  fc='#1a4455', ec='#44ddff', lw=1.5, alpha=0.7)
    ax.add_patch(bl)

    # Rectum
    rc = Ellipse((RECTUM_POS[1], RECTUM_POS[2]), 2*12, 28,
                  fc='#332211', ec='#aa8866', lw=1.5, alpha=0.7)
    ax.add_patch(rc)

    # Electrode positions (side view: dots at wall)
    elec_y_left = -PELVIS_B
    elec_y_right = PELVIS_B
    ax.plot(elec_y_left, ELEC_Z, 's', color='#00ff88', ms=8,
            mec='white', mew=1.5)
    ax.plot(elec_y_right, ELEC_Z, 's', color='#00ff88', ms=8,
            mec='white', mew=1.5)
    # Belt line
    ax.plot([-PELVIS_B, PELVIS_B], [ELEC_Z, ELEC_Z], '--',
            color='#00ff88', alpha=0.4, lw=1.5)

    # Labels
    sty = dict(fontsize=8, fontweight='bold', ha='center', va='center')
    ax.text(0, UTERUS_Z+UTERUS_H/2+5, 'σ_ut', color='#ff8888', **sty)
    ax.text(0, CERVIX_Z+CERVIX_H/2, 'σ_cx', color='#ffcc66', **sty)
    ax.text(TUMOR_POS[1]+12, TUMOR_POS[2], 'σ_t', color='#ff4444', fontsize=7, fontweight='bold')
    ax.text(BLADDER_POS[1], BLADDER_POS[2], 'σ_bl', color='#66eeff', **sty)
    ax.text(RECTUM_POS[1], RECTUM_POS[2], 'σ_rc', color='#ccaa88', **sty)
    ax.text(55, TANK_H/2, 'σ_bg', color='#88bbee', fontsize=9, fontweight='bold')
    ax.text(-PELVIS_B+2.5, TANK_H/2, 'σ_w', color='#aaddff', fontsize=7, rotation=90, ha='center')

    # Dimensions
    ax.annotate('', xy=(PELVIS_B+12, 0), xytext=(PELVIS_B+12, TANK_H),
                arrowprops=dict(arrowstyle='<->', color='white', lw=1))
    ax.text(PELVIS_B+20, TANK_H/2, f'h={TANK_H}', color='white', fontsize=7,
            rotation=90, ha='center', va='center')
    ax.annotate('', xy=(PELVIS_B+12, 0), xytext=(PELVIS_B+12, ELEC_Z),
                arrowprops=dict(arrowstyle='<->', color='#00ff88', lw=1))
    ax.text(PELVIS_B+30, ELEC_Z/2, f'z_e={ELEC_Z}', color='#00ff88', fontsize=6,
            rotation=90, ha='center', va='center')
    # Wall thickness
    ax.annotate('', xy=(-PELVIS_B, TANK_H+8), xytext=(-PELVIS_B+WALL_T, TANK_H+8),
                arrowprops=dict(arrowstyle='<->', color='white', lw=0.8))
    ax.text(-PELVIS_B+WALL_T/2, TANK_H+14, f't={WALL_T}', color='white',
            fontsize=6, ha='center')

    ax.set_xlim([-115, 130]); ax.set_ylim([-10, TANK_H+25])
    ax.set_xlabel('Y (mm) — Anterior↔Posterior', color='gray', fontsize=7)
    ax.set_ylabel('Z (mm)', color='gray', fontsize=7)
    ax.tick_params(colors='gray', labelsize=5)
    for sp in ax.spines.values(): sp.set_edgecolor('#333355')

# ── Conductivity Table ──
def draw_table(ax):
    ax.set_facecolor('#12122a')
    ax.axis('off')
    for sp in ax.spines.values(): sp.set_edgecolor('#333355')

    table_data = [
        ['Komponen', 'Simbol', 'σ (S/m)', 'Material'],
        ['Background (Saline)', 'σ_bg', '1.50', 'NaCl 0.9%'],
        ['Dinding Pelvis', 'σ_w', '0.40', 'Agar 4% + NaCl 0.2%'],
        ['Uterus', 'σ_ut', '0.50', 'Agar 2% + NaCl 0.5%'],
        ['Serviks', 'σ_cx', '0.30', 'Agar 3% + NaCl 0.3%'],
        ['Tumor (CIN)', 'σ_t', '3.00', 'Agar 1% + NaCl 2%'],
        ['Kandung Kemih', 'σ_bl', '2.00', 'NaCl 2%'],
        ['Rektum', 'σ_rc', '0.60', 'Agar 2% + NaCl 0.4%'],
    ]
    colors_row = ['#222244','#1a2a40','#1a2a40','#441111','#553300',
                  '#550000','#1a4455','#332211']

    y_start = 0.92
    row_h = 0.065
    col_x = [0.05, 0.35, 0.55, 0.72]

    for i, row in enumerate(table_data):
        y = y_start - i * row_h
        # Background
        if i == 0:
            ax.axhspan(y-0.01, y+0.04, xmin=0.04, xmax=0.96,
                       facecolor='#333355', alpha=0.5)
        fc = '#ffffff' if i == 0 else '#cccccc'
        fw = 'bold' if i == 0 else 'normal'
        fs = 8 if i == 0 else 7.5
        for j, val in enumerate(row):
            ax.text(col_x[j], y, val, color=fc, fontsize=fs,
                    fontweight=fw, transform=ax.transAxes, va='center')

    # Electrode info
    y_e = y_start - len(table_data) * row_h - 0.03
    elec_info = f"""━━ KONFIGURASI ELEKTRODA ━━
  Jumlah  : {N_ELEC} elektroda (melingkar)
  Tipe    : Ag/AgCl, Ø{ELEC_SIZE*2.5:.0f} mm
  Posisi  : z_e = {ELEC_Z} mm
  Layout  : Elliptical ring
  Mode    : Adjacent tetrapolar
  Frek.   : 50 kHz (AD5933)

━━ DIMENSI PHANTOM ━━
  Lebar (2a) : {2*PELVIS_A} mm
  Depth (2b) : {2*PELVIS_B} mm
  Tinggi (h) : {TANK_H} mm
  Dinding (t): {WALL_T} mm"""

    ax.text(0.05, y_e, elec_info, color='#aaaacc', fontsize=7,
            fontfamily='monospace', transform=ax.transAxes, va='top')


# ── Main ──
def main():
    print("Generating journal-quality 3D phantom...")

    fig = plt.figure(figsize=(20, 18), facecolor='#0d0d1a')
    gs = GridSpec(2, 2, figure=fig, hspace=0.25, wspace=0.22)

    # (a) 3D Isometric
    ax_a = fig.add_subplot(gs[0, 0], projection='3d', facecolor='#0d0d1a')
    draw_3d(ax_a, elev=22, azim=-55)
    ax_a.set_title('(a) 3D Phantom Panggul — Isometrik', color='white',
                    fontsize=11, pad=5)

    # (b) 3D Top
    ax_b = fig.add_subplot(gs[0, 1], projection='3d', facecolor='#0d0d1a')
    draw_3d(ax_b, elev=88, azim=0)
    ax_b.set_title('(b) Tampak Atas (Top View)', color='white',
                    fontsize=11, pad=5)

    # (c) Cross-section XY (axial)
    ax_c = fig.add_subplot(gs[1, 0])
    draw_cross_xy(ax_c)
    ax_c.set_title('(c) Potongan Aksial (z = 60 mm)', color='white',
                    fontsize=11, pad=8)

    # (d) Cross-section YZ (sagittal) + table
    ax_d = fig.add_subplot(gs[1, 1])
    draw_cross_yz(ax_d)
    ax_d.set_title('(d) Potongan Sagital (x = 0)', color='white',
                    fontsize=11, pad=8)

    fig.suptitle(
        "Fig. X.   Phantom panggul EIT untuk deteksi kanker serviks: "
        "(a) model 3D isometrik, (b) tampak atas,\n"
        "(c) potongan aksial menunjukkan posisi elektroda dan organ, "
        "(d) potongan sagital menunjukkan ketinggian elektroda.",
        color='#aaaacc', fontsize=9.5, y=0.02, style='italic'
    )

    plt.savefig(OUTPUT, dpi=150, bbox_inches='tight',
                facecolor=fig.get_facecolor())
    print(f"✓ Saved: {OUTPUT}")

    # Also save the conductivity table separately
    fig2 = plt.figure(figsize=(10, 7), facecolor='#0d0d1a')
    ax_t = fig2.add_subplot(111)
    draw_table(ax_t)
    ax_t.set_title('Tabel Konduktivitas & Spesifikasi Phantom',
                    color='white', fontsize=12, pad=10)
    fig2.savefig("phantom_specs_table.png", dpi=150, bbox_inches='tight',
                 facecolor=fig2.get_facecolor())
    print(f"✓ Saved: phantom_specs_table.png")
    plt.show()

if __name__ == "__main__":
    main()
