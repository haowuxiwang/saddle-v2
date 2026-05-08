# -*- mode: python ; coding: utf-8 -*-
import os
from PyInstaller.utils.hooks import collect_all

import tkinterdnd2
_tkdnd_dir = os.path.join(os.path.dirname(tkinterdnd2.__file__), 'tkdnd')

datas = [('ui', 'ui'), ('core', 'core'), (_tkdnd_dir, 'tkinterdnd2\\tkdnd')]
binaries = []
hiddenimports = ['ttkbootstrap', 'PIL', 'docx', 'openpyxl', 'fitz', 'tkinterdnd2', 'requests', 'urllib3', 'ui', 'ui.main_window', 'core', 'core.config_manager', 'core.saddle_engine']
tmp_ret = collect_all('fitz')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]
tmp_ret = collect_all('tkinterdnd2')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]
tmp_ret = collect_all('ttkbootstrap')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]


a = Analysis(
    ['main.py'],
    pathex=['.'],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['torch', 'torchvision', 'torchaudio', 'transformers', 'paddle', 'paddleocr', 'cv2', 'scipy', 'sklearn', 'pandas', 'pytest', 'numpy', 'cryptography', 'pywin32', 'Pythonwin', 'win32com', 'win32ui', 'PySide6', 'PyQt5', 'PyQt6', 'setuptools', 'pip'],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='Saddle',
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
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='Saddle',
)
