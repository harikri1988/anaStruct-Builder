# -*- mode: python ; coding: utf-8 -*-

from pathlib import Path

block_cipher = None
root = Path(SPEC).resolve().parent

a = Analysis(
    ["anastruct_builder/__main__.py"],
    pathex=[str(root)],
    binaries=[],
    datas=[
        (str(root / "anastruct_builder" / "contracts"), "anastruct_builder/contracts"),
        (str(root / "anastruct_builder" / "fixtures"), "anastruct_builder/fixtures"),
        *[(str(root / "anastruct_builder" / name), "anastruct_builder")
          for name in ("solver.py", "units.py", "identity.py", "validation.py")],
    ],
    hiddenimports=["anastruct", "tkinter"],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)
pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)
exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name="anaStruct Builder",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
)
