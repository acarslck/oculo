"""Multi-mode output module for Oculo (gazerig).
Supports 3 output methods:
1. FreeTrack / TrackIR Native Shared Memory ("FT_SharedMem"):
   Directly feeds ETS2/ATS via Windows Shared Memory. NO Opentrack required!
2. UDP over Network (127.0.0.1:4242):
   Standard Opentrack UDP input format (<6d struct).
3. Direct Mouse Look (Zero-dependency Camera Pan):
   Converts yaw/pitch deltas directly into Windows relative mouse motion (ctypes mouse_event).
   Works out-of-the-box in ETS2 cabin view without any external software or DLLs!
"""

import ctypes
import math
import mmap
import socket
import struct
import time
from typing import Optional


class FreeTrackOutput:
    """Native Windows Shared Memory server matching the FreeTrack / TrackIR protocol.
    Creates and writes directly to 'FT_SharedMem'.
    When ETS2 loads NPClient64.dll, it reads directly from this shared block without Opentrack running!
    """
    def __init__(self) -> None:
        self.mmap_obj: Optional[mmap.mmap] = None
        self.data_id: int = 0
        self._is_open = False
        self.packet_count = 0
        self.open()

    def open(self) -> bool:
        try:
            # Create or open named Windows memory-mapped file
            self.mmap_obj = mmap.mmap(-1, 1024, "FT_SharedMem")
            self._is_open = True
            print("[FreeTrack] 'FT_SharedMem' shared memory created. Direct ETS2 connection ready.")
            return True
        except Exception as e:
            print(f"[FreeTrack] Failed to create shared memory: {e}")
            self._is_open = False
            return False

    def send_pose(
        self,
        yaw: float,
        pitch: float,
        roll: float = 0.0,
        x: float = 0.0,
        y: float = 0.0,
        z: float = 0.0
    ) -> bool:
        if not self._is_open or self.mmap_obj is None:
            if not self.open():
                return False

        try:
            self.data_id = (self.data_id + 1) % 0x7FFFFFFF

            # FreeTrack protocol coordinates:
            # Angles in radians: positive yaw to the right
            yaw_rad = float(math.radians(yaw))
            pitch_rad = float(math.radians(-pitch))
            roll_rad = float(math.radians(roll))

            # Pack TFreeTrackData struct (3 ints, 20 floats, 1 int, 8 bytes, 1 int)
            data = struct.pack(
                "<3i6f6f8fi8si",
                self.data_id, 640, 480,
                yaw_rad, pitch_rad, roll_rad, float(x), float(y), float(z),  # Filtered pose
                yaw_rad, pitch_rad, roll_rad, float(x), float(y), float(z),  # Raw pose
                0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0,                      # 4 tracking LEDs
                0, b"\x00" * 8, 0                                            # GameId & table
            )

            self.mmap_obj.seek(0)
            self.mmap_obj.write(data)
            self.packet_count += 1
            return True
        except Exception as e:
            print(f"[FreeTrack] Shared memory write error: {e}")
            return False

    def close(self) -> None:
        if self.mmap_obj:
            try:
                self.mmap_obj.close()
            except Exception:
                pass
            self.mmap_obj = None
        self._is_open = False


