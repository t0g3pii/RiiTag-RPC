# -*- mode: python ; coding: utf-8 -*-
import sys


a = Analysis(
    ['start.py'],
    binaries=[],
    datas=[
        ('config.json', './'),
        ('banner.txt', './'),
        ('icon.ico', './'),
    ],
    hiddenimports=[],
    hookspath=[],
    runtime_hooks=[],
    excludes=['readline'],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name='riitag-rpc',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    # The app opens the console itself, see riitag/console.py
    console=sys.platform != 'win32',
    icon='icon.ico' if sys.platform == 'win32' else None,
)
