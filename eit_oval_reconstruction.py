"""
eit_oval_reconstruction.py
==========================
Program Rekonstruksi Citra Electrical Impedance Tomography (EIT)
Spesifikasi Domain:
- Shape: Oval / Elips dengan Diameter 20 cm (Sumbu X) x 27 cm (Sumbu Y)
- Elektroda: 16 Elektroda, Elektroda 0 berada di sumbu diameter 20 cm (X = -1.0, Y = 0.0)
- Metode Rekonstruksi: GREIT, JAC, dan Segmentasi K-Means
"""

import os
import numpy as np
import matplotlib.pyplot as plt
from scipy.io import loadmat
from scipy.cluster.vq import kmeans, vq

# Import PyEIT
import pyeit.mesh as mesh
from pyeit.mesh.shape import ellipse
import pyeit.eit.protocol as protocol
import pyeit.eit.greit as greit
import pyeit.eit.jac as jac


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


def get_injection_set(injection_set: int):
    """Mendapatkan indeks dan nama injection set."""
    if injection_set == 1:
        return np.arange(0, 16), "adjacent"
    elif injection_set == 2:
        return np.arange(16, 32), "skip1"
    elif injection_set == 3:
        return np.arange(32, 48), "skip2"
    elif injection_set == 4:
        return np.arange(48, 64), "skip3"
    elif injection_set == 5:
        return np.arange(64, 79), "all_against1"
    elif injection_set == 6:
        return np.r_[np.arange(16, 32), np.arange(48, 64)], "skip1_skip3"
    else:
        raise ValueError("InjectionSet tidak valid. Gunakan 1 sampai 6.")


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
    raise FileNotFoundError("Folder data_mat_files tidak ditemukan!")


