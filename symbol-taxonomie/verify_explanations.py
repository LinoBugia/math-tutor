#!/usr/bin/env python3
"""Repeat the full legacy, V2 and V3 matrix using disposable legacy copies."""

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile

from pathlib import Path
from explanations import ROOT, verify_originals

EVIDENCE = ROOT / "verification-48"


def run(name, command, cwd=ROOT):
    result = subprocess.run(command, cwd=cwd, env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"),
                            text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    (EVIDENCE / f"final-{name}.txt").write_text(result.stdout + f"\nEXIT={result.returncode}\n")
    print(f"{name}: exit {result.returncode}; verification-48/final-{name}.txt", flush=True)
    if result.returncode:
        print(result.stdout)
        raise SystemExit(result.returncode)
    return result.stdout


def main():
    print(f"Protected before checks: {verify_originals()}", flush=True)
    run("original-check", ["shasum", "-a", "256", "-c", "verification-48/original.sha256"])
    run("delivery47-check", ["shasum", "-a", "256", "-c", "verification-47/delivery.sha256"])
    run("v2", [sys.executable, "-B", "pruefe-v2.py"])
    with tempfile.TemporaryDirectory(prefix="final-legacy-", dir=EVIDENCE) as scratch:
        stage = Path(scratch) / "symbol-taxonomie"
        shutil.copytree(ROOT, stage, ignore=shutil.ignore_patterns("verification-48", "__pycache__"))
        run("legacy-wrapper", [sys.executable, "-B", "verify_legacy_v2.py", "final"], stage)
        for name in ("legacy", "design", "original-check"):
            shutil.copyfile(stage / "verification-47" / f"final-{name}.txt", EVIDENCE / f"final-legacy-{name}.txt")
        run("v2-negative", [sys.executable, "-B", "test_v2_failures.py"], stage)
    run("build-first", [sys.executable, "-B", "build_explanations.py"])
    names = ("symbole-v3.json", "sample-48.html", "sample-48.md")
    first = {name: (ROOT / name).read_bytes() for name in names}
    run("build-second", [sys.executable, "-B", "build_explanations.py"])
    assert all((ROOT / name).read_bytes() == first[name] for name in names), "Nondeterministic build"
    (EVIDENCE / "final-determinism.txt").write_text("Two independent builds: byte-identical V3, HTML and Markdown.\n" +
        "\n".join(f"{hashlib.sha256(first[name]).hexdigest()}  {name}" for name in names) + "\nEXIT=0\n")
    run("v3", [sys.executable, "-B", "pruefe-erklaerungen.py"])
    output = run("metrics", [sys.executable, "-B", "pruefe-erklaerungen.py", "--json"])
    (EVIDENCE / "final-metrics.json").write_text(json.dumps(json.loads(output), ensure_ascii=False, indent=2) + "\n")
    run("tests", [sys.executable, "-B", "-m", "unittest", "-v", "test_explanations"])
    run("protected-after", ["shasum", "-a", "256", "-c", "verification-48/original.sha256"])
    print("PASS: full matrix, deterministic builds, isolated negative probes, protected files unchanged.")


if __name__ == "__main__":
    main()