class UDPOutput:
    """UDP over network protocol for Opentrack (default: 127.0.0.1:4242).
    Format: '<6d' (x, y, z, yaw, pitch, roll) in cm and degrees.
    """
    def __init__(self, ip: str = "127.0.0.1", port: int = 4242) -> None:
        self.ip = ip
        self.port = port
        self._sock: Optional[socket.socket] = None
        self._is_open = False
        self.packet_count = 0
        self.open()

    def open(self) -> bool:
        try:
            self._sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            self._sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            self._sock.setblocking(False)
            self._is_open = True
            return True
        except Exception as e:
            print(f"[UDPOutput] Failed to create socket: {e}")
            self._sock = None
            self._is_open = False
            return False

    def send_pose(
        self,
        yaw: float,
        pitch: float,
        x: float = 0.0,
        y: float = 0.0,
        z: float = 0.0,
        roll: float = 0.0
    ) -> bool:
        if not self._is_open or self._sock is None:
            if not self.open():
                return False

        try:
            packet = struct.pack("<6d", float(x), float(y), float(z), float(yaw), float(pitch), float(roll))
            self._sock.sendto(packet, (self.ip, self.port))
            self.packet_count += 1
            return True
        except BlockingIOError:
            return False
        except Exception:
            self._is_open = False
            return False

    def close(self) -> None:
        if self._sock:
            try:
                self._sock.close()
            except Exception:
                pass
            self._sock = None
        self._is_open = False


class MouseLookOutput:
    """Direct Windows relative mouse motion emulation.
    Zero external software, zero DLLs, zero drivers.
    Directly controls ETS2 cabin camera panning!
    """
    MOUSEEVENTF_MOVE = 0x0001

    def __init__(self, sensitivity_factor: float = 8.0) -> None:
        self.sensitivity_factor = sensitivity_factor
        self.prev_yaw: float = 0.0
        self.prev_pitch: float = 0.0
        self.accum_x: float = 0.0
        self.accum_y: float = 0.0

    def send_pose(
        self,
        yaw: float,
        pitch: float,
        roll: float = 0.0,
        x: float = 0.0,
        y: float = 0.0,
        z: float = 0.0
    ) -> bool:
        delta_yaw = yaw - self.prev_yaw
        delta_pitch = pitch - self.prev_pitch

        self.prev_yaw = yaw
        self.prev_pitch = pitch

        # Calculate mouse pixels delta
        self.accum_x += delta_yaw * self.sensitivity_factor
        self.accum_y += delta_pitch * self.sensitivity_factor

        dx = int(self.accum_x)
        dy = int(self.accum_y)

        if dx != 0 or dy != 0:
            self.accum_x -= dx
            self.accum_y -= dy
            try:
                ctypes.windll.user32.mouse_event(self.MOUSEEVENTF_MOVE, dx, dy, 0, 0)
                return True
            except Exception:
                return False
        return True

    def close(self) -> None:
        pass


class UnifiedOutput:
    """Dispatches tracking poses to the configured backend:
    - 'FREETRACK': Direct Windows Shared Memory (FT_SharedMem) [No Opentrack]
    - 'UDP': Opentrack UDP over network (127.0.0.1:4242)
    - 'MOUSE': Direct cabin mouse emulation [No external tools]
    - 'ALL': Broadcasts to both FreeTrack and UDP simultaneously!
    """
    def __init__(self, mode: str = "ALL", udp_ip: str = "127.0.0.1", udp_port: int = 4242) -> None:
        self.mode = mode.upper()
        self.freetrack = FreeTrackOutput()
        self.udp = UDPOutput(ip=udp_ip, port=udp_port)
        self.mouse = MouseLookOutput()

    def set_mode(self, mode: str) -> None:
        self.mode = mode.upper()

    def send_pose(
        self,
        yaw: float,
        pitch: float,
        roll: float = 0.0,
        x: float = 0.0,
        y: float = 0.0,
        z: float = 0.0
    ) -> None:
        if self.mode in ("FREETRACK", "ALL"):
            self.freetrack.send_pose(yaw=yaw, pitch=pitch, roll=roll, x=x, y=y, z=z)
        if self.mode in ("UDP", "ALL"):
            self.udp.send_pose(yaw=yaw, pitch=pitch, roll=roll, x=x, y=y, z=z)
        if self.mode == "MOUSE":
            self.mouse.send_pose(yaw=yaw, pitch=pitch, roll=roll, x=x, y=y, z=z)

    def close(self) -> None:
        self.freetrack.close()
        self.udp.close()
        self.mouse.close()
