#!/usr/bin/env python3
"""Inject failures into the separate delivery, restore bytes, run shasum -c.

Every mutation is restored in finally, including when a negative test fails.
Legacy files and the approved design are never modified.
"""

import hashlib
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
EVIDENCE = ROOT / "verification-47"


def mutate(case):
    name = {"missing-migration": "migration-klassen.json", "retained-id-change": "klassen-v2.json"}.get(case, "symbole-v2.json")
    path = ROOT / name
    content = json.loads(path.read_bytes())
    if case == "no-class":
        content["symbole"][0]["class_ids"] = []
    elif case == "stage-change":
        content["symbole"][0]["class_ids"][-1] = "stufe-mittelstufe"
    elif case == "explanation-change":
        content["symbole"][0]["explanation"]["en"] += " Changed."
    elif case == "missing-migration":
        del content["grundrechenarten"]
    elif case == "retired-id":
        content["symbole"][0]["class_ids"][0] = "grundrechenarten"
    elif case == "narrow-scope-regression":
        symbol = next(s for s in content["symbole"] if s["id"] == "gradient")
        symbol["class_ids"].append("vektoranalysis")
    elif case == "retained-id-change":
        record = next(row for row in content["klassen"] if row["id"] == "potenzen-und-wurzeln")
        record["id"] = "potenzen_und_wurzeln"
    else:
        raise ValueError(case)
    path.write_text(json.dumps(content, ensure_ascii=False, indent=2) + "\n")


def main():
    names = ["klassen-v2.json", "symbole-v2.json", "migration-klassen.json",
             "assignment-audit-v2.json", "explanation-order-v2.json", "alt-neu-v2.md"]
    originals = {name: (ROOT / name).read_bytes() for name in names}
    checksum = "".join(f"{hashlib.sha256(content).hexdigest()}  {name}\n"
                       for name, content in originals.items())
    (EVIDENCE / "mutation-baseline.sha256").write_text(checksum)
    cases = {
        "no-class": "K1: Symbol 'plus' has no classes",
        "stage-change": "K2: Stage assignment changed for 'plus'",
        "explanation-change": "K3: Protected field changed for 'plus': explanation",
        "missing-migration": "K4c: Old class IDs without migration: ['grundrechenarten']",
        "retired-id": "K4a: Retired class ID on 'plus'",
        "narrow-scope-regression": "ORDER48: Wrong priority for gradient",
        "retained-id-change": "K4b: Retained IDs changed or missing: ['potenzen-und-wurzeln']",
    }
    for case, expected in cases.items():
        log = []
        try:
            mutate(case)
            result = subprocess.run([sys.executable, "-B", "pruefe-v2.py"], cwd=ROOT,
                                    text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            log.extend([result.stdout.rstrip(), f"EXIT={result.returncode}"])
            if result.returncode == 0 or expected not in result.stdout:
                raise AssertionError(f"Negative test did not detect the expected failure: {case}\n{result.stdout}")
        finally:
            for name, content in originals.items():
                (ROOT / name).write_bytes(content)
            check = subprocess.run(["shasum", "-a", "256", "-c", "verification-47/mutation-baseline.sha256"],
                                   cwd=ROOT, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            log.extend(["RESTORATION", check.stdout.rstrip(), f"RESTORATION_EXIT={check.returncode}"])
            (EVIDENCE / f"negative-{case}.txt").write_text("\n".join(log) + "\n")
            if check.returncode:
                raise AssertionError(f"Byte restoration failed after {case}")
        print(case + ": " + log[0] + "; exit 1; restored, shasum -c exit 0")
    final = subprocess.run([sys.executable, "-B", "pruefe-v2.py"], cwd=ROOT)
    return final.returncode


if __name__ == "__main__":
    sys.exit(main())