def main():
    print("=" * 60)
    print("      PROGRAM REKONSTRUKSI CITRA EIT - DOMAIN OVAL 20x27 CM")
    print("=" * 60)

    # 1. KONFIGURASI DATASET
    savedatapath = find_data_path()
    datasetno = 2
    objectno_baseline = 0   # Baseline / phantom homogen
    objectno_target = 2     # Target phantom dengan anomali
    InjectionSet = 1        # 1 = adjacent

    n_el = 16  # Jumlah elektroda

    UseTheseInj, Injname = get_injection_set(InjectionSet)
    print(f"[INFO] InjectionSet: {InjectionSet} ({Injname})")

    # 2. LOAD DATA MATLAB
    file_baseline = os.path.join(savedatapath, f"datamat_1_0.mat")
    file_target = os.path.join(savedatapath, f"datamat_{datasetno}_{objectno_target}.mat")

    if not os.path.exists(file_target):
        file_target = file_baseline

    print(f"[INFO] File Baseline: {file_baseline}")
    print(f"[INFO] File Target  : {file_target}")

    mat0 = loadmat(file_baseline)
    mat1 = loadmat(file_target)

    CurrentPattern_all = np.asarray(mat0["CurrentPattern"], dtype=float)
    MeasPattern = np.asarray(mat0["MeasPattern"], dtype=float)
    U0_all = np.asarray(mat0["Uel"], dtype=float)
    U1_all = np.asarray(mat1["Uel"], dtype=float)

    # Filter data sesuai injection set
    CurrentPattern = CurrentPattern_all[:, UseTheseInj]
    U0 = U0_all[:, UseTheseInj]
    U1 = U1_all[:, UseTheseInj]

    Ninj = CurrentPattern.shape[1]
    Nmeas = U0.shape[0]

    v0_use = U0.flatten(order="F")
    v1_use = U1.flatten(order="F")

    print(f"[INFO] Data pengukuran siap: Ninj={Ninj}, Nmeas={Nmeas}, Total data={len(v0_use)}")

    # 3. BUILD MEAS_MAT DAN EX_MAT
    meas_pairs = pattern_to_pairs(MeasPattern)
    ex_pairs = pattern_to_pairs(CurrentPattern.T)

    meas_mat = np.tile(meas_pairs[None, :, :], (Ninj, 1, 1))
    keep_ba = np.ones((Ninj, meas_pairs.shape[0]), dtype=bool)

    # 4. MESH OVAL / ELIPS (Diameter 20 cm x 27 cm)
    # Ratio semi-axis: a = 1.0 (Diameter 20 cm), b = 1.35 (Diameter 27 cm)
    def fd_ellipse(pts):
        return ellipse(pts, pc=[0, 0], ab=[1.0, 1.35])

    print("[INFO] Membuat mesh domain oval (20 x 27 cm)...")
    mesh_obj = mesh.create(
        n_el=n_el,
        h0=0.05,
        fd=fd_ellipse,
        bbox=[[-1.0, -1.35], [1.0, 1.35]]
    )

    protocol_obj = protocol.PyEITProtocol(
        ex_mat=ex_pairs,
        meas_mat=meas_mat,
        keep_ba=keep_ba
    )

    # Koordinat elektroda
    el_coords = mesh_obj.node[mesh_obj.el_pos]
    print(f"[INFO] Mesh berhasil dibuat. Nodes: {mesh_obj.node.shape[0]}, Elements: {mesh_obj.element.shape[0]}")
    print(f"[INFO] Posisi Elektroda 0 (titik diameter 20 cm): X={el_coords[0, 0]:.2f}, Y={el_coords[0, 1]:.2f}")

    # 5. REKONSTRUKSI GREIT
    print("[INFO] Menjalankan Rekonstruksi GREIT...")
    eit_greit = greit.GREIT(mesh_obj, protocol_obj)
    eit_greit.setup(p=0.30, lamb=0.001, perm=1, jac_normalized=True)
    ds_greit = eit_greit.solve(v1_use, v0_use, normalize=True)
    xg, yg, img_greit = eit_greit.mask_value(ds_greit, mask_value=np.nan)

    # Plot GREIT
    fig, ax = plt.subplots(figsize=(6, 7))
    im = ax.imshow(
        np.real(img_greit),
        interpolation="none",
        cmap="viridis",
        extent=[xg.min(), xg.max(), yg.min(), yg.max()],
        origin="lower"
    )
    ax.plot(el_coords[:, 0], el_coords[:, 1], "ro", markersize=8)
    for i, (ex, ey) in enumerate(el_coords[:, :2]):
        ax.text(ex * 1.08, ey * 1.08, str(i), color="red", fontsize=11, fontweight="bold", ha="center", va="center")

    ax.set_title(f"GREIT Reconstruction - Domain Oval (20x27 cm)\nInjection: {Injname}")
    fig.colorbar(im, ax=ax, label="Relative Conductivity Change")
    ax.set_xlabel("X - Sumbu Diameter 20 cm")
    ax.set_ylabel("Y - Sumbu Diameter 27 cm")
    output_greit_path = "output_greit_oval.png"
    plt.savefig(output_greit_path, dpi=150, bbox_inches="tight")
    print(f"[SUCCESS] Gambar GREIT disimpan ke: {output_greit_path}")

    # 6. REKONSTRUKSI JAC
    print("[INFO] Menjalankan Rekonstruksi JAC...")
    eit_jac = jac.JAC(mesh_obj, protocol_obj)
    eit_jac.setup(p=0.5, lamb=0.01, method="bp")
    ds_jac = eit_jac.solve(v1_use, v0_use, normalize=True)

    pts = mesh_obj.node
    tri = mesh_obj.element
    x, y = pts[:, 0], pts[:, 1]

    fig, ax = plt.subplots(figsize=(6, 7))
    tc = ax.tripcolor(x, y, tri, np.real(ds_jac), cmap="viridis", shading="flat")
    ax.plot(el_coords[:, 0], el_coords[:, 1], "ro", markersize=8)
    for i, (ex, ey) in enumerate(el_coords[:, :2]):
        ax.text(ex * 1.08, ey * 1.08, str(i), color="red", fontsize=11, fontweight="bold", ha="center", va="center")

    ax.set_title(f"JAC Reconstruction - Domain Oval (20x27 cm)\nInjection: {Injname}")
    fig.colorbar(tc, ax=ax, label="Relative Conductivity Change")
    ax.set_xlabel("X - Sumbu Diameter 20 cm")
    ax.set_ylabel("Y - Sumbu Diameter 27 cm")
    ax.set_aspect("equal")
    output_jac_path = "output_jac_oval.png"
    plt.savefig(output_jac_path, dpi=150, bbox_inches="tight")
    print(f"[SUCCESS] Gambar JAC disimpan ke: {output_jac_path}")

    # 7. SEGMENTASI K-MEANS
    print("[INFO] Menjalankan Segmentasi K-Means...")
    img = np.real(img_greit)
    valid_mask = ~np.isnan(img)
    values = img[valid_mask]

    if len(values) > 0:
        codebook, _ = kmeans(values, 2)
        labels_valid, _ = vq(values, codebook)
        anomali_cluster = int(np.argmax(codebook))

        mask_anomali = np.zeros_like(img, dtype=bool)
        mask_anomali[valid_mask] = (labels_valid == anomali_cluster)

        fig, ax = plt.subplots(figsize=(6, 7))
        ax.imshow(
            mask_anomali,
            cmap="gray",
            extent=[xg.min(), xg.max(), yg.min(), yg.max()],
            origin="lower"
        )
        ax.plot(el_coords[:, 0], el_coords[:, 1], "ro", markersize=8)
        for i, (ex, ey) in enumerate(el_coords[:, :2]):
            ax.text(ex * 1.08, ey * 1.08, str(i), color="red", fontsize=11, fontweight="bold", ha="center", va="center")

        ax.set_title("Mask Anomali - KMeans Segmentasi")
        ax.set_xlabel("X - Sumbu Diameter 20 cm")
        ax.set_ylabel("Y - Sumbu Diameter 27 cm")
        output_kmeans_path = "output_kmeans_oval.png"
        plt.savefig(output_kmeans_path, dpi=150, bbox_inches="tight")
        print(f"[SUCCESS] Gambar K-Means disimpan ke: {output_kmeans_path}")

    print("=" * 60)
    print("              SELESAI MEMPROSES CITRA EIT")
    print("=" * 60)


if __name__ == "__main__":
    main()
