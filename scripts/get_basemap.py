"""
Download the offline OpenStreetMap vector basemap (Protomaps) for this app.
(Python version — use this where PowerShell is blocked.)

    python scripts\\get_basemap.py

Downloads ONLY these cut-outs of the daily Protomaps planet build (not the whole world):
  1. world_ctx.pmtiles : South Asia context, zoom 0-6
  2. india.pmtiles     : India (+ margin), zoom 7-8      -> scripts/regions/india_cover_z6.geojson
  3. detail.pmtiles    : data states + neighbours, z 9-13 -> scripts/regions/detail_cover_z8.geojson
Output: build/raw/ (git-ignored). Then: python scripts/build_basemap.py
"""
import datetime as dt
import hashlib
import io
import platform
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REGIONS = ROOT / "scripts" / "regions"
TOOLS = ROOT / "build" / "tools"
OUT = ROOT / "build" / "raw"

# pinned pmtiles CLI release (github.com/protomaps/go-pmtiles) + published sha256
PMTILES_VERSION = "1.30.1"
ASSETS = {
    "Windows_x86_64": ("zip", "8850a618b1de2926893366b2ec060b11345e42354a4036b5b819e1f396cddaf6"),
    "Windows_arm64": ("zip", "02277336c5f670a083c4c416dde0b1f5e420cd83452059233766811ad10a7803"),
}

JOBS = [
    ("world_ctx", ["--bbox=55,0,105,42", "--maxzoom=6"]),
    ("india", [f"--region={REGIONS / 'india_cover_z6.geojson'}", "--minzoom=7", "--maxzoom=8"]),
    ("detail", [f"--region={REGIONS / 'detail_cover_z8.geojson'}", "--minzoom=9", "--maxzoom=13"]),
]


def get_pmtiles() -> Path:
    exe = TOOLS / "pmtiles.exe"
    if exe.exists():
        return exe
    arch = "arm64" if platform.machine().lower() in ("arm64", "aarch64") else "x86_64"
    key = f"Windows_{arch}"
    if sys.platform != "win32" or key not in ASSETS:
        sys.exit(f"This script is for Windows; download pmtiles for {platform.system()} manually into {TOOLS}")
    _, sha = ASSETS[key]
    url = (f"https://github.com/protomaps/go-pmtiles/releases/download/v{PMTILES_VERSION}/"
           f"go-pmtiles_{PMTILES_VERSION}_{key}.zip")
    print(f"Downloading {url}")
    data = urllib.request.urlopen(url, timeout=120).read()
    if hashlib.sha256(data).hexdigest() != sha:
        sys.exit("pmtiles download failed checksum verification - aborting")
    TOOLS.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        name = next(n for n in z.namelist() if n.lower().endswith("pmtiles.exe"))
        exe.write_bytes(z.read(name))
    return exe


def run(exe, *args, check=True, quiet=False):
    r = subprocess.run([str(exe), *map(str, args)], capture_output=quiet, text=True)
    if check and r.returncode != 0:
        sys.exit(f"pmtiles {args[0]} failed (exit {r.returncode})")
    return r.returncode


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    exe = get_pmtiles()
    try:
        run(exe, "version")
    except OSError:
        sys.exit(f"Windows blocked running {exe} (company policy?). Tell Claude - there is another route.")

    build = None
    for i in range(21):
        d = (dt.date.today() - dt.timedelta(days=i)).strftime("%Y%m%d")
        u = f"https://build.protomaps.com/{d}.pmtiles"
        if run(exe, "show", u, check=False, quiet=True) == 0:
            build = u
            break
    if not build:
        sys.exit("Could not find a Protomaps build from the last 3 weeks.")
    print(f"Using build: {build}")

    print("\n=== Estimated download sizes (dry run) ===")
    for name, args in JOBS:
        print(f"--- {name}")
        run(exe, "extract", build, OUT / f"{name}.pmtiles", *args, "--dry-run")
    if input("\nProceed with the download? (y/n) ").strip().lower() != "y":
        sys.exit("Cancelled.")

    for name, args in JOBS:
        print(f"\n=== Extracting {name} ===")
        run(exe, "extract", build, OUT / f"{name}.pmtiles", *args, "--download-threads=4")
    (OUT / "SOURCE.txt").write_text(f"{build}\nextracted {dt.datetime.now().isoformat(timespec='seconds')}\n")
    print("\nDone:")
    for p in sorted(OUT.glob("*.pmtiles")):
        print(f"  {p.name:20s} {p.stat().st_size / 1e6:8.1f} MB")
    print("Tell Claude the download finished.")


if __name__ == "__main__":
    main()
