import sys
import serial
import serial.tools.list_ports
import time
import numpy as np

def main():
    ports = list(serial.tools.list_ports.comports())
    target_port = None
    for p in ports:
        if "usbmodem" in p.device.lower() or "usbserial" in p.device.lower() or "COM" in p.device:
            target_port = p.device
            break

    if not target_port:
        print("Error: ESP32 tidak terdeteksi.")
        sys.exit(1)

    print(f"[*] Menghubungkan ke {target_port} ...")
    try:
        ser = serial.Serial(target_port, 115200, timeout=1)
    except Exception as e:
        print(f"Error membuka port: {e}")
        sys.exit(1)
        
    time.sleep(2) # Tunggu inisialisasi ESP32
    ser.reset_input_buffer()

    print("[*] Mengambil data referensi dari phantom...")
    
    # Kosongkan buffer lalu kirim command sweep
    ser.reset_input_buffer()
    time.sleep(1)
    ser.write(b"e\n")
    
    data_vals = []
    
    print("Membaca data dari perangkat...")
    while len(data_vals) < 208:
        line = ser.readline()
        if not line:
            # Timeout (1 detik tidak ada data)
            print(f"Timeout! Baru mendapat {len(data_vals)}/208 data. Menunggu kelanjutan...")
            ser.write(b"e\n") # Pancing lagi kalau macet
            continue
            
        try:
            lstr = line.decode("utf-8", errors="ignore").strip()
            parts = lstr.split(",")
            if len(parts) >= 7 and parts[0].isdigit():
                mag = float(parts[6])
                data_vals.append(mag)
                if len(data_vals) % 13 == 0: # Print progress tiap 1 injeksi
                    print(f"Progress: {len(data_vals)}/208 poin terkumpul...")
        except ValueError:
            pass

    ser.close()
    
    if len(data_vals) >= 208:
        # Pangkas jika lebih
        arr = np.array(data_vals[:208], dtype=float)
        np.save("baseline_hw.npy", arr)
        print(f"[SUCCESS] Berhasil menyimpan 208 poin data ke 'baseline_hw.npy'")
    else:
        print(f"[FAIL] Gagal. Hanya menerima {len(data_vals)} data (dibutuhkan 208).")
        sys.exit(1)

if __name__ == "__main__":
    main()
