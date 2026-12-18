# PyInstaller build. From the repo root:
#   venv\Scripts\pyinstaller --noconfirm packaging\plate-a-pixel.spec
# Writes dist\Plate-A-Pixel\ (Plate-A-Pixel.exe plus _internal\), the folder
# packaging\installer.iss packs into the installer.
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files

ROOT = Path(SPECPATH).parent
ASSETS = ROOT / "assets"

# utils/ui/sprites.py finds assets/ relative to its own file, which in the
# build resolves to _internal\ - so they go to _internal\assets\.
# reference/ is a design mockup, and the font folder's .py only rebuilds
# the font; neither is needed at runtime.
datas = [
    (str(p), str(p.parent.relative_to(ROOT)))
    for sub in ("sprites", "fonts")
    for p in (ASSETS / sub).rglob("*")
    if p.is_file() and "reference" not in p.parts and p.suffix != ".py"
]
# trimesh loads JSON resources from its own package folder.
datas += collect_data_files("trimesh")

a = Analysis(
    [str(ROOT / "main.py")],
    pathex=[str(ROOT)],
    datas=datas,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Plate-A-Pixel",
    console=False,
    icon=str(ASSETS / "Icon.ico"),
    # UPX-packed binaries get flagged by antivirus far more often.
    upx=False,
)
coll = COLLECT(exe, a.binaries, a.datas, name="Plate-A-Pixel", upx=False)
