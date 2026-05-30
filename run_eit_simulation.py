"""
=============================================================================
  SIMULASI EIT – MESH OPTIMAL 16 ELEKTRODA + DATA SAMPEL REAL
=============================================================================

Cara menjalankan:
    python3 run_eit_simulation.py

File data sampel tersedia di folder RPI_2d_chest_phantom_data/:
    ACT2000q.txt  → referensi (baseline saline)
    ACT2000r.txt  → pengukuran (ada phantom/objek di dalam)
    ACT2006q.txt  → referensi alternatif
    ACT2006r.txt  → pengukuran alternatif

Ubah FILE_REF / FILE_MEAS di bawah untuk mencoba kombinasi lain.
=============================================================================
"""

import json
import numpy as np
import matplotlib.pyplot as plt
import matplotlib.gridspec as gridspec
from matplotlib.patches import Circle
from matplotlib.tri import Triangulation, LinearTriInterpolator
import os, sys, warnings

warnings.filterwarnings("ignore", category=RuntimeWarning)

# ─────────────────────────────────────────────────────────────────────────────
#  KONFIGURASI  — ubah di sini
# ─────────────────────────────────────────────────────────────────────────────

DATA_DIR  = "RPI_2d_chest_phantom_data"
FILE_REF  = "ACT2000q.txt"   # baseline / referensi
FILE_MEAS = "ACT2000r.txt"   # pengukuran (ada objek)
MESH_FILE = "mesh_16_optimal.json"

# Jumlah elektroda
N_EL = 16

# Regularisasi (kecilkan → lebih detail, besarkan → lebih smooth)
ALPHA = 1e-3

# File output gambar
OUTPUT_IMAGE = "eit_reconstruction_result.png"

# ─────────────────────────────────────────────────────────────────────────────


# ────────────────────────────────────────────────────────────────────────────
#  I/O HELPERS
# ────────────────────────────────────────────────────────────────────────────

def load_txt_data(path):
    vals = []
    with open(path) as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                vals.append(float(line))
            except ValueError:
                pass
    arr = np.array(vals, dtype=np.float64)
    print(f"  ✓ {len(arr)} nilai dari {os.path.basename(path)}")
    return arr


def load_mesh(path):
    with open(path) as f:
        d = json.load(f)
    nodes      = np.array(d["nodes"],              dtype=np.float64)   # (N, 2)
    elements   = np.array(d["elements"],           dtype=np.int32)     # (E, 3)
    electrodes = np.array(d["electrode_positions"],dtype=np.float64)   # (16,2)
    print(f"  ✓ Mesh: {len(nodes)} node, {len(elements)} elemen, "
          f"{len(electrodes)} elektroda")
    return nodes, elements, electrodes


# ────────────────────────────────────────────────────────────────────────────
#  JACOBIAN  (compact: n_meas × n_elem)
# ────────────────────────────────────────────────────────────────────────────

def build_jacobian(nodes, elements, electrodes, n_el=16):
    """
    Sensitivitas geometri sederhana (untuk demonstrasi / tanpa FEM penuh).

    J[m, i] ∝ sensitivity of measurement m w.r.t. element i
    """
    ec = np.mean(nodes[elements], axis=1)   # (E, 2)  pusat elemen
    ep = electrodes                          # (16, 2) posisi elektroda

    # Buat daftar pengukuran adjacent
    meas = []
    for di in range(n_el):
        dj = (di + 1) % n_el
        drive = {di, dj}
        for mi in range(n_el):
            if mi in drive:
                continue
            mj = (mi + 1) % n_el
            if mj in drive:
                continue
            meas.append((di, dj, mi, mj))

    n_meas = len(meas)
    n_elem = len(elements)
    D_MIN  = 0.05          # jarak minimum → cegah 1/d→∞

    # Bangun J baris-per-baris → hemat memori
    J = np.zeros((n_meas, n_elem), dtype=np.float32)

    for m, (di, dj, mi, mj) in enumerate(meas):
        d_di = np.maximum(np.linalg.norm(ec - ep[di], axis=1), D_MIN)
        d_dj = np.maximum(np.linalg.norm(ec - ep[dj], axis=1), D_MIN)
        d_mi = np.maximum(np.linalg.norm(ec - ep[mi], axis=1), D_MIN)
        d_mj = np.maximum(np.linalg.norm(ec - ep[mj], axis=1), D_MIN)
        J[m] = (1.0 / (d_di * d_dj)) * (1.0 / (d_mi * d_mj))

    # Clipping + normalisasi baris  →  semua baris ber-skala [0,1]
    p99 = np.percentile(J, 99)
    if p99 > 0:
        J = np.clip(J, 0, p99) / p99

    print(f"  ✓ Jacobian: {n_meas} ukuran × {n_elem} elemen  "
          f"(float32, ~{J.nbytes/1e6:.1f} MB)")
    return J.astype(np.float64), meas


