# -*- mode: python ; coding: utf-8 -*-


a = Analysis(
    ['mem_editor.py'],
    pathex=['.'],
    binaries=[],
    datas=[],
    hiddenimports=['mem_tool', 'mem_data', 'hero_data', 'item_names_patch'],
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
    name='TST2-MemEditor-V2.65b-20261226',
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
