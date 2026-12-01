"""Main entry point for Oculo (gazerig).
Supports both standard PySide6 GUI mode and a lightweight headless / CLI mode.

Usage:
  python -m gazerig.main            (Default: starts full GUI)
  python -m gazerig.main --headless (Console mode: lowest latency tracking & CLI diagnostics)
"""

import argparse
import sys
import time
from typing import Optional
import cv2

from .config import load_config
from .camera import CameraCapture
from .tracker import GazeTracker, TrackerResult
from .output import UnifiedOutput
from .calibration import CalibrationManager
from .filters import LatencyTracker, PoseProcessor
from .paths import resolve_resource


def run_headless(config) -> None:
    """Runs minimum-latency tracking loop in the terminal without GUI rendering."""
    print("==================================================")
    print("   OCULO - Headless Gaze & Head Tracker (CLI)    ")
    print("   ETS2 / ATS TrackIR Doğrudan Bellek Entegrasyonu ")
    print("   Press Ctrl+C to stop                          ")
    print("==================================================")

    # Automatic zero-config game integration
    try:
        from .integrations import auto_integrate_games
        auto_integrate_games()
    except Exception:
        pass

    camera = CameraCapture(
        camera_index=config.camera_index,
        backend=config.camera_backend,
        width=config.frame_width,
        height=config.frame_height,
        fps=config.fps
    )
    tracker = GazeTracker()
    output = UnifiedOutput(mode=config.output_mode, udp_ip=config.udp_ip, udp_port=config.udp_port)
    calibrator = CalibrationManager(profile_path=config.calibration_file)
    latency_tracker = LatencyTracker(window_size=60)

    if calibrator.model.is_fitted:
        tracker.calibration_predictor = calibrator.predict
        print("[Calibration] Loaded existing calibration profile.")

    if not camera.start():
        print("[Error] Could not start camera.")
        return

    last_frame_id = -1
    print("[Headless] Tracking started. Sending UDP packets...")

    try:
        last_stat_time = time.time()
        while True:
            frame, capture_ts, frame_id = camera.get_latest_frame(last_frame_id)
            if frame is None or frame_id == last_frame_id:
                time.sleep(0.001)
                continue

            last_frame_id = frame_id

            # Inference on pure, unflipped 3D coordinates for maximum PnP solver stability
            res: TrackerResult = tracker.process_frame(
                frame=frame,
                head_weight=config.head_weight,
                eye_weight=config.eye_weight,
                eye_only=config.eye_only,
                blink_threshold=config.blink_ear_threshold,
                soft_return_speed=config.soft_return_speed,
                draw_preview=False
            )

            calc_yaw = res.final_yaw
            calc_pitch = res.final_pitch

            # Curve & deadzone processing
            out_yaw = PoseProcessor.apply_curve_and_deadzone(
                calc_yaw,
                config.deadzone_yaw,
                config.sensitivity_yaw,
                config.curve_power_yaw,
                config.clamp_yaw
            )
            out_pitch = PoseProcessor.apply_curve_and_deadzone(
                calc_pitch,
                config.deadzone_pitch,
                config.sensitivity_pitch,
                config.curve_power_pitch,
                config.clamp_pitch
            )

            # Send pose to FreeTrack Shared Memory and/or UDP
            output.send_pose(yaw=out_yaw, pitch=out_pitch)

            # Latency measure
            finish_ts = time.perf_counter()
            lat_ms = (finish_ts - capture_ts) * 1000.0
            latency_tracker.record_frame(lat_ms, finish_ts)

            # Periodic CLI telemetry (every 0.5s)
            if time.time() - last_stat_time > 0.5:
                avg_lat, p95_lat, fps = latency_tracker.get_metrics()
                blink_str = "BLINK" if res.is_blinking else "OPEN "
                face_str = "FACE OK" if res.face_detected else "NO FACE"
                print(
                    f"\r[{face_str}|{blink_str}] Yaw: {out_yaw:+6.1f}° | Pitch: {out_pitch:+6.1f}° | "
                    f"Latency: {avg_lat:4.1f}ms (p95: {p95_lat:4.1f}ms) | FPS: {fps:4.1f}",
                    end="",
                    flush=True
                )
                last_stat_time = time.time()

    except KeyboardInterrupt:
        print("\n[Headless] Stopping tracker...")
    finally:
        camera.stop()
        tracker.close()
        output.close()
        print("[Headless] Done.")


