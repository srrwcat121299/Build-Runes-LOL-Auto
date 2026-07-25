# -*- mode: python ; coding: utf-8 -*-

from PyInstaller.utils.hooks import collect_all

# winrt is a compiled-extension namespace package (no single __init__.py to trace
# submodules from); collect_all ensures its .pyd binaries and all windows_toasts
# submodules are bundled even if PyInstaller's static import analysis misses some.
winrt_datas, winrt_binaries, winrt_hiddenimports = collect_all('winrt')
toasts_datas, toasts_binaries, toasts_hiddenimports = collect_all('windows_toasts')

a = Analysis(
    ['lolrunes_tray.py'],
    pathex=[],
    binaries=[*winrt_binaries, *toasts_binaries],
    datas=[*winrt_datas, *toasts_datas],
    hiddenimports=['pystray._win32', 'PIL._tkinter_finder', *winrt_hiddenimports, *toasts_hiddenimports],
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
    name='LOLRunesAuto',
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
