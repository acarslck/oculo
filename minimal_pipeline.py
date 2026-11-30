"""Minimum working pipeline: Camera Thread + Iris & Head Pose + UDP.
Used for quick verification and benchmarking before opening the full GUI.
"""

import time
import sys
from gazerig.config import AppConfig
from gazerig.camera import CameraCapture
from gazerig.tracker import GazeTracker
from gazerig.output import UnifiedOutput
from gazerig.filters import LatencyTracker


def run_minimal():
    print("=" * 60)
    print("  OCULO - Minimum Çalışan Sürüm (Kamera + Iris + UDP)")
    print("=" * 60)
    print("Çıktı Modu: Doğrudan FreeTrack (FT_SharedMem) + Opentrack UDP aktif!")
    print("Durdurmak için Ctrl+C tuşlarına basın.\n")

    cfg = AppConfig()
    camera = CameraCapture(
        camera_index=cfg.camera_index,
        backend=cfg.camera_backend,
        width=cfg.frame_width,
        height=cfg.frame_height,
        fps=cfg.fps
    )
    tracker = GazeTracker()
    output = UnifiedOutput(mode=cfg.output_mode, udp_ip=cfg.udp_ip, udp_port=cfg.udp_port)
    latency_tracker = LatencyTracker(window_size=60)

    if not camera.start():
        print("[HATA] Kamera başlatılamadı. Lütfen kamera bağlantınızı kontrol edin.")
        return

    last_frame_id = -1
    print("[Bilgi] Kamera yakalama thread'i devrede. İşleme döngüsü başladı...")

    try:
        last_log = time.time()
        while True:
            frame, capture_ts, frame_id = camera.get_latest_frame(last_frame_id)
            if frame is None or frame_id == last_frame_id:
                time.sleep(0.001)
                continue

            last_frame_id = frame_id

            # MediaPipe ile yüz ve iris tespiti
            res = tracker.process_frame(
                frame=frame,
                head_weight=cfg.head_weight,
                eye_weight=cfg.eye_weight,
                eye_only=cfg.eye_only,
                blink_threshold=cfg.blink_ear_threshold,
                soft_return_speed=cfg.soft_return_speed,
                draw_preview=False
            )

            # Opentrack'e ve FreeTrack Shared Memory'ye gönder (<6d ve FT_SharedMem)
            output.send_pose(yaw=res.final_yaw, pitch=res.final_pitch)

            # Kamera -> UDP gecikmesini ölç
            finish_ts = time.perf_counter()
            lat_ms = (finish_ts - capture_ts) * 1000.0
            latency_tracker.record_frame(lat_ms, finish_ts)

            # Konsol telemetrisi
            if time.time() - last_log >= 0.5:
                avg_lat, p95_lat, fps = latency_tracker.get_metrics()
                durum = "YUZ BULUNDU" if res.face_detected else "YUZ YOK    "
                kirpma = "KIRPMA" if res.is_blinking else "ACIK  "
                print(
                    f"\r[{durum}] [{kirpma}] "
                    f"Yaw: {res.final_yaw:+6.1f}° | Pitch: {res.final_pitch:+6.1f}° | "
                    f"Gecikme: {avg_lat:4.1f} ms (p95: {p95_lat:4.1f} ms) | FPS: {fps:4.1f}",
                    end="",
                    flush=True
                )
                last_log = time.time()

    except KeyboardInterrupt:
        print("\n[Bilgi] Döngü kullanıcı tarafından sonlandırıldı.")
    finally:
        camera.stop()
        tracker.close()
        output.close()
        print("[Bilgi] Kaynaklar serbest bırakıldı.")


if __name__ == "__main__":
    run_minimal()
