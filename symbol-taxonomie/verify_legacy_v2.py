#!/usr/bin/env python3
"""Run the complete existing matrix on a disposable copy inside this tree."""

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
EVIDENCE = ROOT / "verification-47"


def main():
    phase = sys.argv[1] if len(sys.argv) > 1 else "final"
    if phase not in {"baseline", "final"}:
        raise SystemExit("Phase must be baseline or final")
    with tempfile.TemporaryDirectory(prefix="legacy-", dir=EVIDENCE) as scratch:
        stage = Path(scratch)
        for name in ("werkzeuge", "schema"):
            shutil.copytree(ROOT / name, stage / name)
        for name in ("klassen.json", "symbole.json", "nicht-darstellbar.json", "pruefe-alles.sh"):
            shutil.copy2(ROOT / name, stage / name)
        environment = dict(os.environ, TMPDIR=str(stage), PYTHONDONTWRITEBYTECODE="1")
        commands = [
            ("legacy", ["sh", "pruefe-alles.sh"]),
            ("design", ["python3", "-B", str(ROOT / "entwurf/pruefe.py")]),
        ]
        for name, command in commands:
            result = subprocess.run(command, cwd=stage, env=environment, text=True,
                                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            (EVIDENCE / f"{phase}-{name}.txt").write_text(result.stdout + f"\nEXIT={result.returncode}\n")
            print(f"{name}: exit {result.returncode}; log: verification-47/{phase}-{name}.txt")
            if result.returncode:
                print(result.stdout)
                return result.returncode
        for name in ("klassen.json", "symbole.json"):
            if (ROOT / name).read_bytes() != (stage / name).read_bytes():
                raise SystemExit(f"Legacy rebuild changed bytes: {name}")
        print("Legacy rebuild: both files byte-identical to the untouched originals")
    result = subprocess.run(["shasum", "-a", "256", "-c", "verification-47/original.sha256"],
                            cwd=ROOT, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    (EVIDENCE / f"{phase}-original-check.txt").write_text(result.stdout + f"\nEXIT={result.returncode}\n")
    print(f"Original checksums: exit {result.returncode}")
    return result.returncode


if __name__ == "__main__":
    sys.exit(main())
