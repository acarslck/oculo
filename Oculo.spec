# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_all
from PyInstaller.utils.hooks import copy_metadata

datas = [('D:/Projeler/oculo/models/face_landmarker.task', 'models'), ('D:/Projeler/oculo/drivers/NPClient64.dll', 'drivers'), ('D:/Projeler/oculo/drivers/NPClient.dll', 'drivers'), ('D:/Projeler/oculo/assests/images', 'assests/images'), ('D:/Projeler/oculo/config.json', '.')]
binaries = []
hiddenimports = ['mediapipe', 'mediapipe.tasks', 'mediapipe.tasks.python', 'mediapipe.tasks.python.vision', 'pygrabber', 'pygrabber.dshow_graph', 'comtypes', 'comtypes.client']
datas += copy_metadata('mediapipe')
tmp_ret = collect_all('mediapipe')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]
tmp_ret = collect_all('pygrabber')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]


a = Analysis(
    ['D:/Projeler/oculo/run.py'],
    pathex=[],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['tkinter', 'unittest', 'pydoc', 'test', 'pdb', 'doctest', 'sqlite3', 'xmlrpc', 'pynput', 'sklearn', 'scipy', 'PySide6.QtOpenGL', 'PySide6.QtOpenGLWidgets', 'PySide6.QtNetwork', 'PySide6.QtSql', 'PySide6.QtQml', 'PySide6.QtQuick', 'PySide6.QtMultimedia', 'PySide6.QtWebEngineCore', 'PySide6.Qt3DCore', 'PySide6.QtBluetooth', 'PySide6.QtPositioning', 'PySide6.QtSensors', 'PySide6.QtSerialPort', 'PySide6.QtWebSockets', 'PySide6.QtPdf', 'PySide6.QtPrintSupport', 'PySide6.QtTest'],
    noarchive=False,
    optimize=1,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [('O', None, 'OPTION')],
    exclude_binaries=True,
    name='Oculo',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=['D:/Projeler/oculo/assests/images/oculo_icon.ico'],
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='Oculo',
)
