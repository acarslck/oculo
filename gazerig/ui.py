"""Modern, responsive PySide6 UI for Oculo (gazerig).
Features:
- Live video preview with toggle (disabling skips drawing for absolute lowest latency)
- Visual iris, eye corner, and gaze vector rendering
- Real-time diagnostics: Camera -> UDP latency (avg & p95 ms), processing FPS
- Game tuning sliders: deadzone, sensitivity, non-linear curves, clamps, 1€ filter, head/eye weight
- 9-Point Fullscreen Calibration Overlay
- Global hotkey listener (F9: Recenter, F10: Toggle Tracking)
- Settings persistence (config.json)
"""

import os
import re
import sys
import threading
import time
from typing import Optional
import cv2
import numpy as np
import qtawesome as qta

try:
    from PySide6.QtCore import Qt, QTimer, Signal, QObject, Slot, QSize, QUrl
    from PySide6.QtGui import QImage, QPixmap, QFont, QColor, QPainter, QBrush, QPen, QDesktopServices
    from PySide6.QtWidgets import (
        QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
        QGridLayout, QLabel, QPushButton, QSlider, QCheckBox, QComboBox,
        QGroupBox, QSpinBox, QDoubleSpinBox, QProgressBar, QDialog, QMessageBox,
        QScrollArea, QFrame, QToolButton
    )
except ImportError:
    # PySide6 will be available once virtualenv finishes installation
    pass

from .config import AppConfig, save_config
from .filters import LatencyTracker, OneEuroFilter, PoseProcessor
from .camera import CameraCapture
from .tracker import GazeTracker, TrackerResult
from .output import UnifiedOutput, FreeTrackOutput, UDPOutput, MouseLookOutput
from .calibration import CalibrationManager
from .paths import resolve_resource
from .hotkeys import GlobalHotkeyManager, SUPPORTED_KEYS
from .updater import STORE_PRODUCT_URI


_DARK_TO_LIGHT_COLORS = {
    "#202020": "#f8fafc",
    "#2b2b2b": "#fcfcfc",
    "#2d2d2d": "#f1f5f9",
    "#383838": "#d1d5db",
    "#3c3c3c": "#cbd5e0",
    "#4d4d4d": "#94a3b9",
    "#141414": "#e2e8f1",
    "#262626": "#f8f8f8",
    "#333333": "#cbd5e1",
    "#484848": "#94a3b8",
    "#555555": "#64748b",
    "#666666": "#cbd5e2",
    "#888888": "#a0aec0",
    "#353535": "#eef2f7",
    "#222222": "#e2e8f2",
    "#444444": "#b8c2cf",
    "#ffffff": "#111827",
    "#cccccc": "#4b5563",
    "#aaaaaa": "#64748c",
    "#a0a0a0": "#6b7280",
    "#d0d0d0": "#475569",
    "#e0e0e0": "#334155",
    "#f3f4f6": "#1f2937",
    "#e2e8f0": "#374151",
    "#d1fae5": "#14532d",
    "#12281e": "#ecfdf5",
    "#4ade80": "#15803d",
    "#fbbf24": "#b45309",
    "#ffff00": "#854d0e",
    "#60cdff": "#006b93",
}


def _transform_stylesheet_theme(stylesheet: str, to_dark: bool) -> str:
    colors = _DARK_TO_LIGHT_COLORS
    if to_dark:
        colors = {light: dark for dark, light in _DARK_TO_LIGHT_COLORS.items()}
    transformed = re.sub(
        r"#[0-9a-fA-F]{6}",
        lambda match: colors.get(match.group(0).lower(), match.group(0)),
        stylesheet,
    )
    white_text = "rgba(255, 255, 255, 0.75)"
    dark_text = "rgba(17, 24, 39, 0.75)"
    return transformed.replace(dark_text, white_text) if to_dark else transformed.replace(
        white_text, dark_text
    )


def _apply_widget_theme(widget: QWidget, to_dark: bool, from_dark: bool = True) -> None:
    if from_dark == to_dark:
        return
    for child in [widget, *widget.findChildren(QWidget)]:
        child.setStyleSheet(_transform_stylesheet_theme(child.styleSheet(), to_dark))


class CalibrationGuideDialog(QDialog):
    """Windows 11 Fluent modal explaining calibration instructions before entering fullscreen."""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Oculo - 9 Noktalı Kalibrasyon Rehberi")
        self.setFixedSize(560, 490)
        self.setWindowFlags(Qt.Dialog | Qt.WindowTitleHint | Qt.WindowCloseButtonHint)
        self._init_theme()
        self._init_ui()
        _apply_widget_theme(
            self, getattr(getattr(parent, "config", None), "theme", "dark") != "light"
        )

    def _init_theme(self):
        self.setStyleSheet("""
            QDialog {
                background-color: #202020;
            }
            QWidget {
                color: #ffffff;
                font-family: 'Segoe UI Variable Text', 'Segoe UI', system-ui, sans-serif;
                font-size: 9.5pt;
            }
            QPushButton {
                background-color: #2d2d2d;
                border: 1px solid #3c3c3c;
                border-radius: 6px;
                padding: 7px 18px;
                font-weight: 500;
                font-size: 9.5pt;
                color: #ffffff;
            }
            QPushButton:hover {
                background-color: #383838;
                border-color: #4d4d4d;
            }
            QPushButton#btnPrimary {
                background-color: #0078d4;
                border: 1px solid #0084ea;
                font-weight: 600;
            }
            QPushButton#btnPrimary:hover {
                background-color: #1084df;
            }
            QPushButton#btnSecondary {
                background-color: #2d2d2d;
                border: 1px solid #3c3c3c;
                color: #cccccc;
            }
            QPushButton#btnSecondary:hover {
                background-color: #383838;
                color: #ffffff;
            }
        """)

    def _init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(14)

        # Header Title
        lbl_title = QLabel("🎯 9 Noktalı Kalibrasyon Rehberi")
        lbl_title.setStyleSheet("font-size: 13.5pt; font-weight: bold; color: #60cdff;")
        layout.addWidget(lbl_title)

        lbl_desc = QLabel("Kalibrasyon, göz bebeği hareketlerinizin ekran köşelerine ve aynalara olan açısal karşılığını kusursuz şekilde haritalandırır.")
        lbl_desc.setWordWrap(True)
        lbl_desc.setStyleSheet("color: #a0a0a0; font-size: 9.5pt;")
        layout.addWidget(lbl_desc)

        # Step Cards Box
        guide_box = QWidget()
        guide_box.setStyleSheet("""
            QWidget {
                background-color: #2b2b2b;
                border: 1px solid #383838;
                border-radius: 6px;
            }
        """)
        g_layout = QVBoxLayout(guide_box)
        g_layout.setContentsMargins(16, 14, 16, 14)
        g_layout.setSpacing(12)

        steps = [
            ("1. Rahat Oturun ve Merkeze Bakın", "Koltuğunuza normal oyun oynama mesafenizde (~50-70 cm) yerleşin."),
            ("2. Başınızı Sabit Tutun (Önemli)", "Ekranın köşelerindeki hedeflere kafanızı çevirerek DEĞİL, yalnızca gözlerinizle bakın."),
            ("3. Kırmızı Noktaya Odaklanın", "Ekranda sırasıyla 9 noktada daralan çemberler belirecektir. Çember küçülürken merkezdeki kırmızı noktaya odaklanın."),
            ("4. Süre ve İptal", "Her nokta ~1.3 saniye sürer (toplam ~12 sn). İstediğiniz an ESC tuşuyla çıkabilirsiniz.")
        ]

        for title, text in steps:
            row = QVBoxLayout()
            row.setSpacing(2)
            t_lbl = QLabel(title)
            t_lbl.setStyleSheet("font-weight: 600; color: #4ade80; font-size: 9.5pt;")
            d_lbl = QLabel(text)
            d_lbl.setStyleSheet("color: #cccccc; font-size: 9pt;")
            d_lbl.setWordWrap(True)
            row.addWidget(t_lbl)
            row.addWidget(d_lbl)
            g_layout.addLayout(row)

        layout.addWidget(guide_box)
        layout.addStretch()

        # Action Buttons
        btn_layout = QHBoxLayout()
        btn_layout.setSpacing(12)

        btn_cancel = QPushButton("Vazgeç")
        btn_cancel.setObjectName("btnSecondary")
        btn_cancel.setMinimumHeight(36)
        btn_cancel.setCursor(Qt.PointingHandCursor)
        btn_cancel.clicked.connect(self.reject)

        btn_start = QPushButton("🚀 Kalibrasyonu Başlat")
        btn_start.setObjectName("btnPrimary")
        btn_start.setMinimumHeight(36)
        btn_start.setCursor(Qt.PointingHandCursor)
        btn_start.clicked.connect(self.accept)

        btn_layout.addStretch()
        btn_layout.addWidget(btn_cancel)
        btn_layout.addWidget(btn_start)
        layout.addLayout(btn_layout)


class CalibrationOverlay(QDialog):
    """Fullscreen 9-point calibration window."""
    def __init__(self, tracker: GazeTracker, calibrator: CalibrationManager, parent=None):
        super().__init__(parent)
        self.tracker = tracker
        self.calibrator = calibrator
        self.setWindowFlags(Qt.Window | Qt.FramelessWindowHint)
        self.setWindowState(Qt.WindowFullScreen)
        self.setStyleSheet("background-color: #0d0e15;")

        self.points = CalibrationManager.CALIBRATION_POINTS
        self.current_idx = 0
        self.stage_samples: list = []

        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.tick_count = 0
        self.ticks_per_point = 45  # ~1.35s per point for comfortable fixation
        self.countdown_ticks = 40  # Preparation delay before point 1

    def start_calibration(self):
        self.current_idx = 0
        self.stage_samples.clear()
        self.calibrator.reset_collection()
        self.tick_count = 0
        self.countdown_ticks = 45  # ~1.35s prep countdown
        self.show()
        self.timer.start(30)

    def _tick(self):
        if self.countdown_ticks > 0:
            self.countdown_ticks -= 1
            self.update()
            return

        self.tick_count += 1
        screen_x_r, screen_y_r, target_yaw, target_pitch = self.points[self.current_idx]

        # Gather sample during last half of the fixation time
        if self.tick_count > self.ticks_per_point // 2:
            iris_x = self.tracker.last_valid_iris_x
            iris_y = self.tracker.last_valid_iris_y
            self.stage_samples.append([iris_x, iris_y, target_yaw, target_pitch])

        self.update()

        if self.tick_count >= self.ticks_per_point:
            if self.stage_samples:
                # Average samples for this point
                arr = np.mean(self.stage_samples, axis=0)
                self.calibrator.add_sample(arr[0], arr[1], arr[2], arr[3])
                self.stage_samples.clear()

            self.tick_count = 0
            self.current_idx += 1

            if self.current_idx >= len(self.points):
                self.timer.stop()
                success = self.calibrator.train_model()
                if success:
                    self.tracker.calibration_predictor = self.calibrator.predict
                self.close()
                QMessageBox.information(
                    self.parent() if self.parent() else None,
                    "Kalibrasyon Tamamlandı",
                    "🎯 9 noktalı göz kalibrasyonu başarıyla tamamlandı!\n\n"
                    "Kişisel kalibrasyon profiliniz kaydedildi ve takibe entegre edildi."
                )

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)

        w = self.width()
        h = self.height()

        if self.countdown_ticks > 0:
            # Initial Preparation Screen
            painter.setPen(QColor(96, 205, 255))
            painter.setFont(QFont("Segoe UI", 22, QFont.Bold))
            painter.drawText(0, int(h * 0.35), w, 50, Qt.AlignCenter, "🎯 Kalibrasyon Başlıyor...")

            painter.setPen(QColor(220, 220, 230))
            painter.setFont(QFont("Segoe UI", 14))
            painter.drawText(0, int(h * 0.42), w, 40, Qt.AlignCenter, "Lütfen başınızı sabit tutun ve ekranda beliren kırmızı noktalara yalnızca gözlerinizle bakın.")

            painter.setPen(QColor(150, 150, 160))
            painter.setFont(QFont("Segoe UI", 11))
            painter.drawText(0, int(h * 0.48), w, 30, Qt.AlignCenter, "(İptal etmek için istediğiniz an ESC tuşuna basabilirsiniz)")
            return

        # Instructions
        painter.setPen(QColor(220, 220, 230))
        painter.setFont(QFont("Segoe UI", 15))
        txt = f"9 Noktalı Kalibrasyon ({self.current_idx + 1} / {len(self.points)})\nLütfen başınızı sabit tutun ve daralan çembere bakın. (Çıkış: ESC)"
        painter.drawText(0, int(h * 0.05), w, 80, Qt.AlignCenter, txt)

        if self.current_idx < len(self.points):
            rx, ry, _, _ = self.points[self.current_idx]
            pt_x = int(rx * w)
            pt_y = int(ry * h)

            # Pulsing target indicator
            progress = self.tick_count / float(self.ticks_per_point)
            outer_radius = max(8, int(45 * (1.0 - progress)))

            # Outer shrinking ring
            painter.setPen(QPen(QColor(0, 200, 255, 180), 3))
            painter.setBrush(Qt.NoBrush)
            painter.drawEllipse(pt_x - outer_radius, pt_y - outer_radius, outer_radius * 2, outer_radius * 2)

            # Center target bullseye
            painter.setPen(Qt.NoPen)
            painter.setBrush(QBrush(QColor(255, 60, 60)))
            painter.drawEllipse(pt_x - 8, pt_y - 8, 16, 16)
            painter.setBrush(QBrush(QColor(255, 255, 255)))
            painter.drawEllipse(pt_x - 3, pt_y - 3, 6, 6)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            self.timer.stop()
            self.close()