# ────────────────────────────────────────────────────────────────────────────
#  REKONSTRUKSI  (SVD Tikhonov dalam ruang data: lebih efisien)
# ────────────────────────────────────────────────────────────────────────────

def reconstruct_svd(J, dv, alpha):
    """
    Tikhonov di ruang data menggunakan SVD:

        J = U Σ Vᵀ
        x̂ = V  diag(σᵢ / (σᵢ² + α))  Uᵀ Δv

    Jauh lebih efisien dan stabil dibanding (JᵀJ + αI)⁻¹ Jᵀ Δv
    ketika n_meas << n_elem.
    """
    # Truncated SVD (hanya s.d. rank efektif)
    U, s, Vt = np.linalg.svd(J, full_matrices=False)

    # Filter Tikhonov
    filt = s / (s**2 + alpha)

    # Rekonstruksi
    x_hat = Vt.T @ (filt * (U.T @ dv))
    return x_hat


# ────────────────────────────────────────────────────────────────────────────
#  PLOT
# ────────────────────────────────────────────────────────────────────────────

def plot_all(nodes, elements, electrodes,
             v_ref_n, v_meas_n, dv, x_hat,
             file_ref, file_meas, out_path):

    fig = plt.figure(figsize=(18, 10), facecolor="#0d0d1a")
    fig.suptitle(
        "Simulasi EIT – Mesh Optimal 16 Elektroda\n"
        f"Referensi: {os.path.basename(file_ref)}   "
        f"Pengukuran: {os.path.basename(file_meas)}",
        color="white", fontsize=13, fontweight="bold", y=0.99
    )

    gs = gridspec.GridSpec(2, 3, figure=fig,
                           hspace=0.42, wspace=0.38,
                           left=0.05, right=0.97,
                           top=0.92, bottom=0.06)
    axes = [fig.add_subplot(gs[r, c]) for r in range(2) for c in range(3)]
    for ax in axes:
        ax.set_facecolor("#12122a")
        for sp in ax.spines.values():
            sp.set_edgecolor("#2a2a4a")
        ax.tick_params(colors="#aaaacc")

    def label(ax, title, xlabel="", ylabel=""):
        ax.set_title(title, color="white", fontsize=10, pad=6)
        ax.set_xlabel(xlabel, color="#aaaacc", fontsize=8)
        ax.set_ylabel(ylabel, color="#aaaacc", fontsize=8)

    def circle(ax, r=1.0, **kw):
        ax.add_patch(Circle((0, 0), r, fill=False,
                             linestyle="--", linewidth=0.9,
                             alpha=0.45, **kw))

    # 1 ─ Mesh + elektroda
    ax = axes[0]
    ax.triplot(nodes[:, 0], nodes[:, 1], elements,
               lw=0.12, alpha=0.3, color="#4488ee")
    ax.plot(electrodes[:, 0], electrodes[:, 1],
            "o", color="#ff6666", ms=6, zorder=6)
    for i, (ex, ey) in enumerate(electrodes):
        ax.text(ex * 1.19, ey * 1.19, f"E{i}",
                color="#ffcccc", fontsize=5.5, ha="center", va="center")
    circle(ax, color="#4488ee")
    ax.set_aspect("equal")
    ax.set_xlim(-1.35, 1.35); ax.set_ylim(-1.35, 1.35)
    label(ax, "Mesh Optimal 16 Elektroda", "x [unit]", "y [unit]")

    # 2 ─ Data referensi
    ax = axes[1]
    n = len(v_ref_n)
    ax.plot(np.arange(n), v_ref_n, color="#4fc3f7", lw=1.0)
    label(ax, f"Referensi (ternormalisasi)", "Indeks ukuran", "V [a.u.]")

    # 3 ─ Data pengukuran
    ax = axes[2]
    ax.plot(np.arange(n), v_meas_n, color="#ffb74d", lw=1.0)
    label(ax, f"Pengukuran (ternormalisasi)", "Indeks ukuran", "V [a.u.]")

    # 4 ─ ΔV
    ax = axes[3]
    ax.plot(np.arange(n), dv, color="#a5d6a7", lw=1.0)
    ax.axhline(0, color="white", lw=0.5, ls="--", alpha=0.4)
    label(ax, "ΔV = Pengukuran − Referensi", "Indeks ukuran", "ΔV [a.u.]")

    # 5 ─ Rekonstruksi tripcolor
    ax = axes[4]
    vmax = np.percentile(np.abs(x_hat), 98)
    tc = ax.tripcolor(nodes[:, 0], nodes[:, 1], elements,
                      facecolors=x_hat, cmap="RdBu_r",
                      vmin=-vmax, vmax=vmax, edgecolors="none")
    ax.plot(electrodes[:, 0], electrodes[:, 1],
            "o", color="white", ms=4, zorder=6)
    circle(ax, color="white")
    ax.set_aspect("equal")
    ax.set_xlim(-1.3, 1.3); ax.set_ylim(-1.3, 1.3)
    label(ax, "Rekonstruksi Δσ (SVD Tikhonov)", "x [unit]", "y [unit]")
    cb = plt.colorbar(tc, ax=ax, fraction=0.046, pad=0.04)
    cb.set_label("Δσ [a.u.]", color="#aaaacc", fontsize=8)
    cb.ax.tick_params(colors="#aaaacc")

    # 6 ─ Heatmap interpolasi
    # x_hat adalah per-elemen → konversi ke per-node dulu
    ax = axes[5]
    n_nodes = len(nodes)
    x_hat_node = np.zeros(n_nodes, dtype=np.float64)
    node_count  = np.zeros(n_nodes, dtype=np.float64)
    for e_idx, (n0, n1, n2) in enumerate(elements):
        v = x_hat[e_idx]
        x_hat_node[n0] += v; node_count[n0] += 1
        x_hat_node[n1] += v; node_count[n1] += 1
        x_hat_node[n2] += v; node_count[n2] += 1
    mask_nc = node_count > 0
    x_hat_node[mask_nc] /= node_count[mask_nc]

    triang = Triangulation(nodes[:, 0], nodes[:, 1], elements)
    interp = LinearTriInterpolator(triang, x_hat_node)
    g = 250
    xi = np.linspace(-1, 1, g); yi = np.linspace(-1, 1, g)
    Xi, Yi = np.meshgrid(xi, yi)
    Zi = interp(Xi, Yi)
    Zi = np.ma.masked_where(Xi**2 + Yi**2 > 1.0, Zi)
    im = ax.imshow(Zi, extent=[-1, 1, -1, 1],
                   origin="lower", cmap="RdBu_r",
                   vmin=-vmax, vmax=vmax, interpolation="bilinear")
    ax.set_aspect("equal")
    label(ax, "Heatmap Δσ (interpolasi)", "x [unit]", "y [unit]")
    cb2 = plt.colorbar(im, ax=ax, fraction=0.046, pad=0.04)
    cb2.set_label("Δσ [a.u.]", color="#aaaacc", fontsize=8)
    cb2.ax.tick_params(colors="#aaaacc")

    plt.savefig(out_path, dpi=150, bbox_inches="tight",
                facecolor=fig.get_facecolor())
    print(f"  ✓ Gambar disimpan: {out_path}")
    plt.show()


