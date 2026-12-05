# PyInstaller spec for Glaux (Windows, one-folder build).
# Build: .venv\Scripts\pyinstaller glaux.spec --noconfirm   ->  dist\Glaux\Glaux.exe
# Run scripts\fetch_models.py first: it puts the bundled models into models\.
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs

ROOT = Path(SPECPATH)
BUNDLED_MODELS = ("opus-mt-en-ptbr", "opus-mt-itc-ptbr", "faster-whisper-base", "faster-whisper-base.en")


def model_files(name):
    """Every file of a model folder, keeping its layout, minus Hugging Face download metadata."""
    folder = ROOT / "models" / name
    if not (folder / "model.bin").exists():
        raise SystemExit(f"models\{name} is missing: run scripts\fetch_models.py first")
    return [(str(f), str(Path("models", name, f.parent.relative_to(folder))))
            for f in folder.rglob("*") if f.is_file() and ".cache" not in f.parts]


datas = [(str(ROOT / "assets" / f), "assets") for f in ("glaux.ico", "glaux.png")]
for name in BUNDLED_MODELS:
    datas += model_files(name)
datas += collect_data_files("faster_whisper")  # silero VAD model
binaries = []
for pkg in ("ctranslate2", "sentencepiece", "onnxruntime", "av", "tokenizers"):
    binaries += collect_dynamic_libs(pkg)

a = Analysis(
    ["app.py"],
    pathex=[str(ROOT)],
    binaries=binaries,
    datas=datas,
    excludes=["torch", "matplotlib", "pytest", "PIL", "IPython"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, [],
    exclude_binaries=True,
    name="Glaux",
    console=False,
    icon=str(ROOT / "assets" / "glaux.ico"),
)
coll = COLLECT(exe, a.binaries, a.datas, name="Glaux")