class PrivacyNoticeDialog(QDialog):
    """Windows 11 Fluent Privacy & Terms of Service Dialog shown before main window."""
    def __init__(self, config: AppConfig, parent=None):
        super().__init__(parent)
        self.config = config
        self.setWindowTitle("Oculo - Gizlilik ve Kullanım Bildirimi")
        self.setFixedSize(620, 560)
        self.setWindowFlags(Qt.Dialog | Qt.WindowTitleHint | Qt.WindowCloseButtonHint)
        self._init_theme()
        self._init_ui()
        _apply_widget_theme(self, getattr(config, "theme", "dark") != "light")

    def _init_theme(self):
        self.setStyleSheet("""
            QDialog {
                background-color: #202020;
            }
            QWidget {
                color: #ffffff;
                font-family: 'Segoe UI Variable Text', 'Segoe UI', system-ui, -apple-system, sans-serif;
                font-size: 9.5pt;
            }
            QPushButton {
                background-color: #2d2d2d;
                border: 1px solid #3c3c3c;
                border-radius: 6px;
                padding: 7px 18px;
                font-weight: 500;
                font-size: 9.5pt;
                color: #ffffff;
            }
            QPushButton:hover {
                background-color: #383838;
                border-color: #4d4d4d;
            }
            QPushButton#btnPrimary {
                background-color: #0078d4;
                border: 1px solid #0084ea;
                font-weight: 600;
            }
            QPushButton#btnPrimary:hover {
                background-color: #1084df;
            }
            QPushButton#btnSecondary {
                background-color: #2d2d2d;
                border: 1px solid #3c3c3c;
                color: #cccccc;
            }
            QPushButton#btnSecondary:hover {
                background-color: #383838;
                color: #ffffff;
            }
            QCheckBox {
                spacing: 8px;
                color: #e0e0e0;
                font-size: 9pt;
                min-height: 22px;
            }
            QCheckBox::indicator {
                width: 18px;
                height: 18px;
                border-radius: 6px;
                border: 1px solid #666666;
                background-color: #2d2d2d;
            }
            QCheckBox::indicator:checked {
                background-color: #60cdff;
                border-color: #60cdff;
                image: url(assests/images/check_dark.svg);
            }
        """)

    def _init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(14)

        # Header Title
        lbl_title = QLabel("🛡️ Oculo - Gizlilik ve Kullanım Bildirimi")
        lbl_title.setStyleSheet("font-size: 14pt; font-weight: bold; color: #60cdff;")
        layout.addWidget(lbl_title)

        lbl_desc = QLabel("Oculo'yu kullanmaya başlamadan önce lütfen aşağıdaki güvenlik ve gizlilik taahhütlerini inceleyiniz.")
        lbl_desc.setWordWrap(True)
        lbl_desc.setStyleSheet("color: #a0a0a0; font-size: 9.5pt; margin-bottom: 2px;")
        layout.addWidget(lbl_desc)

        # PROMINENT PRIVACY BANNER (Green highlight card)
        privacy_card = QWidget()
        privacy_card.setStyleSheet("""
            QWidget {
                background-color: #12281e;
                border: 1px solid #238636;
                border-radius: 6px;
            }
        """)
        card_layout = QVBoxLayout(privacy_card)
        card_layout.setContentsMargins(14, 12, 14, 12)
        card_layout.setSpacing(6)

        lbl_priv_title = QLabel("🔒 KAMERA GÖRÜNTÜSÜ KESİNLİKLE KAYDEDİLMEZ VEYA PAYLAŞILMAZ")
        lbl_priv_title.setStyleSheet("font-size: 10.5pt; font-weight: bold; color: #4ade80;")
        card_layout.addWidget(lbl_priv_title)

        lbl_priv_text = QLabel(
            "• Web kameranızdan alınan kareler yalnızca anlık olarak bilgisayarınızın geçici RAM belleğinde işlenir.\n"
            "• Hiçbir kamera görüntüsü, yüz taraması veya biyometrik veri sabit diskinize KAYDEDİLMEZ.\n"
            "• İnternete hiçbir görsel veya veri gönderilmez; Oculo tamamen yerel ve çevrimdışı (%100 offline) çalışır."
        )
        lbl_priv_text.setWordWrap(True)
        lbl_priv_text.setStyleSheet("color: #d1fae5; font-size: 9pt; line-height: 140%;")
        card_layout.addWidget(lbl_priv_text)
        layout.addWidget(privacy_card)

        # Additional Terms & Fair Play Info Cards
        terms_widget = QWidget()
        terms_widget.setStyleSheet("""
            QWidget {
                background-color: #2b2b2b;
                border: 1px solid #383838;
                border-radius: 6px;
            }
        """)
        terms_layout = QVBoxLayout(terms_widget)
        terms_layout.setContentsMargins(14, 12, 14, 12)
        terms_layout.setSpacing(10)

        item1_title = QLabel("🎮 Oyun Güvenliği ve Şeffaflık (TruckersMP & Simülatörler)")
        item1_title.setStyleSheet("font-weight: 600; color: #60cdff; font-size: 9.5pt;")
        item1_text = QLabel(
            "Oculo bir hile yazılımı değildir; oyun dosyalarını veya oyun belleğini (RAM) modifiye etmez. "
            "Standart Windows TrackIR paylaşımlı belleği üzerinden sisteme donanımsal bir baş takip kumandası gibi veri sağlar."
        )
        item1_text.setWordWrap(True)
        item1_text.setStyleSheet("color: #cccccc; font-size: 8.5pt;")

        item2_title = QLabel("💡 Ergonomi ve Sağlık Tavsiyesi")
        item2_title.setStyleSheet("font-weight: 600; color: #60cdff; font-size: 9.5pt;")
        item2_text = QLabel(
            "En iyi takip performansı için kameranın monitörün üst/alt ortasında ve yüzünüzün dengeli aydınlatılmış olması önerilir. "
            "Uzun süreli ekran kullanımında göz yorgunluğunu önlemek için düzenli molalar veriniz."
        )
        item2_text.setWordWrap(True)
        item2_text.setStyleSheet("color: #cccccc; font-size: 8.5pt;")

        terms_layout.addWidget(item1_title)
        terms_layout.addWidget(item1_text)
        terms_layout.addWidget(item2_title)
        terms_layout.addWidget(item2_text)
        layout.addWidget(terms_widget)

        # Do not show again checkbox
        self.chk_dont_show = QCheckBox("Bu bilgilendirmeyi sonraki açılışlarda bir daha gösterme")
        self.chk_dont_show.setChecked(True)
        layout.addWidget(self.chk_dont_show)

        layout.addStretch()

        # Action Buttons
        btn_layout = QHBoxLayout()
        btn_layout.setSpacing(12)

        self.btn_quit = QPushButton("Çıkış")
        self.btn_quit.setObjectName("btnSecondary")
        self.btn_quit.setMinimumHeight(36)
        self.btn_quit.setCursor(Qt.PointingHandCursor)
        self.btn_quit.clicked.connect(self.reject)

        self.btn_accept = QPushButton("🚀 Anladım ve Başlat")
        self.btn_accept.setObjectName("btnPrimary")
        self.btn_accept.setMinimumHeight(36)
        self.btn_accept.setCursor(Qt.PointingHandCursor)
        self.btn_accept.clicked.connect(self._on_accept)

        btn_layout.addStretch()
        btn_layout.addWidget(self.btn_quit)
        btn_layout.addWidget(self.btn_accept)
        layout.addLayout(btn_layout)

    def _on_accept(self):
        if self.chk_dont_show.isChecked():
            self.config.privacy_notice_acknowledged = True
            save_config(self.config)
        self.accept()


class WhatsNewDialog(QDialog):
    """Windows 11 Fluent modal displaying release notes when a new version is launched."""
    def __init__(self, config: AppConfig, parent=None):
        super().__init__(parent)
        self.config = config
        from . import __version__, __author__
        self._version = __version__
        self._author = __author__
        self.setWindowTitle(f"Oculo v{__version__} - Sürüm Yenilikleri")
        self.setFixedSize(560, 440)
        self.setWindowFlags(Qt.Dialog | Qt.WindowTitleHint | Qt.WindowCloseButtonHint)
        self._init_theme()
        self._init_ui()
        _apply_widget_theme(self, getattr(config, "theme", "dark") != "light")

    def _init_theme(self):
        self.setStyleSheet("""
            QDialog {
                background-color: #202020;
            }
            QWidget {
                color: #ffffff;
                font-family: 'Segoe UI Variable Text', 'Segoe UI', system-ui, -apple-system, sans-serif;
                font-size: 9.5pt;
            }
            QPushButton#btnPrimary {
                background-color: #0078d4;
                border: 1px solid #0084ea;
                border-radius: 6px;
                padding: 7px 20px;
                font-weight: 600;
                font-size: 9.5pt;
                color: #ffffff;
            }
            QPushButton#btnPrimary:hover {
                background-color: #1084df;
            }
        """)

    def _init_ui(self):
        from .changelog import get_release_note
        note = get_release_note(self._version)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(12)

        # Header row with icon & title
        header_layout = QHBoxLayout()
        header_layout.setSpacing(10)
        icon_lbl = QLabel()
        accent_color = "#60cdff" if self.config.theme != "light" else "#006b93"
        icon_lbl.setPixmap(qta.icon("fa5s.star", color=accent_color).pixmap(22, 22))
        lbl_title = QLabel(f"Oculo v{self._version} — Neler Yeni?")
        lbl_title.setStyleSheet("font-size: 13.5pt; font-weight: bold; color: #60cdff;")
        header_layout.addWidget(icon_lbl)
        header_layout.addWidget(lbl_title)
        header_layout.addStretch()
        layout.addLayout(header_layout)

        lbl_meta = QLabel(
            f"Geliştirici: <b>{self._author}</b> &nbsp;|&nbsp; Sürüm: <b>v{self._version}</b> ({note['date']})"
        )
        lbl_meta.setStyleSheet("color: #a0a0a0; font-size: 9pt;")
        layout.addWidget(lbl_meta)

        # Release notes card
        card = QWidget()
        card.setStyleSheet("""
            QWidget {
                background-color: #2b2b2b;
                border: 1px solid #383838;
                border-radius: 6px;
            }
        """)
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(16, 14, 16, 14)
        card_layout.setSpacing(10)

        lbl_note_title = QLabel(note["title"])
        lbl_note_title.setStyleSheet("font-size: 10.5pt; font-weight: 600; color: #4ade80; border: none;")
        lbl_note_title.setWordWrap(True)
        card_layout.addWidget(lbl_note_title)

        for item in note["highlights"]:
            lbl_item = QLabel(f"•  {item}")
            lbl_item.setWordWrap(True)
            lbl_item.setStyleSheet("color: #e2e8f0; font-size: 9pt; border: none;")
            card_layout.addWidget(lbl_item)

        card_layout.addStretch()
        layout.addWidget(card, 1)

        # Action button
        btn_layout = QHBoxLayout()
        btn_layout.addStretch()
        self.btn_ok = QPushButton("  Harika, Devam Et")
        self.btn_ok.setIcon(qta.icon("fa5s.check", color="#ffffff"))
        self.btn_ok.setIconSize(QSize(14, 14))
        self.btn_ok.setObjectName("btnPrimary")
        self.btn_ok.setMinimumHeight(36)
        self.btn_ok.setCursor(Qt.PointingHandCursor)
        self.btn_ok.clicked.connect(self._on_acknowledge)
        btn_layout.addWidget(self.btn_ok)
        layout.addLayout(btn_layout)

    def _on_acknowledge(self):
        self.config.last_seen_version = self._version
        save_config(self.config)
        self.accept()

    def closeEvent(self, event):
        self.config.last_seen_version = self._version
        save_config(self.config)
        event.accept()


