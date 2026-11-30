"""Build dist/campusfind.zip (Lambda code + static site) for the CloudFormation stack.

    python scripts/package.py            -> dist/campusfind.zip
    python scripts/package.py v2         -> dist/campusfind-v2.zip   (new key for code updates)
"""
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
suffix = f"-{sys.argv[1]}" if len(sys.argv) > 1 else ""
out = ROOT / "dist" / f"campusfind{suffix}.zip"
out.parent.mkdir(exist_ok=True)

with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
    for f in sorted((ROOT / "backend").glob("*.py")):
        z.write(f, f.name)                      # Lambda handlers sit at the zip root
    for f in sorted((ROOT / "frontend").iterdir()):
        if f.is_file():
            z.write(f, f"site/{f.name}")        # bundled site, published by deployer.py
print(f"wrote {out} ({out.stat().st_size / 1024:.1f} KiB)")
with zipfile.ZipFile(out) as z:
    for n in z.namelist():
        print("  ", n)
