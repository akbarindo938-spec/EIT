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
        print("ESP32 tidak ditemukan.")
        return

    print(f"Membuka port {target_port}...")
    ser = serial.Serial(target_port, 115200, timeout=2)
    time.sleep(2) # Wait for arduino reset

    # Clean buffer
    ser.reset_input_buffer()

    print("Mengirim perintah sweep (e)...")
    ser.write(b"e\n")
    time.sleep(0.5)

    data_vals = []
    lines = ser.readlines()
    for line in lines:
        lstr = line.decode("utf-8", errors="ignore").strip()
        parts = lstr.split(",")
        if len(parts) >= 7 and parts[0].isdigit():
            try:
                data_vals.append(float(parts[6]))
            except ValueError:
                pass
                
    ser.close()
    
    if len(data_vals) > 50:
        arr = np.array(data_vals, dtype=float)
        np.save("baseline.npy", arr)
        print(f"Berhasil menyimpan {len(data_vals)} data pengukuran ke 'baseline.npy'.")
    else:
        print("Gagal mengambil data atau data terlalu sedikit:", len(data_vals))

if __name__ == "__main__":
    main()
