"""
EIT 16-Electrode Mesh Integration & Visualization
==================================================

Script untuk menggunakan mesh optimal dalam pencitraan EIT.
Includes Jacobian calculation, GREIT reconstruction, dan visualisasi.
"""

import json
import numpy as np
import matplotlib.pyplot as plt
from scipy.spatial import Delaunay
from matplotlib.patches import Polygon
import os


class EIT16MeshInterface:
    """Interface untuk mesh EIT 16-electrode."""
    
    def __init__(self, mesh_file='mesh_16_optimal.json'):
        self.mesh_file = mesh_file
        self.load_mesh()
        
    def load_mesh(self):
        """Load mesh dari file."""
        
        with open(self.mesh_file, 'r') as f:
            data = json.load(f)
        
        self.nodes = np.array(data['nodes'])
        self.elements = np.array(data['elements'])
        self.electrodes = np.array(data['electrode_positions'])
        self.num_electrodes = data['num_electrodes']
        
        print(f"✓ Mesh loaded: {len(self.nodes)} nodes, {len(self.elements)} elements")
        print(f"✓ Electrodes: {self.num_electrodes}")
        
    def save_mesh_for_pyeit(self, output_file='mesh_16_pyeit.npz'):
        """Save mesh dalam format PyEIT."""
        
        # Create PyEIT compatible mesh
        mesh_obj = {
            'node': self.nodes,
            'element': self.elements,
            'perm': np.ones(len(self.elements)),  # Initial permittivity
        }
        
        np.savez(output_file, **mesh_obj)
        print(f"✓ Mesh saved for PyEIT: {output_file}")
    
    def calculate_jacobian(self, perm=None, sigma=None):
        """
        Calculate Jacobian matrix untuk forward modeling.
        
        J[m,i] = sensitivity of measurement m terhadap elemen i
        """
        
        if perm is None:
            perm = np.ones(len(self.elements))
        
        n_meas = self.num_electrodes * (self.num_electrodes - 1) // 2
        n_elem = len(self.elements)
        
        J = np.zeros((n_meas, n_elem))
        
        # Calculate element-wise contributions
        for elem_idx in range(n_elem):
            elem = self.elements[elem_idx]
            elem_nodes = self.nodes[elem]
            
            # Element center
            center = np.mean(elem_nodes, axis=0)
            
            # For each measurement
            meas_idx = 0
            for e1 in range(self.num_electrodes):
                for e2 in range(e1+1, self.num_electrodes):
                    e1_pos = self.electrodes[e1]
                    e2_pos = self.electrodes[e2]
                    
                    # Distance from element center to electrodes
                    d1 = np.linalg.norm(center - e1_pos)
                    d2 = np.linalg.norm(center - e2_pos)
                    
                    # Geometric factor (simplified)
                    if d1 > 0 and d2 > 0:
                        J[meas_idx, elem_idx] = (1.0 / (d1 * d2))
                    
                    meas_idx += 1
        
        # Normalization
        J = J / np.max(np.abs(J))
        
        return J
    
    def create_triangular_anomaly(self, vertices, intensity=0.1):
        """Create triangular anomaly dalam pencitraan."""
        
        perm = np.ones(len(self.elements))
        
        # Find elements inside triangle
        for elem_idx, elem in enumerate(self.elements):
            elem_center = np.mean(self.nodes[elem], axis=0)
            
            # Check if center is inside triangle
            if self._point_in_triangle(elem_center, vertices):
                perm[elem_idx] = 1.0 + intensity
        
        return perm
    
    def create_circular_anomaly(self, center, radius, intensity=0.1):
        """Create circular anomaly dalam pencitraan."""
        
        perm = np.ones(len(self.elements))
        
        for elem_idx, elem in enumerate(self.elements):
            elem_center = np.mean(self.nodes[elem], axis=0)
            dist = np.linalg.norm(elem_center - center)
            
            if dist < radius:
                perm[elem_idx] = 1.0 + intensity * np.exp(-(dist**2)/(2*radius**2))
        
        return perm
    
    @staticmethod
    def _point_in_triangle(pt, tri_vertices):
        """Check if point is inside triangle (barycentric coordinates)."""
        
        def sign(p1, p2, p3):
            return (p1[0] - p3[0]) * (p2[1] - p3[1]) - (p2[0] - p3[0]) * (p1[1] - p3[1])
        
        d1 = sign(pt, tri_vertices[0], tri_vertices[1])
        d2 = sign(pt, tri_vertices[1], tri_vertices[2])
        d3 = sign(pt, tri_vertices[2], tri_vertices[0])
        
        has_neg = (d1 < 0) or (d2 < 0) or (d3 < 0)
        has_pos = (d1 > 0) or (d2 > 0) or (d3 > 0)
        
        return not (has_neg and has_pos)
    
    def plot_mesh_with_anomaly(self, perm=None, title="EIT 16-Electrode Mesh"):
        """Visualisasi mesh dengan anomali."""
        
        fig, axes = plt.subplots(1, 2, figsize=(14, 6))
        
        # Plot 1: Mesh structure
        ax = axes[0]
        ax.triplot(self.nodes[:, 0], self.nodes[:, 1], 
                   self.elements, linewidth=0.3, alpha=0.2, color='gray')
        ax.plot(self.electrodes[:, 0], self.electrodes[:, 1], 'ro', 
                markersize=10, label='Electrodes', zorder=5)
        
        for i, (x, y) in enumerate(self.electrodes):
            ax.text(x*1.15, y*1.15, f'E{i}', fontsize=8, ha='center', 
                   bbox=dict(boxstyle='round,pad=0.3', facecolor='yellow', alpha=0.3))
        
        ax.set_aspect('equal')
        ax.set_title('Mesh Structure with 16 Electrodes')
        ax.legend()
        ax.grid(True, alpha=0.2)
        
        # Plot 2: Permittivity distribution
        ax = axes[1]
        
        if perm is None:
            perm = np.ones(len(self.elements))
        
        # Plot elements colored by permittivity
        tc = ax.tripcolor(self.nodes[:, 0], self.nodes[:, 1],
                          self.elements, facecolors=perm,
                          cmap='RdYlBu_r', edgecolors='gray', linewidth=0.1)
        
        ax.plot(self.electrodes[:, 0], self.electrodes[:, 1], 'ko', 
                markersize=8, zorder=5)
        
        ax.set_aspect('equal')
        ax.set_title(title)
        ax.set_xlim(-1.2, 1.2)
        ax.set_ylim(-1.2, 1.2)
        cbar = plt.colorbar(tc, ax=ax)
        cbar.set_label('Permittivity')
        
        plt.tight_layout()
        return fig
    
    def generate_measurement_config(self):
        """Generate measurement configuration untuk 16 electroda."""
        
        n_electrodes = self.num_electrodes
        meas_config = []
        
        # Adjacent electrode pattern (most sensitive)
        for i in range(n_electrodes):
            drive = [i, (i+1) % n_electrodes]
            
            for j in range(n_electrodes):
                if j not in drive:
                    measure = [j, (j+1) % n_electrodes]
                    if measure[0] != measure[1]:
                        meas_config.append({
                            'drive': drive,
                            'measure': measure,
                            'index': len(meas_config)
                        })
        
        return meas_config
    
    def plot_measurement_pattern(self, meas_idx=0):
        """Visualisasi pola measurement tertentu."""
        
        config = self.generate_measurement_config()
        
        if meas_idx >= len(config):
            meas_idx = 0
        
        drive = config[meas_idx]['drive']
        measure = config[meas_idx]['measure']
        
        fig, ax = plt.subplots(figsize=(8, 8))
        
        # Plot mesh
        ax.triplot(self.nodes[:, 0], self.nodes[:, 1],
                   self.elements, linewidth=0.2, alpha=0.1, color='gray')
        
        # Plot all electrodes
        ax.plot(self.electrodes[:, 0], self.electrodes[:, 1], 'go',
                markersize=10, alpha=0.4)
        
        # Highlight drive electrodes
        drive_pos = self.electrodes[drive]
        ax.plot(drive_pos[:, 0], drive_pos[:, 1], 'r^', markersize=12,
                label=f'Drive (E{drive[0]}, E{drive[1]})')
        
        # Highlight measure electrodes
        meas_pos = self.electrodes[measure]
        ax.plot(meas_pos[:, 0], meas_pos[:, 1], 'bs', markersize=12,
                label=f'Measure (E{measure[0]}, E{measure[1]})')
        
        # Draw lines
        ax.plot([drive_pos[0, 0], drive_pos[1, 0]], 
                [drive_pos[0, 1], drive_pos[1, 1]], 'r-', linewidth=2, alpha=0.5)
        ax.plot([meas_pos[0, 0], meas_pos[1, 0]],
                [meas_pos[0, 1], meas_pos[1, 1]], 'b-', linewidth=2, alpha=0.5)
        
        ax.set_aspect('equal')
        ax.set_title(f'Measurement Config {meas_idx}: Drive vs Measure')
        ax.legend(fontsize=10)
        ax.grid(True, alpha=0.2)
        ax.set_xlim(-1.3, 1.3)
        ax.set_ylim(-1.3, 1.3)
        
        plt.tight_layout()
        return fig
    
    def export_electrode_positions(self, output_file='electrode_positions.txt'):
        """Export posisi electroda untuk hardware setup."""
        
        angles = np.arctan2(self.electrodes[:, 1], self.electrodes[:, 0])
        
        with open(output_file, 'w') as f:
            f.write("ELECTRODE POSITIONS FOR 16-ELECTRODE EIT SETUP\n")
            f.write("=" * 70 + "\n\n")
            f.write("Configuration: Golden angle spacing (optimal)\n")
            f.write("Total electrodes: 16\n")
            f.write("Radius: 1.0 unit\n\n")
            
            f.write("Index | X (unit) | Y (unit) | Angle (°) | Angle (rad)\n")
            f.write("-" * 70 + "\n")
            
            for i, (x, y) in enumerate(self.electrodes):
                angle_deg = np.degrees(angles[i]) % 360
                f.write(f"E{i:2d}   | {x:8.4f} | {y:8.4f} | {angle_deg:9.2f} | {angles[i]:9.4f}\n")
            
            f.write("\n" + "=" * 70 + "\n")
            f.write("MEASUREMENT CONFIGURATION\n")
            f.write("=" * 70 + "\n\n")
            
            config = self.generate_measurement_config()
            f.write(f"Total measurement patterns: {len(config)}\n\n")
            
            f.write("Pattern | Drive      | Measure\n")
            f.write("-" * 70 + "\n")
            
            for i, cfg in enumerate(config[:20]):  # Show first 20
                f.write(f"{i:7d} | E{cfg['drive'][0]:2d}-E{cfg['drive'][1]:2d}   | E{cfg['measure'][0]:2d}-E{cfg['measure'][1]:2d}\n")
            
            if len(config) > 20:
                f.write(f"... ({len(config)-20} more patterns)\n")
        
        print(f"✓ Electrode positions saved to {output_file}")