class UpdateAvailableDialog(QDialog):
    """Modal shown live while app is running or at startup when a newer release is published."""
    def __init__(self, new_version: str, release_notes: str, download_url: str, parent=None, mandatory: bool = False):
        super().__init__(parent)
        self._new_version = new_version
        self._download_url = download_url
        from . import __version__, __author__
        self._current_version = __version__
        self._author = __author__
        self.setWindowTitle(f"Oculo - Yeni Güncelleme (v{new_version})")
        self.setFixedSize(520, 380)
        self.setWindowFlags(Qt.Dialog | Qt.WindowTitleHint | Qt.WindowCloseButtonHint)
        self.setStyleSheet("""
            QDialog { background-color: #202020; }
            QWidget {
                color: #ffffff;
                font-family: 'Segoe UI Variable Text', 'Segoe UI', system-ui, -apple-system, sans-serif;
                font-size: 9.5pt;
            }
            QPushButton#btnPrimary {
                background-color: #0078d4; border: 1px solid #0084ea;
                border-radius: 6px; padding: 7px 18px; font-weight: 600; color: #ffffff;
            }
            QPushButton#btnPrimary:hover { background-color: #1084df; }
            QPushButton#btnSecondary {
                background-color: #2d2d2d; border: 1px solid #3c3c3c;
                border-radius: 6px; padding: 7px 16px; color: #cccccc;
            }
            QPushButton#btnSecondary:hover { background-color: #383838; color: #ffffff; }
        """)
        theme = getattr(getattr(parent, "config", None), "theme", "dark")
        accent_color = "#4ade80" if theme != "light" else "#15803d"

        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 18, 22, 18)
        layout.setSpacing(12)

        hdr = QHBoxLayout()
        hdr.setSpacing(10)
        ico = QLabel()
        ico.setPixmap(qta.icon("fa5s.cloud-download-alt", color=accent_color).pixmap(22, 22))
        lbl_t = QLabel(f"Yeni Güncelleme Hazır: v{new_version}")
        lbl_t.setStyleSheet("font-size: 13pt; font-weight: bold; color: #4ade80;")
        hdr.addWidget(ico)
        hdr.addWidget(lbl_t)
        hdr.addStretch()
        layout.addLayout(hdr)

        lbl_sub = QLabel(f"Mevcut sürüm: v{self._current_version}  →  Yeni sürüm: <b>v{new_version}</b> ({self._author})")
        lbl_sub.setStyleSheet("color: #a0a0a0; font-size: 9pt;")
        layout.addWidget(lbl_sub)

        card = QWidget()
        card.setStyleSheet("background-color: #2b2b2b; border: 1px solid #383838; border-radius: 6px;")
        c_layout = QVBoxLayout(card)
        c_layout.setContentsMargins(14, 12, 14, 12)
        notes_text = release_notes.strip() if release_notes.strip() else "Performans, kararlılık ve yeni özellik güncellemeleri."
        lbl_notes = QLabel(notes_text)
        lbl_notes.setWordWrap(True)
        lbl_notes.setStyleSheet("color: #e2e8f0; font-size: 9pt; border: none;")
        c_layout.addWidget(lbl_notes)
        c_layout.addStretch()
        layout.addWidget(card, 1)

        btns = QHBoxLayout()
        btns.addStretch()
        btn_later = QPushButton("Kapat" if mandatory else "Daha Sonra")
        btn_later.setObjectName("btnSecondary")
        btn_later.setMinimumHeight(34)
        btn_later.setCursor(Qt.PointingHandCursor)
        btn_later.clicked.connect(self.reject)

        if self._download_url:
            btn_dl = QPushButton("  Güncellemeyi İndir")
            btn_dl.setIcon(qta.icon("fa5s.download", color="#ffffff"))
        else:
            btn_dl = QPushButton("  Yeniden Başlat ve Uygula")
            btn_dl.setIcon(qta.icon("fa5s.sync-alt", color="#ffffff"))
        btn_dl.setIconSize(QSize(14, 14))
        btn_dl.setObjectName("btnPrimary")
        btn_dl.setMinimumHeight(34)
        btn_dl.setCursor(Qt.PointingHandCursor)
        btn_dl.clicked.connect(self._open_download)

        btns.addWidget(btn_later)
        btns.addWidget(btn_dl)
        layout.addLayout(btns)
        _apply_widget_theme(self, theme != "light")

    def _open_download(self):
        if self._download_url:
            QDesktopServices.openUrl(QUrl(self._download_url))
            self.accept()
            return
        # Local update: restart app cleanly so new version & changelog load
        import subprocess
        self.accept()
        if self.parent() is not None:
            self.parent().close()
        subprocess.Popen([sys.executable] + sys.argv)
        QApplication.quit()


