"""Purpose: Write record counts and SHA-256 of the data files.
Inputs:  ../data.  Outputs: ../data/manifest.json.  Depends: Python 3.12 standard library."""
import hashlib
import json

from benchmark import DATA, read_csv

files = {}
for path in sorted(p for p in DATA.iterdir() if p.name != "manifest.json"):
    files[path.name] = {"sha256": hashlib.sha256(path.read_bytes()).hexdigest(), "bytes": path.stat().st_size}
    if path.suffix == ".csv":
        files[path.name]["records"] = len(read_csv(path))
(DATA / "manifest.json").write_text(json.dumps({"version": "0.1.0", "files": files}, indent=2) + "\n")
