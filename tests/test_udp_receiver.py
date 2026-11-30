"""Test UDP receiver for Opentrack UDP over network protocol.
Listens on 127.0.0.1:4242 and displays decoded 6DOF pose packets in real-time.
Run this script in a separate terminal to verify Oculo output:
  python tests/test_udp_receiver.py
"""

import socket
import struct
import time

UDP_IP = "127.0.0.1"
UDP_PORT = 4242

sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
sock.bind((UDP_IP, UDP_PORT))
sock.settimeout(1.0)

print(f"[UDP Receiver] Dinleniyor: {UDP_IP}:{UDP_PORT}")
print("Gelen paketler format: struct '<6d' (x, y, z, yaw, pitch, roll)")
print("Durdurmak için Ctrl+C basın...\n")

count = 0
last_report = time.time()

try:
    while True:
        try:
            data, addr = sock.recvfrom(1024)
            if len(data) == 48:  # 6 * 8 bytes = 48 bytes
                x, y, z, yaw, pitch, roll = struct.unpack("<6d", data)
                count += 1
                print(
                    f"\rPaket #{count:05d} | "
                    f"Yaw: {yaw:+6.2f}° | Pitch: {pitch:+6.2f}° | Roll: {roll:+6.2f}° | "
                    f"X: {x:4.1f}cm Y: {y:4.1f}cm Z: {z:4.1f}cm",
                    end="",
                    flush=True
                )
            else:
                print(f"\n[Uyarı] Beklenmeyen paket boyutu: {len(data)} bayt")
        except socket.timeout:
            continue
except KeyboardInterrupt:
    print(f"\n[UDP Receiver] Kapatıldı. Toplam {count} paket alındı.")
finally:
    sock.close()
