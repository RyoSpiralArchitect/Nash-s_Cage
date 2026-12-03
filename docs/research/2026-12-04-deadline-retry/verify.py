"""Replay the frozen experiment and independent recount without writing into the archive."""
import csv
import hashlib
import json
import pathlib
import shutil
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent


def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def obj(p):
    return json.loads(p.read_bytes())


def rows(p):
    with p.open(encoding="utf-8", newline="") as handle:
        return list(csv.reader(handle))


def require(condition, description):
    if not condition:
        raise ValueError(description)


def run(cwd, *args):
    # The historical implementations use assertions; do not propagate -O.
    proc = subprocess.run([sys.executable, "-E", "-B", *args], cwd=cwd,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    if proc.returncode:
        raise RuntimeError(proc.stdout)


def main():
    seal = obj(ROOT / "freeze.json")
    receipt = obj(ROOT / "run/receipt.json")
    audit = obj(ROOT / "audit/verified.json")
    for manifest in (seal, audit):
        for name, expected in manifest["sha256"].items():
            require(digest(ROOT / name) == expected, f"stored digest: {name}")
    require(digest(ROOT / "freeze.json") == receipt["seal_sha256"], "local seal")
    require(digest(ROOT / "run/cells.csv") == receipt["cells_sha256"], "frozen cells")

    with tempfile.TemporaryDirectory(prefix="deadline-retry-replay-") as temp:
        target = pathlib.Path(temp)
        # Copy only required inputs: the audit sees the original receipt and
        # original cells, not the original derived audit results when it starts.
        for name in (*seal["sha256"], "freeze.json", "run/cells.csv", "run/receipt.json",
                     "audit/independent.py", "audit/compare.py"):
            out = target / name
            out.parent.mkdir(exist_ok=True, parents=True)
            shutil.copyfile(ROOT / name, out)
        run(target, "run.py", "--output", str(target / "replay"))
        replay = obj(target / "replay/receipt.json")
        require(rows(target / "replay/cells.csv") == rows(ROOT / "run/cells.csv"),
                "full exact primary CSV values/order")
        # Source run.py did not explicitly disable native newline translation.
        # LF/CRLF is the only permissible replay-byte variation in its CSV.
        fresh = (target / "replay/cells.csv").read_bytes()
        require(fresh.replace(b"\r\n", b"\n") == (ROOT / "run/cells.csv").read_bytes(),
                "replayed primary file (normalize transport line endings only)")
        for key in receipt:
            if key not in {"started_utc", "finished_utc", "cells_sha256"}:
                require(replay[key] == receipt[key], f"replayed receipt: {key}")
        run(target, "audit/independent.py")
        run(target, "audit/compare.py")
        require(digest(target / "audit/mask-recount.csv") == digest(ROOT / "audit/mask-recount.csv"),
                "full independent CSV bytes")
        # Frozen compare.py spells its digest keys using str(relative_path):
        # POSIX separators in the archive, native separators on Windows.
        # Translate only expected path labels; compare every field and digest.
        native_hashes = {str(pathlib.Path(*pathlib.PurePosixPath(k).parts)): v
                         for k, v in audit["sha256"].items()}
        require(len(native_hashes) == len(audit["sha256"]), "unique audit paths")
        require(obj(target / "audit/verified.json") == dict(audit, sha256=native_hashes),
                "independent comparison (native path labels)")
        require(audit["status"] == "PASS" and audit["exact_fraction_values_compared"] == 891,
                "audit decision")
    print("PASS: stored digests; exact primary replay; 33 cells x 27 independent values; original files unchanged.")


if __name__ == "__main__":
    main()