def run_gui(config) -> None:
    """Launches full PySide6 Desktop GUI."""
    try:
        import ctypes
        import os
        # Ensure Windows taskbar displays the custom application icon
        try:
            myappid = "oculo.gazerig.tracker.1.0"
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(myappid)
        except Exception:
            pass

        from PySide6.QtWidgets import QApplication
        from PySide6.QtGui import QIcon
        from .ui import MainWindow
    except ImportError:
        print("[Error] PySide6 is not installed or available. Run pip install -r requirements.txt or use --headless mode.")
        sys.exit(1)

    app = QApplication(sys.argv)
    app.setApplicationName("Oculo")

    # Automatic zero-config simulator integration (ETS2/ATS)
    try:
        from .integrations import auto_integrate_games
        auto_integrate_games()
    except Exception as e:
        print(f"[Warning] Auto-integration notice: {e}")

    # Load application icon
    icon_candidates = [
        resolve_resource("assests", "images", "oculo_icon.ico"),
        resolve_resource("assests", "images", "oculo_icon_512.png"),
        resolve_resource("assets", "images", "oculo_icon.ico"),
        resolve_resource("assets", "images", "oculo_icon_512.png"),
    ]
    app_icon = None
    for p in icon_candidates:
        if os.path.exists(p):
            app_icon = QIcon(p)
            app.setWindowIcon(app_icon)
            break

    # Blocking startup update check: if a newer version exists, show ONLY the update modal and exit
    from . import __version__
    from .updater import check_for_updates_sync
    update_info = check_for_updates_sync(__version__, timeout=5.0)
    if update_info is not None:
        from .ui import UpdateAvailableDialog
        new_ver, rel_notes, dl_url = update_info
        upd_dialog = UpdateAvailableDialog(
            new_version=new_ver,
            release_notes=rel_notes,
            download_url=dl_url,
            mandatory=True,
        )
        upd_dialog.exec()
        sys.exit(0)

    # Show Privacy & Terms Onboarding Dialog before camera starts
    if not getattr(config, "privacy_notice_acknowledged", False):
        from .ui import PrivacyNoticeDialog
        dialog = PrivacyNoticeDialog(config=config)
        if dialog.exec() != 1:  # QDialog.Accepted == 1
            # User closed or declined the privacy notice
            sys.exit(0)

    # Show What's New Modal if a new version was installed/updated
    if getattr(config, "last_seen_version", "") != __version__:
        from .ui import WhatsNewDialog
        whats_new = WhatsNewDialog(config=config)
        whats_new.exec()

    camera = CameraCapture(
        camera_index=config.camera_index,
        backend=config.camera_backend,
        width=config.frame_width,
        height=config.frame_height,
        fps=config.fps
    )
    tracker = GazeTracker()
    output = UnifiedOutput(mode=config.output_mode, udp_ip=config.udp_ip, udp_port=config.udp_port)
    calibrator = CalibrationManager(profile_path=config.calibration_file)
    latency_tracker = LatencyTracker()

    if not camera.start():
        print("[Warning] Camera start returned False. Please check camera connection or camera_index in config.json.")

    window = MainWindow(
        config=config,
        camera=camera,
        tracker=tracker,
        output=output,
        calibrator=calibrator,
        latency_tracker=latency_tracker
    )
    window.show()

    sys.exit(app.exec())


def main():
    parser = argparse.ArgumentParser(description="Oculo - Gaze and Head Tracker for ETS2 / ATS")
    parser.add_argument("--headless", action="store_true", help="Run without GUI in high-speed CLI mode")
    args = parser.parse_args()

    config = load_config()

    if args.headless:
        run_headless(config)
    else:
        run_gui(config)


if __name__ == "__main__":
    main()