class MainWindow(QMainWindow):
    signal_recenter = Signal()
    signal_toggle = Signal()
    signal_update_available = Signal(str, str, str)
    signal_hotkey_captured = Signal(str, str)
    signal_runtime_ready = Signal(object, bool, str)

    def __init__(
        self,
        config: AppConfig,
        camera: CameraCapture,
        tracker: Optional[GazeTracker],
        output: UnifiedOutput,
        calibrator: CalibrationManager,
        latency_tracker: LatencyTracker
    ):
        super().__init__()
        self.config = config
        self.camera = camera
        self.tracker = tracker
        self.startup_cancelled = threading.Event()
        self.output = output
        self.calibrator = calibrator
        self.latency_tracker = latency_tracker

        self.tracking_active = True
        self.last_frame_id = -1

        # Adaptive 1-Euro Filters for jitter-free, smooth tracking
        self.yaw_filter = OneEuroFilter(
            min_cutoff=self.config.filter_min_cutoff,
            beta=self.config.filter_beta
        )
        self.pitch_filter = OneEuroFilter(
            min_cutoff=self.config.filter_min_cutoff,
            beta=self.config.filter_beta
        )

        self.setWindowTitle("Oculo")
        self.setFixedSize(1120, 725)
        self.setWindowFlags(Qt.Window | Qt.WindowCloseButtonHint | Qt.WindowMinimizeButtonHint)
        self._set_app_icon()
        self._init_theme()
        self._init_ui()
        self.is_dark_theme = True
        self._apply_theme(getattr(self.config, "theme", "dark") != "light")
        self.signal_runtime_ready.connect(self._on_runtime_ready)
        self._init_hotkeys()  # Uses GlobalHotkeyManager

        # Microsoft Store owns update discovery and installation for MSIX packages.

        self.calibration_dialog = None
        self.btn_recenter.setEnabled(False)
        self.btn_calibrate.setEnabled(False)
        self.lbl_status.setText("Oculo başlatılıyor...")

        # High-frequency processing timer (~60+ FPS UI refresh)
        self.process_timer = QTimer(self)
        self.process_timer.timeout.connect(self._tracking_loop_tick)
        self.process_timer.start(10)  # Check at 100 Hz for new frame arrivals

    @Slot(object, bool, str)
    def _on_runtime_ready(self, tracker, camera_started: bool, error_message: str) -> None:
        self.tracker = tracker
        if tracker is not None:
            self.calibration_dialog = CalibrationOverlay(tracker, self.calibrator, self)
            if self.calibrator.model.is_fitted:
                tracker.calibration_predictor = self.calibrator.predict
            self.btn_recenter.setEnabled(True)
            self.btn_calibrate.setEnabled(True)

        if error_message:
            self.lbl_status.setText(error_message)
        elif not camera_started:
            self.lbl_status.setText("Kamera başlatılamadı.")
        elif tracker is not None and tracker._init_error:
            self.lbl_status.setText(f"Takipçi başlatılamadı: {tracker._init_error}")
        else:
            self.lbl_status.setText("🟢 Yüz aranıyor")

    def _set_app_icon(self):
        from PySide6.QtGui import QIcon
        for folder in ["assests", "assets"]:
            ico = resolve_resource(folder, "images", "oculo_icon.ico")
            png = resolve_resource(folder, "images", "oculo_icon_512.png")
            if os.path.exists(ico):
                self.setWindowIcon(QIcon(ico))
                return
            elif os.path.exists(png):
                self.setWindowIcon(QIcon(png))
                return

    def _init_theme(self):
        self.setStyleSheet("""
            QMainWindow {
                background-color: #202020;
            }
            QWidget {
                color: #ffffff;
                font-family: 'Segoe UI Variable Text', 'Segoe UI', system-ui, -apple-system, sans-serif;
                font-size: 9.5pt;
            }

            /* Windows 11 Fluent Card Containers */
            QGroupBox {
                background-color: #2b2b2b;
                border: 1px solid #383838;
                border-radius: 6px;
                margin-top: 11px;
                padding: 10px 12px 8px 12px;
                font-weight: 600;
            }
            QGroupBox::title {
                subcontrol-origin: margin;
                subcontrol-position: top left;
                left: 12px;
                top: -2px;
                padding: 0 6px;
                color: #60cdff;
                background-color: #202020;
                font-size: 9.5pt;
                font-weight: 600;
            }

            /* Windows 11 Fluent PushButtons */
            QPushButton {
                background-color: #2d2d2d;
                border: 1px solid #3c3c3c;
                border-radius: 6px;
                padding: 6px 14px;
                font-weight: 500;
                font-size: 9.5pt;
                color: #ffffff;
            }
            QPushButton:hover {
                background-color: #383838;
                border-color: #4d4d4d;
            }
            QPushButton:pressed {
                background-color: #222222;
                color: rgba(255, 255, 255, 0.75);
            }

            /* Windows 11 Accent Button */
            QPushButton#btnPrimary {
                background-color: #0078d4;
                border: 1px solid #0084ea;
                color: #ffffff;
                font-weight: 600;
            }
            QPushButton#btnPrimary:hover {
                background-color: #1084df;
                border-color: #2592ed;
            }
            QPushButton#btnPrimary:pressed {
                background-color: #006cbe;
            }

            QPushButton#btnSecondary {
                background-color: #2d2d2d;
                border: 1px solid #3c3c3c;
                color: #cccccc;
            }
            QPushButton#btnSecondary:hover {
                background-color: #383838;
                color: #ffffff;
                border-color: #555555;
            }

            QPushButton#btnLink {
                background-color: transparent;
                border: none;
                color: #aaaaaa;
                padding: 2px 6px;
                font-size: 8.5pt;
            }
            QPushButton#btnLink:hover {
                color: #60cdff;
                text-decoration: underline;
            }

            QPushButton#btnStop {
                background-color: #c42b1c;
                border: 1px solid #d83b01;
                color: #ffffff;
                font-weight: 600;
            }
            QPushButton#btnStop:hover {
                background-color: #d13438;
            }

            QPushButton#btnStart {
                background-color: #0f7b0f;
                border: 1px solid #138913;
                color: #ffffff;
                font-weight: 600;
            }
            QPushButton#btnStart:hover {
                background-color: #159e15;
            }

            QPushButton#btnIcon {
                background-color: #2d2d2d;
                border: 1px solid #3c3c3c;
                border-radius: 6px;
                padding: 0px;
                font-size: 13px;
                color: #ffffff;
            }
            QPushButton#btnIcon:hover {
                background-color: #383838;
                border-color: #60cdff;
            }

            /* Windows 11 Fluent Slider */
            QSlider::groove:horizontal {
                height: 4px;
                background: #484848;
                border-radius: 2px;
            }
            QSlider::sub-page:horizontal {
                background: #60cdff;
                border-radius: 2px;
            }
            QSlider::handle:horizontal {
                background: #60cdff;
                border: 3px solid #202020;
                width: 16px;
                margin-top: -6px;
                margin-bottom: -6px;
                border-radius: 6px;
            }
            QSlider::handle:horizontal:hover {
                background: #ffffff;
                border: 3px solid #60cdff;
            }

            /* Windows 11 Dropdown ComboBox */
            QComboBox {
                background-color: #2d2d2d;
                border: 1px solid #3c3c3c;
                border-bottom: 2px solid #555555;
                border-radius: 6px;
                padding: 5px 12px;
                padding-right: 28px;
                color: #ffffff;
                font-weight: 500;
            }
            QComboBox:hover {
                background-color: #353535;
                border-bottom: 2px solid #60cdff;
            }
            QComboBox:focus {
                background-color: #353535;
                border-bottom: 2px solid #60cdff;
            }
            QComboBox::drop-down {
                subcontrol-origin: padding;
                subcontrol-position: top right;
                width: 24px;
                border: none;
                background-color: transparent;
            }
            QComboBox::down-arrow {
                image: url(assests/images/arrow_down.svg);
                width: 10px;
                height: 6px;
                margin-right: 8px;
            }
            QComboBox QAbstractItemView {
                background-color: #2b2b2b;
                border: 1px solid #3c3c3c;
                border-radius: 6px;
                selection-background-color: #383838;
                selection-color: #60cdff;
                color: #ffffff;
                padding: 4px;
                outline: none;
            }

            /* Windows 11 CheckBox */
            QCheckBox {
                spacing: 8px;
                color: #ffffff;
                font-weight: 500;
                min-height: 24px;
            }
            QCheckBox::indicator {
                width: 18px;
                height: 18px;
                border-radius: 6px;
                border: 1px solid #666666;
                background-color: #2d2d2d;
            }
            QCheckBox::indicator:hover {
                border-color: #888888;
                background-color: #353535;
            }
            QCheckBox::indicator:checked {
                background-color: #60cdff;
                border-color: #60cdff;
                image: url(assests/images/check_dark.svg);
            }

            /* Windows 11 Tooltip */
            QToolTip {
                background-color: #2b2b2b;
                color: #ffffff;
                border: 1px solid #444444;
                border-radius: 6px;
                padding: 4px 8px;
                font-size: 9pt;
            }
        """)

    def _apply_theme(self, to_dark: bool):
        _apply_widget_theme(self, to_dark, from_dark=self.is_dark_theme)
        self.is_dark_theme = to_dark
        self.config.theme = "dark" if to_dark else "light"
        if to_dark:
            self.right_scroll.setStyleSheet("")
            self.right_scroll.viewport().setStyleSheet("")
            self.right_scroll.widget().setStyleSheet("")
            for section in self.findChildren(QGroupBox):
                section.setStyleSheet("")
        else:
            self.right_scroll.setStyleSheet(
                "QScrollArea { background-color: #f8fafc; border: none; }"
            )
            self.right_scroll.viewport().setStyleSheet("background-color: #f8fafc;")
            self.right_scroll.widget().setStyleSheet("background-color: #f8fafc;")
            for section in self.findChildren(QGroupBox):
                section.setStyleSheet(
                    "QGroupBox { background-color: #fcfcfc; }"
                )
        muted_icon_color = "#cccccc" if to_dark else "#475569"
        secondary_icon_color = "#aaaaaa" if to_dark else "#64748c"
        self.btn_recenter.setIcon(qta.icon("fa5s.crosshairs", color=muted_icon_color))
        self.btn_calibrate.setIcon(qta.icon("fa5s.bullseye", color=muted_icon_color))
        self.btn_refresh_cam.setIcon(qta.icon("fa5s.sync-alt", color=secondary_icon_color))
        self.btn_hk_rec_capture.setIcon(qta.icon("fa5s.keyboard", color=secondary_icon_color))
        self.btn_hk_tog_capture.setIcon(qta.icon("fa5s.keyboard", color=secondary_icon_color))
        self.btn_reset_defaults.setIcon(qta.icon("fa5s.undo-alt", color=secondary_icon_color))
        self.btn_theme.setText("☀ Aydınlık Tema" if to_dark else "☾ Karanlık Tema")
        self.btn_theme.setToolTip(
            "Aydınlık temaya geç" if to_dark else "Karanlık temaya geç"
        )

    def _toggle_theme(self):
        self._apply_theme(not self.is_dark_theme)
        if not save_config(self.config):
            QMessageBox.warning(
                self,
                "Tema Tercihi Kaydedilemedi",
                "Tema değiştirildi ancak tercihiniz config.json dosyasına kaydedilemedi.",
            )

    def _set_theme_aware_stylesheet(self, widget: QWidget, stylesheet: str):
        if not self.is_dark_theme:
            stylesheet = _transform_stylesheet_theme(stylesheet, to_dark=False)
        widget.setStyleSheet(stylesheet)

    def _init_ui(self):
        main_widget = QWidget()
        self.setCentralWidget(main_widget)
        main_layout = QHBoxLayout(main_widget)
        main_layout.setContentsMargins(14, 10, 14, 10)
        main_layout.setSpacing(14)

        # LEFT PANE: Video Preview & Live Metrics (Fixed 500px width)
        left_widget = QWidget()
        left_widget.setFixedWidth(500)
        left_pane = QVBoxLayout(left_widget)
        left_pane.setContentsMargins(0, 0, 0, 0)
        left_pane.setSpacing(10)

        # Video Preview Display
        self.preview_label = QLabel()
        self.preview_label.setFixedSize(500, 375)
        self.preview_label.setAlignment(Qt.AlignCenter)
        self.preview_label.setStyleSheet("background-color: #141414; border-radius: 6px; border: 1px solid #333333;")
        self.preview_label.setText("Önizleme Kapalı veya Kamera Bekleniyor")
        left_pane.addWidget(self.preview_label)

        # Metrics Panel (Windows 11 Hardware Telemetry Tile Badges)
        metrics_box = QGroupBox("Canlı Telemetri ve Performans")
        metrics_layout = QGridLayout(metrics_box)
        metrics_layout.setContentsMargins(10, 16, 10, 10)
        metrics_layout.setVerticalSpacing(8)
        metrics_layout.setHorizontalSpacing(10)

        chip_style = "background-color: #262626; border: 1px solid #383838; border-radius: 6px; padding: 6px 10px;"
        self.lbl_latency = QLabel("⚡ Gecikme: 0.0 ms")
        self.lbl_latency.setStyleSheet(chip_style + " font-weight: 600; font-size: 12px; color: #4ade80;")
        self.lbl_latency.setToolTip("Kamera karesi yakalamadan TrackIR bellek gönderimine kadar toplam gecikme")

        self.lbl_fps = QLabel("🎯 FPS: 0.0")
        self.lbl_fps.setStyleSheet(chip_style + " font-weight: 600; font-size: 12px; color: #60cdff;")
        self.lbl_fps.setToolTip("Kamera ve yapay zeka işleme karesi / saniye")

        self.lbl_pose = QLabel("🧭 Açı: Y +0.0° | P +0.0°")
        self.lbl_pose.setStyleSheet(chip_style + " font-weight: 600; font-size: 12px; color: #f3f4f6;")
        self.lbl_pose.setToolTip("Oyun çıktısı açıları (Yaw / Pitch)")

        self.lbl_status = QLabel("🟢 Entegrasyon: Aktif")
        self.lbl_status.setStyleSheet(chip_style + " font-weight: 600; font-size: 12px; color: #4ade80;")
        self.lbl_status.setToolTip("TrackIR / FreeTrack doğrudan oyun bellek bağlantısı")

        metrics_layout.addWidget(self.lbl_latency, 0, 0)
        metrics_layout.addWidget(self.lbl_fps, 0, 1)
        metrics_layout.addWidget(self.lbl_pose, 1, 0)
        metrics_layout.addWidget(self.lbl_status, 1, 1)
        left_pane.addWidget(metrics_box)
        left_pane.addStretch()

        # Session Controls
        session_box = QGroupBox("Oturum Kontrolleri")
        btn_layout = QHBoxLayout(session_box)
        btn_layout.setContentsMargins(8, 8, 8, 8)
        btn_layout.setSpacing(10)

        self.btn_toggle_tracking = QPushButton("  Durdur")
        self.btn_toggle_tracking.setIcon(qta.icon("fa5s.pause", color="#ffffff"))
        self.btn_toggle_tracking.setIconSize(QSize(16, 16))
        self.btn_toggle_tracking.setObjectName("btnStop")
        self.btn_toggle_tracking.setMinimumHeight(36)
        self.btn_toggle_tracking.setCursor(Qt.PointingHandCursor)
        self.btn_toggle_tracking.clicked.connect(self._toggle_tracking)

        self.btn_recenter = QPushButton("  Merkezi Sıfırla")
        self.btn_recenter.setIcon(qta.icon("fa5s.crosshairs", color="#cccccc"))
        self.btn_recenter.setIconSize(QSize(16, 16))
        self.btn_recenter.setObjectName("btnSecondary")
        self.btn_recenter.setMinimumHeight(36)
        self.btn_recenter.setCursor(Qt.PointingHandCursor)
        self.btn_recenter.clicked.connect(self._recenter)

        self.btn_calibrate = QPushButton("  Kalibrasyon")
        self.btn_calibrate.setIcon(qta.icon("fa5s.bullseye", color="#cccccc"))
        self.btn_calibrate.setIconSize(QSize(16, 16))
        self.btn_calibrate.setObjectName("btnSecondary")
        self.btn_calibrate.setMinimumHeight(36)
        self.btn_calibrate.setCursor(Qt.PointingHandCursor)
        self.btn_calibrate.clicked.connect(self._start_calibration)

        btn_layout.addWidget(self.btn_toggle_tracking)
        btn_layout.addWidget(self.btn_recenter)
        btn_layout.addWidget(self.btn_calibrate)
        left_pane.addWidget(session_box)

        main_layout.addWidget(left_widget)

        # RIGHT PANE: Tuning Controls & Configuration (Fixed 550px width)
        right_container = QWidget()
        right_container.setFixedWidth(570)
        right_container_layout = QVBoxLayout(right_container)
        right_container_layout.setContentsMargins(0, 0, 0, 0)
        right_container_layout.setSpacing(6)

        self.right_scroll = QScrollArea()
        self.right_scroll.setWidgetResizable(True)
        self.right_scroll.setFrameShape(QFrame.NoFrame)

        right_widget = QWidget()
        right_widget.setFixedWidth(550)
        right_pane = QVBoxLayout(right_widget)
        right_pane.setContentsMargins(0, 0, 0, 0)
        right_pane.setSpacing(7)

        # Camera Settings (Windows 11 Separated Picker & Grid Layout)
        cam_box = QGroupBox("Kamera Ayarları")
        cam_v_layout = QVBoxLayout(cam_box)
        cam_v_layout.setContentsMargins(10, 10, 10, 8)
        cam_v_layout.setSpacing(6)

        self.combo_cam = QComboBox()
        self.combo_cam.setFixedHeight(32)
        cameras = CameraCapture.list_cameras(active_index=self.config.camera_index)
        for c in cameras:
            self.combo_cam.addItem(c["name"], c["index"])
        self.combo_cam.setCurrentIndex(min(self.config.camera_index, self.combo_cam.count() - 1))
        self.combo_cam.currentIndexChanged.connect(self._on_camera_changed)

        self.btn_refresh_cam = QPushButton()
        self.btn_refresh_cam.setIcon(qta.icon("fa5s.sync-alt", color="#aaaaaa"))
        self.btn_refresh_cam.setIconSize(QSize(14, 14))
        self.btn_refresh_cam.setObjectName("btnIcon")
        self.btn_refresh_cam.setToolTip("Kamera listesini yenile (Yeni takılan telefon veya webcami bul)")
        self.btn_refresh_cam.setFixedSize(32, 32)
        self.btn_refresh_cam.setCursor(Qt.PointingHandCursor)
        self.btn_refresh_cam.clicked.connect(self._refresh_camera_list)

        cam_picker_layout = QHBoxLayout()
        cam_picker_layout.setSpacing(8)
        lbl_cam = QLabel("Kamera:")
        lbl_cam.setStyleSheet("font-weight: 500; color: #d0d0d0;")
        cam_picker_layout.addWidget(lbl_cam)
        cam_picker_layout.addWidget(self.combo_cam, 1)
        cam_picker_layout.addWidget(self.btn_refresh_cam)
        cam_v_layout.addLayout(cam_picker_layout)

        self.chk_clean_preview = QCheckBox("Sade Çizim")
        self.chk_clean_preview.setChecked(self.config.clean_preview)
        self.chk_clean_preview.toggled.connect(self._on_clean_preview_toggled)
        self.chk_clean_preview.setToolTip(
            "Önizlemede yalnızca temel takip işaretlerini gösterir. Takip ve oyun çıktısını değiştirmez."
        )

        self.chk_preview = QCheckBox("Canlı Önizleme")
        self.chk_preview.setChecked(self.config.preview_enabled)
        self.chk_preview.toggled.connect(self._on_preview_toggled)
        self.chk_preview.setToolTip(
            "Kamera görüntüsünü gösterir. Kapatmak takibi durdurmaz; yalnızca önizleme çizimini kapatır."
        )

        # 2x2 Clean Grid for Checkboxes (equal 50% width columns, no overlap)
        chk_grid = QGridLayout()
        chk_grid.setContentsMargins(0, 2, 0, 2)
        chk_grid.setHorizontalSpacing(24)
        chk_grid.setVerticalSpacing(4)
        chk_grid.setColumnStretch(0, 1)
        chk_grid.setColumnStretch(1, 1)
        chk_grid.addWidget(self.chk_preview, 0, 0)
        cam_v_layout.addLayout(chk_grid)

        self.lbl_integration = QLabel("🎮 ETS2 / ATS Oyun Entegrasyonu: Aktif (Doğrudan Bellek Bağlantısı)")
        self.lbl_integration.setStyleSheet("color: #4ade80; font-size: 11px; font-weight: 500;")
        cam_v_layout.addWidget(self.lbl_integration)
        right_pane.addWidget(cam_box)

        # Head / Eye Weight Slider
        fusion_box = QGroupBox("Füzyon Ağırlığı (Baş vs Göz)")
        fusion_box.setToolTip(
            "Baş dönüşü ile göz bakışının oyun kamerasına ne kadar katkı vereceğini ayarlar. "
            "Toplamları daima %100'dür."
        )
        fusion_layout = QVBoxLayout(fusion_box)
        fusion_layout.setContentsMargins(8, 8, 8, 6)
        fusion_layout.setSpacing(5)
        self.slider_head_weight = QSlider(Qt.Horizontal)
        self.slider_head_weight.setRange(0, 100)
        self.slider_head_weight.setValue(int(self.config.head_weight * 100))
        self.slider_head_weight.valueChanged.connect(self._on_weight_changed)
        self.lbl_weights, self.lbl_weights_help = self._make_collapsible_slider(
            self.slider_head_weight,
            f"Baş: {self.config.head_weight:.2f} | Göz: {self.config.eye_weight:.2f}",
            "Baş dönüşü ile göz bakışının oyun kamerasına katkısını ayarlar. "
            "Göz takibiniz kararsızsa baş ağırlığını yüksek tutun."
        )
        self.chk_eye_only = QCheckBox("Yalnızca göz hareketini kullan")
        self.chk_eye_only.setChecked(self.config.eye_only)
        self.chk_eye_only.setToolTip(
            "Baş dönüşünü yok sayar. Yalnızca gözlerinizle bakış yönlendirmesi içindir; "
            "çoğu kullanıcı için kapalı kalmalıdır."
        )
        fusion_layout.addWidget(self.lbl_weights)
        fusion_layout.addWidget(self.lbl_weights_help)
        fusion_layout.addWidget(self.slider_head_weight)
        fusion_layout.addWidget(self.chk_eye_only)

        game_box = QGroupBox("Oyun Hissi")
        game_layout = QGridLayout(game_box)
        game_layout.setContentsMargins(8, 8, 8, 6)
        game_layout.setVerticalSpacing(5)
        game_layout.setHorizontalSpacing(8)
        game_box.setToolTip(
            "Ölü bölge küçük ve istemsiz hareketleri süzer. Hassasiyet, başınızı çevirdiğinizde "
            "oyun kamerasının ne kadar döneceğini belirler."
        )

        # Yaw Deadzone
        self.slider_dz_yaw = QSlider(Qt.Horizontal)
        self.slider_dz_yaw.setRange(0, 50)
        self.slider_dz_yaw.setValue(int(self.config.deadzone_yaw * 10))
        self.lbl_dz_yaw, self.lbl_dz_yaw_help = self._make_collapsible_slider(
            self.slider_dz_yaw,
            f"Ölü Bölge: {self.config.deadzone_yaw:.1f}°",
            "Küçük merkez hareketlerini yok sayar. Artırmak titreşimi azaltır, dönüşü zorlaştırır."
        )
        self.lbl_dz_yaw_help.setToolTip(
            "Başınız bu açıyı aşana kadar oyun kamerası hareket etmez. Artırmak titreşimi azaltır, "
            "ancak aynalara dönmek için daha fazla baş hareketi gerekir."
        )
        self.slider_dz_yaw.valueChanged.connect(lambda v: self.lbl_dz_yaw.setText(f"Ölü Bölge: {v/10.0:.1f}°"))

        # Yaw Sensitivity
        self.slider_sens_yaw = QSlider(Qt.Horizontal)
        self.slider_sens_yaw.setRange(5, 50)
        self.slider_sens_yaw.setValue(int(self.config.sensitivity_yaw * 10))
        self.lbl_sens_yaw, self.lbl_sens_yaw_help = self._make_collapsible_slider(
            self.slider_sens_yaw,
            f"Sağa/Sola Hassasiyet: {self.config.sensitivity_yaw:.1f}x",
            "Oyundaki sağ/sol dönüş miktarıdır. Artırmak aynalara dönmeyi kolaylaştırır."
        )
        self.lbl_sens_yaw_help.setToolTip(
            "Sağa/sola dönüş miktarını ayarlar. Artırmak aynalara bakmayı kolaylaştırır; "
            "azaltmak daha küçük ve hassas dönüş sağlar. Yeşil ok oyun yönünü gösterir."
        )
        self.slider_sens_yaw.valueChanged.connect(lambda v: self.lbl_sens_yaw.setText(f"Sağa/Sola Hassasiyet: {v/10.0:.1f}x"))

        # Pitch Sensitivity
        self.slider_sens_pitch = QSlider(Qt.Horizontal)
        self.slider_sens_pitch.setRange(5, 40)
        self.slider_sens_pitch.setValue(int(self.config.sensitivity_pitch * 10))
        self.lbl_sens_pitch, self.lbl_sens_pitch_help = self._make_collapsible_slider(
            self.slider_sens_pitch,
            f"Yukarı/Aşağı Hassasiyet: {self.config.sensitivity_pitch:.1f}x",
            "Oyundaki yukarı/aşağı dönüş miktarıdır; gösterge ve dikiz aynası için kullanılır."
        )
        self.lbl_sens_pitch_help.setToolTip(
            "Yukarı/aşağı bakışın oyun kamerasına ne kadar aktarılacağını ayarlar. "
            "Artırmak gösterge paneline veya dikiz aynasına bakmayı kolaylaştırır."
        )
        self.slider_sens_pitch.valueChanged.connect(lambda v: self.lbl_sens_pitch.setText(f"Yukarı/Aşağı Hassasiyet: {v/10.0:.1f}x"))

        # Curve Power (Yaw)
        self.slider_curve_yaw = QSlider(Qt.Horizontal)
        self.slider_curve_yaw.setRange(10, 25)
        self.slider_curve_yaw.setValue(int(self.config.curve_power_yaw * 10))
        self.lbl_curve_yaw, self.lbl_curve_yaw_help = self._make_collapsible_slider(
            self.slider_curve_yaw,
            f"Yatay Dönüş Eğrisi: {self.config.curve_power_yaw:.2f}",
            "İleri ayar: merkez çevresindeki küçük dönüşleri hassas, büyük dönüşleri daha hızlı yapar. "
            "1.0 doğrusal tepkidir."
        )
        self.slider_curve_yaw.valueChanged.connect(lambda v: self.lbl_curve_yaw.setText(f"Yatay Dönüş Eğrisi: {v/10.0:.2f}"))

        game_layout.addWidget(self.lbl_dz_yaw, 0, 0, 1, 2)
        game_layout.addWidget(self.lbl_dz_yaw_help, 1, 0, 1, 2)
        game_layout.addWidget(self.slider_dz_yaw, 2, 0, 1, 2)
        game_layout.addWidget(self.lbl_sens_yaw, 3, 0, 1, 2)
        game_layout.addWidget(self.lbl_sens_yaw_help, 4, 0, 1, 2)
        game_layout.addWidget(self.slider_sens_yaw, 5, 0, 1, 2)
        game_layout.addWidget(self.lbl_sens_pitch, 6, 0, 1, 2)
        game_layout.addWidget(self.lbl_sens_pitch_help, 7, 0, 1, 2)
        game_layout.addWidget(self.slider_sens_pitch, 8, 0, 1, 2)
        right_pane.addWidget(game_box)

        # Advanced curve tuning
        curve_box = QGroupBox("Yatay Dönüş Eğrisi")
        curve_layout = QGridLayout(curve_box)
        curve_layout.setContentsMargins(8, 8, 8, 6)
        curve_layout.setVerticalSpacing(5)
        curve_layout.addWidget(self.lbl_curve_yaw, 0, 0, 1, 2)
        curve_layout.addWidget(self.lbl_curve_yaw_help, 1, 0, 1, 2)
        curve_layout.addWidget(self.slider_curve_yaw, 2, 0, 1, 2)

        # Advanced filter tuning
        filter_box = QGroupBox("One Euro Titreme Azaltma Filtresi")
        filter_box.setToolTip(
            "Takipteki küçük titreşimleri azaltır. Fazla yumuşatma hareketi geciktirebilir; "
            "önce varsayılan değerleri kullanmanız önerilir."
        )
        filter_layout = QGridLayout(filter_box)
        filter_layout.setContentsMargins(8, 8, 8, 6)
        filter_layout.setVerticalSpacing(5)
        filter_layout.setHorizontalSpacing(8)

        self.slider_filter_min = QSlider(Qt.Horizontal)
        self.slider_filter_min.setRange(1, 30)
        self.slider_filter_min.setValue(int(self.config.filter_min_cutoff * 10))
        self.lbl_filter_min, self.lbl_filter_min_help = self._make_collapsible_slider(
            self.slider_filter_min,
            f"Titreme Azaltma: {self.config.filter_min_cutoff:.2f} Hz",
            "Düşük hızlarda ne kadar yumuşatma uygulanacağını belirler. Azaltmak titreşimi azaltır "
            "ama tepkiyi yavaşlatabilir."
        )
        self.slider_filter_min.valueChanged.connect(lambda v: self.lbl_filter_min.setText(f"Titreme Azaltma: {v/10.0:.2f} Hz"))

        self.slider_filter_beta = QSlider(Qt.Horizontal)
        self.slider_filter_beta.setRange(1, 100)
        self.slider_filter_beta.setValue(int(self.config.filter_beta * 1000))
        self.lbl_filter_beta, self.lbl_filter_beta_help = self._make_collapsible_slider(
            self.slider_filter_beta,
            f"Hız Tepkisi: {self.config.filter_beta:.3f}",
            "Hızlı dönüşlerde filtrenin ne kadar gevşeyeceğini ayarlar. Yükseltmek hızlı harekete tepkiyi artırır."
        )
        self.slider_filter_beta.valueChanged.connect(lambda v: self.lbl_filter_beta.setText(f"Hız Tepkisi: {v/1000.0:.3f}"))

        filter_layout.addWidget(self.lbl_filter_min, 0, 0, 1, 2)
        filter_layout.addWidget(self.lbl_filter_min_help, 1, 0, 1, 2)
        filter_layout.addWidget(self.slider_filter_min, 2, 0, 1, 2)
        filter_layout.addWidget(self.lbl_filter_beta, 3, 0, 1, 2)
        filter_layout.addWidget(self.lbl_filter_beta_help, 4, 0, 1, 2)
        filter_layout.addWidget(self.slider_filter_beta, 5, 0, 1, 2)
        self.btn_advanced_settings = QPushButton("Gelişmiş ayarları göster")
        self.btn_advanced_settings.setCheckable(True)
        self.btn_advanced_settings.setToolTip(
            "Baş-göz karışımı, dönüş eğrisi, titreşim filtresi ve önizleme görünümünü açar. "
            "Bu seçenekler çoğu kullanıcı için varsayılan kalmalıdır."
        )
        self.advanced_settings = QWidget()
        advanced_layout = QVBoxLayout(self.advanced_settings)
        advanced_layout.setContentsMargins(2, 2, 8, 2)
        advanced_layout.setSpacing(6)
        advanced_layout.addWidget(fusion_box)
        advanced_layout.addWidget(curve_box)
        advanced_layout.addWidget(filter_box)
        advanced_layout.addWidget(self.chk_clean_preview)
        advanced_layout.addStretch()
        self.advanced_settings.hide()
        self.btn_advanced_settings.toggled.connect(self._toggle_advanced_settings)

        # ── Tuş Atama (Minimal Single-Row Hotkey Assignment) ───────────────
        hotkey_box = QGroupBox("Kısayol Tuşları")
        hotkey_box.setToolTip("Oyun içinde çalışan kısayol tuşlarını buradan seçebilir veya klavye/direksiyon düğmesine basarak atayabilirsiniz.")
        hotkey_v = QVBoxLayout(hotkey_box)
        hotkey_v.setContentsMargins(10, 10, 10, 8)
        hotkey_v.setSpacing(4)

        hotkey_row = QHBoxLayout()
        hotkey_row.setSpacing(6)

        # Recenter key
        lbl_hk_rec = QLabel("Sıfırla:")
        lbl_hk_rec.setStyleSheet("color: #d0d0d0;")
        self.combo_hk_recenter = QComboBox()
        self.combo_hk_recenter.setFixedHeight(28)
        self.combo_hk_recenter.setMinimumWidth(95)
        for key_name in SUPPORTED_KEYS:
            self.combo_hk_recenter.addItem(key_name)
        saved_rec = getattr(self.config, "hotkey_recenter", "F9")
        for i in range(self.combo_hk_recenter.count()):
            if self.combo_hk_recenter.itemText(i).casefold() == saved_rec.casefold():
                self.combo_hk_recenter.setCurrentIndex(i)
                break
        else:
            self.combo_hk_recenter.addItem(saved_rec)
            self.combo_hk_recenter.setCurrentIndex(self.combo_hk_recenter.count() - 1)
        self.combo_hk_recenter.currentTextChanged.connect(self._on_hotkey_recenter_changed)

        self.btn_hk_rec_capture = QPushButton()
        self.btn_hk_rec_capture.setIcon(qta.icon("fa5s.keyboard", color="#aaaaaa"))
        self.btn_hk_rec_capture.setIconSize(QSize(13, 13))
        self.btn_hk_rec_capture.setToolTip("Tek tuş, Ctrl/Alt/Shift + ana tuş veya direksiyon düğmesi ata")
        self.btn_hk_rec_capture.setFixedSize(28, 28)
        self.btn_hk_rec_capture.setObjectName("btnIcon")
        self.btn_hk_rec_capture.clicked.connect(lambda: self._start_key_capture("recenter"))

        # Toggle tracking key
        lbl_hk_tog = QLabel("Durdur/Başlat:")
        lbl_hk_tog.setStyleSheet("color: #d0d0d0; margin-left: 8px;")
        self.combo_hk_toggle = QComboBox()
        self.combo_hk_toggle.setFixedHeight(28)
        self.combo_hk_toggle.setMinimumWidth(95)
        for key_name in SUPPORTED_KEYS:
            self.combo_hk_toggle.addItem(key_name)
        saved_tog = getattr(self.config, "hotkey_toggle_tracking", "F10")
        for i in range(self.combo_hk_toggle.count()):
            if self.combo_hk_toggle.itemText(i).casefold() == saved_tog.casefold():
                self.combo_hk_toggle.setCurrentIndex(i)
                break
        else:
            self.combo_hk_toggle.addItem(saved_tog)
            self.combo_hk_toggle.setCurrentIndex(self.combo_hk_toggle.count() - 1)
        self.combo_hk_toggle.currentTextChanged.connect(self._on_hotkey_toggle_changed)

        self.btn_hk_tog_capture = QPushButton()
        self.btn_hk_tog_capture.setIcon(qta.icon("fa5s.keyboard", color="#aaaaaa"))
        self.btn_hk_tog_capture.setIconSize(QSize(13, 13))
        self.btn_hk_tog_capture.setToolTip("Tek tuş, Ctrl/Alt/Shift + ana tuş veya direksiyon düğmesi ata")
        self.btn_hk_tog_capture.setFixedSize(28, 28)
        self.btn_hk_tog_capture.setObjectName("btnIcon")
        self.btn_hk_tog_capture.clicked.connect(lambda: self._start_key_capture("toggle"))

        hotkey_row.addWidget(lbl_hk_rec)
        hotkey_row.addWidget(self.combo_hk_recenter, 1)
        hotkey_row.addWidget(self.btn_hk_rec_capture)
        hotkey_row.addWidget(lbl_hk_tog)
        hotkey_row.addWidget(self.combo_hk_toggle, 1)
        hotkey_row.addWidget(self.btn_hk_tog_capture)
        hotkey_v.addLayout(hotkey_row)

        self.lbl_hotkey_help = QLabel()
        self.lbl_hotkey_help.setWordWrap(True)
        self.lbl_hotkey_help.setStyleSheet("color: #aaaaaa; font-size: 8.5pt;")
        hotkey_v.addWidget(self.lbl_hotkey_help)
        self._update_hotkey_help()

        lbl_hotkey_admin_note = QLabel(
            "Yönetici olarak çalıştırılan oyunlarda kısayolların sorunsuz çalışabilmesi için <b>Oculo</b>'yu da yönetici olarak çalıştırmanız gerekir."
        )
        lbl_hotkey_admin_note.setWordWrap(True)
        lbl_hotkey_admin_note.setStyleSheet("color: #ffff00; font-size: 9pt;")
        hotkey_v.addWidget(lbl_hotkey_admin_note)

        # Key capture status label (hidden when idle so box stays minimal)
        self.lbl_capture_status = QLabel("")
        self.lbl_capture_status.setStyleSheet("color: #fbbf24; font-size: 8.5pt; font-style: italic;")
        self.lbl_capture_status.hide()
        hotkey_v.addWidget(self.lbl_capture_status)

        right_pane.addWidget(hotkey_box)
        right_pane.addWidget(self.btn_advanced_settings)
        right_pane.addWidget(self.advanced_settings)
        right_pane.addStretch()

        # ── Action Buttons (Save & Reset & Privacy) ─────────────────────────
        btn_action_layout = QHBoxLayout()
        btn_action_layout.setSpacing(8)

        self.btn_save = QPushButton("  Ayarları Kaydet")
        self.btn_save.setIcon(qta.icon("fa5s.save", color="#ffffff"))
        self.btn_save.setIconSize(QSize(15, 15))
        self.btn_save.setObjectName("btnPrimary")
        self.btn_save.setMinimumHeight(36)
        self.btn_save.setCursor(Qt.PointingHandCursor)
        self.btn_save.clicked.connect(self._save_settings)

        self.btn_reset_defaults = QPushButton("  Varsayılana Sıfırla")
        self.btn_reset_defaults.setIcon(qta.icon("fa5s.undo-alt", color="#aaaaaa"))
        self.btn_reset_defaults.setIconSize(QSize(14, 14))
        self.btn_reset_defaults.setObjectName("btnSecondary")
        self.btn_reset_defaults.setMinimumHeight(36)
        self.btn_reset_defaults.setCursor(Qt.PointingHandCursor)
        self.btn_reset_defaults.clicked.connect(self._reset_to_defaults)

        self.btn_privacy = QPushButton("Gizlilik && Koşullar")
        self.btn_privacy.setObjectName("btnLink")
        self.btn_privacy.setFlat(True)
        self.btn_privacy.setMinimumHeight(24)
        self.btn_privacy.setCursor(Qt.PointingHandCursor)
        self.btn_privacy.clicked.connect(self._show_privacy_dialog)

        self.btn_about = QPushButton("Hakkında")
        self.btn_about.setObjectName("btnLink")
        self.btn_about.setFlat(True)
        self.btn_about.setMinimumHeight(24)
        self.btn_about.setCursor(Qt.PointingHandCursor)
        self.btn_about.clicked.connect(self._show_about_dialog)

        self.btn_theme = QPushButton()
        self.btn_theme.setObjectName("btnLink")
        self.btn_theme.setFlat(True)
        self.btn_theme.setMinimumHeight(24)
        self.btn_theme.setCursor(Qt.PointingHandCursor)
        self.btn_theme.clicked.connect(self._toggle_theme)

        btn_action_layout.addWidget(self.btn_save)
        btn_action_layout.addWidget(self.btn_reset_defaults)
        privacy_link_layout = QHBoxLayout()
        privacy_link_layout.addStretch()
        privacy_link_layout.addWidget(self.btn_privacy)
        privacy_link_layout.addWidget(self.btn_about)
        privacy_link_layout.addWidget(self.btn_theme)

        self.right_scroll.setWidget(right_widget)
        right_container_layout.addWidget(self.right_scroll, 1)
        right_container_layout.addLayout(btn_action_layout)
        right_container_layout.addLayout(privacy_link_layout)
        main_layout.addWidget(right_container)

    def _init_hotkeys(self):
        """Uses GlobalHotkeyManager (100 Hz Windows GetAsyncKeyState) for guaranteed in-game hotkey capture."""
        self.signal_recenter.connect(self._recenter)
        self.signal_toggle.connect(self._toggle_tracking)
        self.signal_hotkey_captured.connect(self._on_hotkey_captured)

        rec_key = getattr(self.config, "hotkey_recenter", "F9")
        tog_key = getattr(self.config, "hotkey_toggle_tracking", "F10")

        self.hotkey_manager = GlobalHotkeyManager(
            on_recenter=self.signal_recenter.emit,
            on_toggle=self.signal_toggle.emit,
            initial_recenter_key=rec_key,
            initial_toggle_key=tog_key,
        )
        self.hotkey_manager.start()
        self._update_recenter_btn_label()
        self._update_toggle_btn_label()

    def _on_hotkey_recenter_changed(self, key_name: str):
        self.config.hotkey_recenter = key_name
        if hasattr(self, "hotkey_manager"):
            self.hotkey_manager.set_recenter_key(key_name)
        self._update_recenter_btn_label()
        self._update_hotkey_help()

    def _on_hotkey_toggle_changed(self, key_name: str):
        self.config.hotkey_toggle_tracking = key_name
        if hasattr(self, "hotkey_manager"):
            self.hotkey_manager.set_toggle_key(key_name)
        self._update_toggle_btn_label()
        self._update_hotkey_help()

    def _update_hotkey_help(self):
        self.lbl_hotkey_help.setText(
            f"{self.config.hotkey_recenter} merkezi sıfırlar; "
            f"{self.config.hotkey_toggle_tracking} takibi açar/kapatır.\n"
            "Atamak için klavye simgesine tıklayıp tek tuşa, Ctrl/Alt/Shift ile ana tuşa "
            "birlikte veya direksiyon düğmesine basın."
        )

    def _update_recenter_btn_label(self):
        key = getattr(self.config, "hotkey_recenter", "F9")
        self.btn_recenter.setToolTip(f"Merkezi sıfırla — kısayol: {key}")

    def _update_toggle_btn_label(self):
        key = getattr(self.config, "hotkey_toggle_tracking", "F10")
        self.btn_toggle_tracking.setToolTip(f"Takibi durdur/başlat — kısayol: {key}")

    def _start_key_capture(self, action: str):
        """Begins interactive capture for a key, combination, or wheel button."""
        if not hasattr(self, "hotkey_manager"):
            return
        self.lbl_capture_status.setText(
            "Tek tuşa, Ctrl/Alt/Shift ile ana tuşa birlikte veya direksiyon düğmesine basın..."
        )
        self.lbl_capture_status.show()
        btn = self.btn_hk_rec_capture if action == "recenter" else self.btn_hk_tog_capture
        btn.setEnabled(False)

        def on_key_captured(key_name: str):
            self.signal_hotkey_captured.emit(action, key_name)

        self.hotkey_manager.start_capture_mode(on_key_captured)

    @Slot(str, str)
    def _on_hotkey_captured(self, action: str, key_name: str):
        combo = self.combo_hk_recenter if action == "recenter" else self.combo_hk_toggle
        if combo.findText(key_name, Qt.MatchFixedString) < 0:
            combo.addItem(key_name)
        combo.setCurrentText(key_name)
        self.lbl_capture_status.setText(f"✓ '{key_name}' atandı.")
        btn = self.btn_hk_rec_capture if action == "recenter" else self.btn_hk_tog_capture
        btn.setEnabled(True)
        QTimer.singleShot(2500, self.lbl_capture_status.hide)

    def _on_weight_changed(self, val: int):
        head = val / 100.0
        eye = 1.0 - head
        self.lbl_weights.setText(f"Baş: {head:.2f} | Göz: {eye:.2f}")

    def _make_collapsible_slider(self, slider, value_text: str, explanation: str):
        toggle = QToolButton()
        toggle.setText(value_text)
        toggle.setCheckable(True)
        toggle.setAutoRaise(True)
        toggle.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        toggle.setArrowType(Qt.RightArrow)
        toggle.setStyleSheet(
            "QToolButton { color: #e0e0e0; text-align: left; font-weight: 500; }"
            "QToolButton:hover { color: #60cdff; }"
        )
        toggle.setToolTip("Ayar sürgüsünü göstermek veya gizlemek için tıklayın.")

        description = QLabel(explanation)
        description.setWordWrap(True)
        description.setContentsMargins(0, 3, 0, 4)
        description.setStyleSheet("color: #aaaaaa; font-size: 9pt;")

        slider.hide()

        def set_expanded(expanded: bool):
            description.setVisible(not expanded)
            slider.setVisible(expanded)
            toggle.setArrowType(Qt.DownArrow if expanded else Qt.RightArrow)

        toggle.toggled.connect(set_expanded)
        return toggle, description

    def _on_camera_changed(self, idx: int):
        cam_idx = self.combo_cam.currentData()
        if cam_idx is not None:
            self.camera.stop()
            self.camera.camera_index = cam_idx
            self.config.camera_index = cam_idx
            self.camera.start()
            cam_name = self.combo_cam.currentText()
            self.lbl_status.setText(f"Durum: {cam_name} başlatıldı")

    def _refresh_camera_list(self):
        current_data = self.combo_cam.currentData()
        self.combo_cam.blockSignals(True)
        self.combo_cam.clear()
        cameras = CameraCapture.list_cameras(active_index=self.config.camera_index)
        select_idx = 0
        for idx, c in enumerate(cameras):
            self.combo_cam.addItem(c["name"], c["index"])
            if c["index"] == current_data:
                select_idx = idx
        self.combo_cam.setCurrentIndex(select_idx)
        self.combo_cam.blockSignals(False)
        self.lbl_status.setText(f"Durum: {len(cameras)} kamera algılandı (Liste güncellendi)")

    def _on_preview_toggled(self, checked: bool):
        if not checked:
            self.preview_label.setPixmap(QPixmap())
            self.preview_label.setText("Önizleme Devre Dışı (Düşük Gecikme Modu)")

    def _on_clean_preview_toggled(self, checked: bool):
        self.config.clean_preview = checked
        save_config(self.config)

    @Slot(bool)
    def _toggle_advanced_settings(self, expanded: bool):
        self.advanced_settings.setVisible(expanded)
        self.btn_advanced_settings.setText(
            "Gelişmiş ayarları gizle" if expanded else "Gelişmiş ayarları göster"
        )

    @Slot()
    def _recenter(self):
        if self.tracker is None:
            return
        self.tracker.reset_center()
        self.yaw_filter.reset()
        self.pitch_filter.reset()
        self.lbl_status.setText("Durum: Merkez Sıfırlandı (F9 / F12)")
        try:
            import winsound
            winsound.Beep(1000, 50)
        except Exception:
            pass

    @Slot()
    def _toggle_tracking(self):
        self.tracking_active = not self.tracking_active
        if self.tracking_active:
            self.btn_toggle_tracking.setText("  Durdur")
            self.btn_toggle_tracking.setIcon(qta.icon("fa5s.pause", color="#ffffff"))
            self.btn_toggle_tracking.setObjectName("btnStop")
            self.lbl_status.setText("🟢 Takip Aktif")
            try:
                import winsound
                winsound.Beep(1200, 50)
            except Exception:
                pass
        else:
            self.btn_toggle_tracking.setText("  Başlat")
            self.btn_toggle_tracking.setIcon(qta.icon("fa5s.play", color="#ffffff"))
            self.btn_toggle_tracking.setObjectName("btnStart")
            self.lbl_status.setText("🟠 Duraklatıldı")
            self.output.send_pose(0.0, 0.0)
            try:
                import winsound
                winsound.Beep(600, 50)
            except Exception:
                pass
        self.btn_toggle_tracking.setStyle(self.btn_toggle_tracking.style())

    @Slot()
    def _start_calibration(self):
        if self.calibration_dialog is None:
            return
        guide = CalibrationGuideDialog(parent=self)
        if guide.exec() == QDialog.Accepted:
            self.calibration_dialog.start_calibration()

    def _show_privacy_dialog(self):
        dialog = PrivacyNoticeDialog(config=self.config, parent=self)
        dialog.exec()

    def _show_about_dialog(self):
        from . import __version__, __author__
        dialog = QMessageBox(self)
        dialog.setWindowTitle("Oculo Hakkında")
        dialog.setText(
            f"<h3>Oculo v{__version__}</h3>"
            f"<p>Geliştirici: <b>{__author__}</b></p>"
            "<p>Oculo, baş ve göz hareketlerini oyunlarda kamera tabanlı "
            "takip için kullanan bir uygulamadır.</p>"
        )
        store_button = dialog.addButton(
            "Microsoft Store'da Mağazaya Git", QMessageBox.ActionRole
        )
        dialog.addButton(QMessageBox.Close)
        dialog.exec()
        if dialog.clickedButton() is store_button:
            store_url = QUrl(STORE_PRODUCT_URI)
            if not QDesktopServices.openUrl(store_url):
                QMessageBox.warning(
                    self,
                    "Microsoft Store Açılamadı",
                    "Microsoft Store bağlantısı açılamadı.",
                )

    def _reset_to_defaults(self):
        reply = QMessageBox.question(
            self,
            "Ayarları Sıfırla",
            "Temel, gelişmiş ayarlarınızı ve kısayol tuşlarınızı fabrika varsayılanlarına "
            "döndürmek istiyor musunuz?",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No
        )
        if reply == QMessageBox.Yes:
            defaults = AppConfig()

            # Reset sliders and checkboxes to default
            self.slider_head_weight.setValue(int(defaults.head_weight * 100))
            self.chk_eye_only.setChecked(defaults.eye_only)
            self.slider_dz_yaw.setValue(int(defaults.deadzone_yaw * 10))
            self.slider_sens_yaw.setValue(int(defaults.sensitivity_yaw * 10))
            self.slider_sens_pitch.setValue(int(defaults.sensitivity_pitch * 10))
            self.slider_curve_yaw.setValue(int(defaults.curve_power_yaw * 10))
            self.slider_filter_min.setValue(int(defaults.filter_min_cutoff * 10))
            self.slider_filter_beta.setValue(int(defaults.filter_beta * 1000))
            self.chk_preview.setChecked(defaults.preview_enabled)
            self.chk_clean_preview.setChecked(defaults.clean_preview)

            for index in range(self.combo_hk_recenter.count()):
                if (
                    self.combo_hk_recenter.itemText(index).casefold()
                    == defaults.hotkey_recenter.casefold()
                ):
                    self.combo_hk_recenter.setCurrentIndex(index)
                    break
            for index in range(self.combo_hk_toggle.count()):
                if (
                    self.combo_hk_toggle.itemText(index).casefold()
                    == defaults.hotkey_toggle_tracking.casefold()
                ):
                    self.combo_hk_toggle.setCurrentIndex(index)
                    break

            self._save_settings(show_popup=False)
            self.lbl_status.setText("Durum: Ayarlar Varsayılana Sıfırlandı")
            QMessageBox.information(
                self, "Bilgi", "Ayarlar ve kısayol tuşları varsayılan değerlere sıfırlandı."
            )

    def _save_settings(self, show_popup: bool = True):
        self.config.head_weight = self.slider_head_weight.value() / 100.0
        self.config.eye_weight = 1.0 - self.config.head_weight
        self.config.eye_only = self.chk_eye_only.isChecked()
        self.config.deadzone_yaw = self.slider_dz_yaw.value() / 10.0
        self.config.sensitivity_yaw = self.slider_sens_yaw.value() / 10.0
        self.config.sensitivity_pitch = self.slider_sens_pitch.value() / 10.0
        self.config.curve_power_yaw = self.slider_curve_yaw.value() / 10.0
        self.config.filter_min_cutoff = self.slider_filter_min.value() / 10.0
        self.config.filter_beta = self.slider_filter_beta.value() / 1000.0
        self.config.preview_enabled = self.chk_preview.isChecked()
        self.config.clean_preview = self.chk_clean_preview.isChecked()
        # Hotkey assignments
        self.config.hotkey_recenter = self.combo_hk_recenter.currentText()
        self.config.hotkey_toggle_tracking = self.combo_hk_toggle.currentText()

        if save_config(self.config) and show_popup:
            QMessageBox.information(self, "Kayıt", "Ayarlar config.json dosyasına kaydedildi.")

    def _tracking_loop_tick(self):
        """Grabs latest camera frame, processes tracking, sends UDP, and calculates end-to-end latency."""
        if self.tracker is None:
            return

        frame, capture_ts, frame_id = self.camera.get_latest_frame(self.last_frame_id)
        if frame is None or frame_id == self.last_frame_id:
            return

        self.last_frame_id = frame_id

        # DO NOT flip frame before feeding into MediaPipe and solvePnP!
        # 3D facial geometry tracking requires clean, unflipped coordinates for numerical stability.
        is_preview = self.chk_preview.isChecked()
        is_clean = self.chk_clean_preview.isChecked()

        head_w = self.slider_head_weight.value() / 100.0
        eye_w = 1.0 - head_w
        eye_only = self.chk_eye_only.isChecked()

        # Run MediaPipe & Head/Eye fusion on raw frame
        result: TrackerResult = self.tracker.process_frame(
            frame=frame,
            head_weight=head_w,
            eye_weight=eye_w,
            eye_only=eye_only,
            blink_threshold=self.config.blink_ear_threshold,
            soft_return_speed=self.config.soft_return_speed,
            draw_preview=is_preview,
            clean_preview=is_clean
        )

        # Update filter parameters dynamically from live sliders
        min_cutoff = self.slider_filter_min.value() / 10.0
        beta = self.slider_filter_beta.value() / 1000.0
        self.yaw_filter.set_parameters(min_cutoff=min_cutoff, beta=beta)
        self.pitch_filter.set_parameters(min_cutoff=min_cutoff, beta=beta)

        # Real-world head turns map 1:1 to in-game TrackIR cockpit view
        # (Right turn = +yaw, Left turn = -yaw, Up = +pitch, Down = -pitch)
        calc_yaw = result.final_yaw
        calc_pitch = result.final_pitch

        # 1. Apply adaptive 1-Euro filter to completely eliminate jitter & micro-tremors
        filtered_yaw = self.yaw_filter.filter(calc_yaw)
        filtered_pitch = self.pitch_filter.filter(calc_pitch)

        # 2. Apply deadzone and progressive sensitivity curve
        dz_yaw = self.slider_dz_yaw.value() / 10.0
        sens_yaw = self.slider_sens_yaw.value() / 10.0
        sens_pitch = self.slider_sens_pitch.value() / 10.0
        curve_yaw = self.slider_curve_yaw.value() / 10.0

        shaped_yaw = PoseProcessor.apply_curve_and_deadzone(
            filtered_yaw, dz_yaw, sens_yaw, curve_yaw, self.config.clamp_yaw
        )
        shaped_pitch = PoseProcessor.apply_curve_and_deadzone(
            filtered_pitch, self.config.deadzone_pitch, sens_pitch, self.config.curve_power_pitch, self.config.clamp_pitch
        )

        # Send pose to selected output backend(s)
        if self.tracking_active:
            self.output.send_pose(yaw=shaped_yaw, pitch=shaped_pitch)

        # Measure end-to-end latency: from camera capture timestamp to UDP send completion
        udp_finish_ts = time.perf_counter()
        latency_ms = (udp_finish_ts - capture_ts) * 1000.0
        self.latency_tracker.record_frame(latency_ms, udp_finish_ts)

        # Update HUD Metrics (Windows 11 Fluent)
        avg_lat, p95_lat, fps = self.latency_tracker.get_metrics()
        chip_base = "background-color: #262626; border: 1px solid #383838; border-radius: 6px; padding: 6px 10px;"

        self.lbl_latency.setText(f"⚡ Gecikme: {avg_lat:.1f} ms")
        self.lbl_latency.setToolTip(f"Ortalama: {avg_lat:.1f} ms | p95: {p95_lat:.1f} ms")
        if avg_lat < 30.0:
            self._set_theme_aware_stylesheet(
                self.lbl_latency,
                f"{chip_base} font-weight: 600; font-size: 12px; color: #4ade80;",
            )
        else:
            self._set_theme_aware_stylesheet(
                self.lbl_latency,
                f"{chip_base} font-weight: 600; font-size: 12px; color: #fbbf24;",
            )

        self.lbl_fps.setText(f"🎯 FPS: {fps:.1f}")
        self._set_theme_aware_stylesheet(
            self.lbl_fps,
            f"{chip_base} font-weight: 600; font-size: 12px; color: #60cdff;",
        )

        self.lbl_pose.setText(f"🧭 Açı: Y {shaped_yaw:+.1f}° | P {shaped_pitch:+.1f}°")
        self._set_theme_aware_stylesheet(
            self.lbl_pose,
            f"{chip_base} font-weight: 600; font-size: 12px; color: #f3f4f6;",
        )

        if result.face_detected:
            self.lbl_status.setText("🟢 Yüz Kilitlendi")
            self.lbl_status.setToolTip(f"Göz: {result.eye_yaw:+.1f}° | Baş: {result.head_yaw:+.1f}°")
            self._set_theme_aware_stylesheet(
                self.lbl_status,
                f"{chip_base} font-weight: 600; font-size: 12px; color: #4ade80;",
            )
        else:
            self.lbl_status.setText("🟠 Yüz Aranıyor")
            self.lbl_status.setToolTip("Kameraya bakın")
            self._set_theme_aware_stylesheet(
                self.lbl_status,
                f"{chip_base} font-weight: 600; font-size: 12px; color: #fbbf24;",
            )

        # Update Preview widget if enabled
        if is_preview and result.annotated_frame is not None:
            vis = result.annotated_frame

            h, w = vis.shape[:2]
            cx, cy = w // 2, h // 2

            dz_rx = max(6, int(dz_yaw * 10))
            dz_ry = max(6, int(self.config.deadzone_pitch * 10))
            in_deadzone = (abs(result.final_yaw) <= dz_yaw) and (abs(result.final_pitch) <= self.config.deadzone_pitch)

            if is_clean:
                # Minimalist, clean and modern visual style
                reticle_col = (0, 255, 120) if in_deadzone else (90, 90, 110)
                # Subtle center dot & deadzone ring
                cv2.circle(vis, (cx, cy), 2, reticle_col, -1)
                cv2.ellipse(vis, (cx, cy), (dz_rx, dz_ry), 0, 0, 360, reticle_col, 1)

                # Single, clean output direction arrow (only when moving outside deadzone)
                if not in_deadzone or abs(shaped_yaw) > 1.0 or abs(shaped_pitch) > 1.0:
                    out_arrow_x = int(cx + shaped_yaw * 2.5)
                    out_arrow_y = int(cy + shaped_pitch * 2.5)
                    cv2.arrowedLine(vis, (cx, cy), (out_arrow_x, out_arrow_y), (0, 255, 100), 2, tipLength=0.25)
            else:
                # Full Debug Visualization
                if in_deadzone:
                    cv2.ellipse(vis, (cx, cy), (dz_rx, dz_ry), 0, 0, 360, (0, 255, 120), 2)
                    cv2.circle(vis, (cx, cy), 3, (0, 255, 120), -1)
                    cv2.putText(vis, "OLU BOLGE: SABIT", (cx - 65, cy + dz_ry + 18),
                                cv2.FONT_HERSHEY_SIMPLEX, 0.42, (0, 255, 120), 1)
                else:
                    cv2.ellipse(vis, (cx, cy), (dz_rx, dz_ry), 0, 0, 360, (70, 70, 90), 1)
                    cv2.putText(vis, "HAREKET AKTIF", (cx - 50, cy + dz_ry + 18),
                                cv2.FONT_HERSHEY_SIMPLEX, 0.42, (0, 200, 255), 1)

                raw_arrow_x = int(cx + result.final_yaw * 2.5)
                raw_arrow_y = int(cy + result.final_pitch * 2.5)
                cv2.arrowedLine(vis, (cx, cy), (raw_arrow_x, raw_arrow_y), (200, 200, 200), 1, tipLength=0.2)
                cv2.putText(vis, f"Ham:{result.final_yaw:+.1f}", (raw_arrow_x + 5, raw_arrow_y),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.38, (200, 200, 200), 1)

                out_arrow_x = int(cx + shaped_yaw * 2.5)
                out_arrow_y = int(cy + shaped_pitch * 2.5)
                cv2.arrowedLine(vis, (cx, cy), (out_arrow_x, out_arrow_y), (0, 255, 100), 3, tipLength=0.25)
                cv2.putText(vis, f"Oyun:{shaped_yaw:+.1f}", (out_arrow_x + 5, out_arrow_y + 12),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 255, 100), 1)

                bar_w = 90
                head_ratio = min(1.0, max(0.0, abs(result.head_yaw) / 45.0))
                cv2.putText(vis, f"Bas (%{int(head_w*100)}): {result.head_yaw:+.1f}", (w - 170, 20),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.40, (200, 200, 255), 1)
                cv2.rectangle(vis, (w - 170, 25), (w - 170 + bar_w, 32), (40, 40, 50), -1)
                cv2.rectangle(vis, (w - 170, 25), (w - 170 + int(head_ratio * bar_w), 32), (100, 150, 255), -1)

                eye_ratio = min(1.0, max(0.0, abs(result.eye_yaw) / 35.0))
                cv2.putText(vis, f"Goz (%{int(eye_w*100)}): {result.eye_yaw:+.1f}", (w - 170, 48),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.40, (0, 255, 255), 1)
                cv2.rectangle(vis, (w - 170, 53), (w - 170 + bar_w, 60), (40, 40, 50), -1)
                cv2.rectangle(vis, (w - 170, 53), (w - 170 + int(eye_ratio * bar_w), 60), (0, 255, 255), -1)

            # Convert to RGB and copy buffer for safe Qt rendering
            h, w, ch = vis.shape
            rgb = cv2.cvtColor(vis, cv2.COLOR_BGR2RGB)
            bytes_per_line = ch * w
            qimg = QImage(rgb.data, w, h, bytes_per_line, QImage.Format_RGB888).copy()
            pix = QPixmap.fromImage(qimg).scaled(
                self.preview_label.width(), self.preview_label.height(),
                Qt.KeepAspectRatio, Qt.SmoothTransformation
            )
            self.preview_label.setPixmap(pix)

    def closeEvent(self, event):
        self.startup_cancelled.set()
        if hasattr(self, "hotkey_manager"):
            self.hotkey_manager.stop()
        self.process_timer.stop()
        self.camera.stop()
        if self.tracker is not None:
            self.tracker.close()
        self.output.close()
        event.accept()
