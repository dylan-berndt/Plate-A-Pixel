# PyInstaller build. From the repo root:
#   venv\Scripts\pyinstaller --noconfirm packaging\plate-a-pixel.spec
# Writes dist\Plate-A-Pixel\ (Plate-A-Pixel.exe plus _internal\), the folder
# packaging\installer.iss packs into the installer.
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files
from PyInstaller.utils.win32.versioninfo import (
    FixedFileInfo, StringFileInfo, StringStruct, StringTable, VarFileInfo, VarStruct, VSVersionInfo,
)

ROOT = Path(SPECPATH).parent
ASSETS = ROOT / "assets"

# Keep in step with MyAppVersion in installer.iss.
VERSION = (0, 1, 0, 0)
VERSION_TEXT = ".".join(map(str, VERSION[:3]))

# The exe's Properties > Details. An exe with no version resource is one of
# the things antivirus heuristics treat as suspicious.
versionInfo = VSVersionInfo(
    ffi=FixedFileInfo(filevers=VERSION, prodvers=VERSION),
    kids=[
        StringFileInfo([StringTable("040904B0", [
            StringStruct("CompanyName", "Dylan Berndt"),
            StringStruct("FileDescription", "Plate-A-Pixel"),
            StringStruct("FileVersion", VERSION_TEXT),
            StringStruct("InternalName", "Plate-A-Pixel"),
            StringStruct("OriginalFilename", "Plate-A-Pixel.exe"),
            StringStruct("ProductName", "Plate-A-Pixel"),
            StringStruct("ProductVersion", VERSION_TEXT),
        ])]),
        VarFileInfo([VarStruct("Translation", [0x0409, 1200])]),
    ],
)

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
    version=versionInfo,
    # UPX-packed binaries get flagged by antivirus far more often.
    upx=False,
)
coll = COLLECT(exe, a.binaries, a.datas, name="Plate-A-Pixel", upx=False)
