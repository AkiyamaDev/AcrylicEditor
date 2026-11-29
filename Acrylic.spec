# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_submodules
from PyInstaller.utils.hooks import collect_all

# textures/ (включая blocks/ и ui/ из редактора) и layouts/ (ui.json, models.json, картинки) вшиваются целиком.
# Если положить такие же папки РЯДОМ с Acrylic.exe, файлы оттуда имеют приоритет (см. voxel/config.py: asset_dirs).
datas = [('resources', 'resources'), ('resource/font.ttf', 'resource'), ('textures', 'textures'), ('layouts', 'layouts')]
binaries = []
hiddenimports = []
hiddenimports += collect_submodules('pyglet')
tmp_ret = collect_all('moderngl')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]
tmp_ret = collect_all('glcontext')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]


a = Analysis(
    ['main.py'],
    pathex=[],
    binaries=binaries,
    datas=datas,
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
    name='Acrylic',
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
    icon=['resources/icon.ico'],
)