# ────────────────────────────────────────────────────────────────────────────
#  MAIN
# ────────────────────────────────────────────────────────────────────────────

def main():
    print("\n" + "=" * 60)
    print("  SIMULASI EIT – MESH OPTIMAL + DATA SAMPEL REAL")
    print("=" * 60 + "\n")

    # ── Cek file ────────────────────────────────────────────────────────────
    path_ref  = os.path.join(DATA_DIR, FILE_REF)
    path_meas = os.path.join(DATA_DIR, FILE_MEAS)
    for p in [path_ref, path_meas, MESH_FILE]:
        if not os.path.exists(p):
            print(f"[ERROR] File tidak ditemukan: {p}")
            sys.exit(1)

    # ── 1. Muat data ────────────────────────────────────────────────────────
    print("[1/5] Memuat data sampel...")
    v_ref  = load_txt_data(path_ref)
    v_meas = load_txt_data(path_meas)

    # ── 2. Muat mesh ────────────────────────────────────────────────────────
    print("\n[2/5] Memuat mesh optimal...")
    nodes, elements, electrodes = load_mesh(MESH_FILE)

    # ── 3. Bangun Jacobian ──────────────────────────────────────────────────
    print("\n[3/5] Membangun Jacobian...")
    J, meas_list = build_jacobian(nodes, elements, electrodes, N_EL)
    n_meas = len(meas_list)

    # ── 4. Siapkan ΔV ───────────────────────────────────────────────────────
    print("\n[4/5] Menghitung ΔV...")
    k = min(len(v_ref), len(v_meas), n_meas)
    if k < n_meas:
        print(f"  ⚠  Data lebih pendek dari ukuran Jacobian "
              f"({k} < {n_meas}). Menggunakan {k} titik.")

    # Normalisasi: bagi dengan mean abs referensi
    scale = np.mean(np.abs(v_ref[:k])) + 1e-12
    v_r = v_ref[:k]  / scale
    v_m = v_meas[:k] / scale
    dv  = v_m - v_r

    print(f"  ΔV: min={dv.min():.4f}, max={dv.max():.4f}, "
          f"rms={np.sqrt(np.mean(dv**2)):.4f}")

    # ── 5. Rekonstruksi ─────────────────────────────────────────────────────
    print(f"\n[5/5] Rekonstruksi (SVD Tikhonov, α={ALPHA})...")
    J_used = J[:k]
    x_hat  = reconstruct_svd(J_used, dv, ALPHA)

    print(f"  ✓ Δσ min={x_hat.min():.5f}, max={x_hat.max():.5f}")

    # ── 6. Plot ─────────────────────────────────────────────────────────────
    print("\nMembuat visualisasi...")
    plot_all(nodes, elements, electrodes,
             v_r, v_m, dv, x_hat,
             path_ref, path_meas, OUTPUT_IMAGE)

    print("\n" + "=" * 60)
    print("  SELESAI ✅")
    print("=" * 60)
    print(f"""
  File yang digunakan:
    Referensi   : {path_ref}
    Pengukuran  : {path_meas}
    Mesh        : {MESH_FILE}

  Hasil:
    Gambar      : {OUTPUT_IMAGE}

  Tips kostumisasi:
    • Ganti FILE_REF / FILE_MEAS untuk data lain
      (ACT2006q.txt / ACT2006r.txt)
    • Turunkan ALPHA untuk detail lebih tinggi (lebih noisy)
    • Naikkan ALPHA untuk gambar lebih halus
""")


if __name__ == "__main__":
    main()
