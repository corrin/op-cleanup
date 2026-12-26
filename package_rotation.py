"""Build the Windows preview from a fixed list of public files."""
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED
import json

ROOT = Path(__file__).resolve().parent
FILES = ("LICENSE", "ROTATION.md", "ROTATION-BRIEF.md", "ROTATION-PLAN.md", "ROTATION-SITES.md",
         "rotation-setup.ps1", "rotation-host.cmd", "rotation_host.py",
         "rotation/manifest.json", "rotation/model.js", "rotation/panel.css",
         "rotation/panel.html", "rotation/panel.js", "rotation/sites.json", "rotation/worker.js")

if __name__ == "__main__":
    version = json.loads((ROOT / "rotation/manifest.json").read_text(encoding="utf8"))["version"]
    path = ROOT / f"RotationAssistant-{version}-windows.zip"
    with ZipFile(path, "w", ZIP_DEFLATED) as archive:
        for name in FILES:
            archive.write(ROOT / name, name)
    with ZipFile(path) as archive:
        assert archive.namelist() == list(FILES) and archive.testzip() is None
        print(path, *archive.namelist(), sep="\n")