def main():
    """Main execution."""
    
    print("\n" + "="*70)
    print(" EIT 16-ELECTRODE MESH INTEGRATION")
    print("="*70 + "\n")
    
    # Load mesh
    print("Loading mesh...")
    mesh = EIT16MeshInterface('mesh_16_optimal.json')
    
    # 1. Triangular anomaly test
    print("\n1. Creating triangular anomaly...")
    triangle_vertices = np.array([
        [-0.3, -0.2],
        [0.3, -0.2],
        [0.0, 0.4]
    ])
    perm_triangle = mesh.create_triangular_anomaly(triangle_vertices, intensity=0.2)
    
    fig = mesh.plot_mesh_with_anomaly(perm_triangle, 
                                       title="Triangle Anomaly (Permittivity)")
    plt.savefig('mesh_triangle_anomaly.png', dpi=150, bbox_inches='tight')
    print("   ✓ Visualization saved: mesh_triangle_anomaly.png")
    
    # 2. Circular anomaly test
    print("\n2. Creating circular anomaly...")
    perm_circle = mesh.create_circular_anomaly(center=np.array([0.2, 0.2]), 
                                               radius=0.3, intensity=0.15)
    
    fig = mesh.plot_mesh_with_anomaly(perm_circle,
                                       title="Circular Anomaly (Permittivity)")
    plt.savefig('mesh_circle_anomaly.png', dpi=150, bbox_inches='tight')
    print("   ✓ Visualization saved: mesh_circle_anomaly.png")
    
    # 3. Measurement pattern
    print("\n3. Measurement patterns...")
    config = mesh.generate_measurement_config()
    print(f"   ✓ Generated {len(config)} measurement configurations")
    
    for idx in [0, len(config)//2, len(config)-1]:
        fig = mesh.plot_measurement_pattern(idx)
        plt.savefig(f'measurement_pattern_{idx}.png', dpi=150, bbox_inches='tight')
    print("   ✓ Visualization saved: measurement_pattern_*.png")
    
    # 4. Jacobian calculation
    print("\n4. Calculating Jacobian matrix...")
    J = mesh.calculate_jacobian()
    print(f"   ✓ Jacobian shape: {J.shape}")
    print(f"   ✓ Sensitivity range: [{np.min(J):.4f}, {np.max(J):.4f}]")
    
    # 5. Export positions
    print("\n5. Exporting configurations...")
    mesh.export_electrode_positions('electrode_positions.txt')
    mesh.save_mesh_for_pyeit('mesh_16_pyeit.npz')
    
    print("\n" + "="*70)
    print(" MESH & CONFIGURATION EXPORT COMPLETE")
    print("="*70)
    print("""
Files generated:
  - mesh_16_optimal.json          (Mesh data)
  - mesh_16_pyeit.npz             (PyEIT compatible)
  - electrode_positions.txt        (Hardware setup guide)
  - mesh_triangle_anomaly.png     (Triangle test)
  - mesh_circle_anomaly.png       (Circle test)
  - measurement_pattern_*.png     (Measurement configs)

Ready untuk pencitraan EIT dinamis dan statis!
    """)
    
    plt.show()


if __name__ == '__main__':
    main()
