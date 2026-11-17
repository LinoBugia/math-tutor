#!/usr/bin/env python3
"""Red probes of order 53, each in its own disposable copy of symbol-taxonomie.

Every probe copies the delivered tree (the client is linked read-only), proves
that the unchanged copy passes check_53.py, changes exactly one thing, rebuilds
with build_53.py where the probe changes a source, and runs check_53.py again.
The check must end with exit 1 and name the expected guard. The copy is removed
afterwards. The original tree is hashed before and after all probes and must be
unchanged; the log verification-53/probes-53.txt is written after that
comparison. Run with -B; --scratch sets the parent directory of the copies.
"""

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile

from pathlib import Path

sys.dont_write_bytecode = True

ROOT = Path(__file__).resolve().parent
CLIENT = ROOT.parent / "math-tutor-poc"
LOG = ROOT / "verification-53" / "probes-53.txt"


def load(path):
    return json.loads(path.read_text())


def dump(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n")


def edit(stage, relative, change):
    path = stage / relative
    data = load(path)
    change(data)
    dump(path, data)


# ---------------------------------------------------------------- the changes

def remove_new_symbol(stage):
    """circle-area leaves batches/52c completely: record, justification and explanation."""
    def symbols(data):
        data["symbols"] = [row for row in data["symbols"] if row["id"] != "circle-area"]
        data["justifications"] = [row for row in data["justifications"] if row["symbol_id"] != "circle-area"]
    edit(stage, "batches/52c/new-symbols.json", symbols)
    edit(stage, "batches/52c/explanations.json",
         lambda data: data.update(explanations=[e for e in data["explanations"] if e["symbol_id"] != "circle-area"]))


def remove_membership(stage):
    edit(stage, "batches/52a/additional-memberships.json", lambda data: data.update(memberships=[
        row for row in data["memberships"] if (row["symbol_id"], row["topic_class_id"]) != ("prozent", "finanzmathematik")]))


def remove_greek_statement(stage):
    def change(data):
        entry = next(e for e in data["explanations"] if e["symbol_id"] == "omicron")
        del entry["content"]["de"]["greek_letter"]["no_canonical_use"]
    edit(stage, "batches/52c/explanations.json", change)


def remove_explanation(stage):
    edit(stage, "batches/52a/explanations.json",
         lambda data: data.update(explanations=[e for e in data["explanations"] if e["symbol_id"] != "bruch"]))


def dependency_not_delivered(stage):
    def change(data):
        task = next(t for t in data["tasks"] if t["id"] == "52c-koordinaten-03")
        task["external_new_symbol_dependencies"][0]["symbol_id"] = "linear-function-form-x"
    edit(stage, "batches/52c/task-probes.json", change)


def same_latex_other_meaning(stage):
    """A second ID for \\deg(v) with another meaning, the case 52d warned about (degree of a polynomial)."""
    vertex = next(e for e in load(stage / "batches/52d/explanations.json")["explanations"] if e["symbol_id"] == "vertex-degree")

    def symbols(data):
        data["symbols"].append({
            "id": "polynomial-degree", "latex": "\\deg(v)", "unicode": None,
            "label": {"de": "Grad eines Polynoms", "en": "Degree of a polynomial"},
            "explanation": {"de": "Gibt die höchste Potenz an, die in einem Polynom mit einem Koeffizienten ungleich null vorkommt.",
                            "en": "Gives the highest power that occurs in a polynomial with a nonzero coefficient."},
            "class_ids": ["polynom-und-rationale-funktionen", "stufe-oberstufe"],
            "quelle": ["Probe of order 53, not a delivery"]})
        data["justifications"].append({"symbol_id": "polynomial-degree", "task_probe_ids": ["52a-polynom-01"],
                                       "reason": "Probe of order 53: same LaTeX as vertex-degree, other meaning."})
    edit(stage, "batches/52a/new-symbols.json", symbols)
    edit(stage, "batches/52a/explanations.json",
         lambda data: data["explanations"].append({**json.loads(json.dumps(vertex)), "symbol_id": "polynomial-degree"}))


def hand_edit_v2(stage):
    def change(data):
        data["symbole"][0]["label"]["de"] = "Pluszeichen (von Hand)"
    edit(stage, "symbole-v2.json", change)


def old_builder(stage):
    result = subprocess.run([sys.executable, "-B", "build_v2.py"], cwd=stage, text=True, capture_output=True)
    if result.returncode:
        raise RuntimeError(result.stdout + result.stderr)


def duplicate_undeclared(stage):
    edit(stage, "merge-53.json", lambda data: data.update(duplicates=[]))


def point_gap_reopened(stage):
    edit(stage, "merge-53.json", lambda data: data.update(
        task_gaps=[gap for gap in data["task_gaps"] if gap["symbol_id"] != "point-coordinates"]))


def wrong_variant_glyph(stage):
    def change(data):
        entry = next(e for e in data["explanations"] if e["symbol_id"] == "pi-variante")
        for locale in ("de", "en"):
            entry["content"][locale]["greek_letter"]["lowercase_glyph"] = "π"
    edit(stage, "batches/52c/explanations.json", change)


def v1_changed(stage):
    def change(data):
        data["symbole"][0]["label"]["de"] = "Pluszeichen (V1 geändert)"
    edit(stage, "symbole.json", change)


def delivered_stage_changed(stage):
    def change(data):
        row = next(s for s in data["symbols"] if s["id"] == "circle-area")
        row["class_ids"] = [key if key != "stufe-mittelstufe" else "stufe-oberstufe" for key in row["class_ids"]]
    edit(stage, "batches/52c/new-symbols.json", change)


# name, change, rebuild after the change, expected check code, expected text in the FAIL line
PROBES = (
    ("new-symbol-removed", "circle-area removed from batches/52c (record, justification, explanation)",
     remove_new_symbol, True, "COVERAGE", "circle-area"),
    ("membership-removed", "membership prozent -> finanzmathematik removed from batches/52a",
     remove_membership, True, "COVERAGE", "prozent, which is not a member of finanzmathematik"),
    ("greek-statement-removed", "no_canonical_use of omicron (de) removed in batches/52c",
     remove_greek_statement, True, "CONTRACT.greek_letter", "omicron.de.greek_letter missing field: no_canonical_use"),
    ("explanation-removed", "explanation of bruch removed from batches/52a",
     remove_explanation, True, "EXPLANATION", "bruch"),
    ("dependency-not-delivered", "52c-koordinaten-03 depends on linear-function-form-x instead of linear-function-form",
     dependency_not_delivered, True, "DEPENDENCY", "linear-function-form-x, which 52a does not deliver"),
    ("same-latex-other-meaning", "a second ID polynomial-degree with the LaTeX \\deg(v) of vertex-degree added to batches/52a",
     same_latex_other_meaning, True, "CONFLICT", "polynomial-degree"),
    ("hand-edit-v2", "symbole-v2.json edited by hand, no rebuild",
     hand_edit_v2, False, "BUILD", "symbole-v2.json differs from the build"),
    ("old-builder-run", "the unchanged order-47 builder build_v2.py run in the copy",
     old_builder, False, "BUILD", "Repair: python3 -B build_53.py"),
    ("duplicate-undeclared", "the duplicate decision removed from merge-53.json",
     duplicate_undeclared, True, "CONFLICT", "an undeclared duplicate"),
    ("point-gap-reopened", "the task gap point-coordinates removed from merge-53.json",
     point_gap_reopened, True, "NOTATION.LAYER", "lists no point-coordinates"),
    ("wrong-variant-glyph", "lowercase glyph of pi-variante set to π in batches/52c",
     wrong_variant_glyph, True, "GREEK.GLYPH", "pi-variante"),
    ("v1-changed", "a label in symbole.json (V1) changed",
     v1_changed, True, "PINS", "symbole.json"),
    ("delivered-stage-changed", "stage of circle-area changed in batches/52c",
     delivered_stage_changed, True, "PINS", "batches/52c/new-symbols.json"),
)


# ---------------------------------------------------------------- running

def tree_hash(root):
    return {path.relative_to(root).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in sorted(root.rglob("*")) if path.is_file() and path.relative_to(root).as_posix() != LOG.relative_to(ROOT).as_posix()}


def run(command, cwd):
    result = subprocess.run([sys.executable, "-B", *command], cwd=cwd, text=True, capture_output=True)
    return result.returncode, (result.stdout + result.stderr).strip()


def copy_tree(scratch, name):
    base = Path(tempfile.mkdtemp(prefix=f"probe-53-{name}-", dir=scratch))
    stage = base / "symbol-taxonomie"
    shutil.copytree(ROOT, stage, ignore=shutil.ignore_patterns("__pycache__"))
    (base / "math-tutor-poc").symlink_to(CLIENT, target_is_directory=True)
    return base, stage


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--scratch", type=Path, required=True, help="parent directory for the disposable copies")
    args = parser.parse_args()
    args.scratch.mkdir(parents=True, exist_ok=True)
    before = tree_hash(ROOT)
    lines, results = [], []
    for number, (name, description, change, rebuild, code, text) in enumerate(PROBES, 1):
        base, stage = copy_tree(args.scratch, name)
        try:
            control, control_output = run(["check_53.py"], stage)
            change(stage)
            build_code, build_output = run(["build_53.py"], stage) if rebuild else (None, "")
            check_code, check_output = run(["check_53.py"], stage)
        finally:
            shutil.rmtree(base)
        first = next((line for line in check_output.splitlines() if line.startswith("FAIL")), check_output[:300])
        ok = control == 0 and check_code == 1 and first.startswith(f"FAIL {code}:") and text in first
        results.append(ok)
        lines += [f"== probe {number}: {name} ==", f"change: {description}",
                  f"control on the unchanged copy: exit {control}"]
        if rebuild:
            lines.append(f"rebuild with build_53.py: exit {build_code}" + (f" -> {build_output.splitlines()[-1]}" if build_code else ""))
        lines += [f"check_53.py: exit {check_code}", first, f"expected: exit 1, FAIL {code}: ... {text} ... -> {'as expected' if ok else 'NOT AS EXPECTED'}",
                  f"copy removed: {not base.exists()}", ""]
        print(f"probe {number:2d} {name}: {'red as expected' if ok else 'NOT AS EXPECTED'} ({first[:120]})", flush=True)
    after = tree_hash(ROOT)
    unchanged = before == after
    leftovers = sorted(path.name for path in args.scratch.glob("probe-53-*"))
    summary = (f"{'PASS' if all(results) and unchanged and not leftovers else 'FAIL'} PROBES: {sum(results)}/{len(results)} red as expected; "
               f"every copy removed: {not leftovers}; original tree unchanged: {unchanged} ({len(after)} files hashed before and after)")
    lines.append(summary)
    LOG.parent.mkdir(exist_ok=True)
    LOG.write_text("\n".join(lines) + "\n")
    print(summary)
    return 0 if all(results) and unchanged and not leftovers else 1


if __name__ == "__main__":
    sys.exit(main())
