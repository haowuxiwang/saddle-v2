# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_submodules

hiddenimports = ['ttkbootstrap', 'PIL', 'docx', 'openpyxl', 'tkinterdnd2', 'ui', 'ui.main_window', 'core', 'core.config_manager', 'core.saddle_engine']
hiddenimports += collect_submodules('ui')
hiddenimports += collect_submodules('core')


a = Analysis(
    ['main.py'],
    pathex=['.'],
    binaries=[],
    datas=[('ui', 'ui'), ('core', 'core')],
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='Saddle',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
