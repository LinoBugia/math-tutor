#!/usr/bin/env python3
"""Red probes of order 53a, each in its own disposable copy of symbol-taxonomie.

The 13 probes of order 53 run again, imported unchanged from probes_53.py, and
the probes of order 53a follow them. The procedure is that of order 53: copy the
delivered tree (the client is linked read-only), prove that the unchanged copy
passes check_53.py, change exactly one thing, rebuild with build_53.py where the
probe changes a source, and run check_53.py again. The check must end with
exit 1 and name the expected guard. The copy is removed afterwards. The original
tree is hashed before and after all probes and must be unchanged; the log
verification-53a/probes-53a.txt is written after that comparison.

probes_53.py itself stays as delivered by order 53 and is not run in the
original tree any more: it would rewrite verification-53/probes-53.txt.

Run with -B; --scratch sets the parent directory of the copies.
"""

import argparse
import shutil
import sys

from pathlib import Path

sys.dont_write_bytecode = True

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

import probes_53  # noqa: E402  (order 53, unchanged)

from probes_53 import copy_tree, edit, run, tree_hash  # noqa: E402

LOG = ROOT / "verification-53a" / "probes-53a.txt"


# ---------------------------------------------------------------- the changes

def gap_reopened(symbol_id):
    def change(stage):
        edit(stage, "merge-53.json", lambda data: data.update(
            task_gaps=[gap for gap in data["task_gaps"] if gap["symbol_id"] != symbol_id]))
    return change


def listed_not_written(batch, task_id, symbol_id):
    """The task lists a layer notation of its own class that it never writes."""
    def change(stage):
        def tasks(data):
            task = next(row for row in data["tasks"] if row["id"] == task_id)
            task["required_symbol_ids"].append(symbol_id)
        edit(stage, f"batches/{batch}/task-probes.json", tasks)
    return change


def duplicate_reversed(stage):
    """The acceptance probe D of order 53: keep set-builder (52d) instead of set-builder-notation (52a)."""
    def change(data):
        row = data["duplicates"][0]
        row["kept_id"], row["retired_id"] = row["retired_id"], row["kept_id"]
        row["kept_batch_id"], row["retired_batch_id"] = row["retired_batch_id"], row["kept_batch_id"]
    edit(stage, "merge-53.json", change)


def gap_without_rule(stage):
    """A fourth gap as data only: the task writes the unit as text, and no rule recognises a unit."""
    edit(stage, "merge-53.json", lambda data: data["task_gaps"].append({
        "symbol_id": "unit-meter", "topic_class_id": "mechanik-und-bewegung",
        "evidence": {"52c-mechanik-08": "$h=5$ m"},
        "decided_in": "probe of order 53a, not a decision", "decided_on": "2026-10-02",
        "reason": "Probe of order 53a: a gap that no rule demands."}))


def keyboard_notation_added(stage):
    """One more catalog notation of keyboard characters only, without a recognition rule."""
    def change(data):
        row = next(symbol for symbol in data["symbols"] if symbol["id"] == "circle-area")
        row["latex"] = "A=k*r*r"
    edit(stage, "batches/52c/new-symbols.json", change)


# name, change, rebuild after the change, expected check code, expected text in the FAIL line
PROBES = (
    ("definition-gap-reopened", "the task gap defined-as removed from merge-53.json (acceptance probe G1 of order 53)",
     gap_reopened("defined-as"), True, "NOTATION.LAYER", "52b-folgen-08 writes := but lists no defined-as"),
    ("matrix-gap-reopened", "the task gap augmented-matrix removed from merge-53.json (acceptance probe G2 of order 53)",
     gap_reopened("augmented-matrix"), True, "NOTATION.LAYER",
     "52c-matrix-05 writes (\\begin{array}{ccc|c} but lists no augmented-matrix"),
    ("definition-listed-not-written", "defined-as added to the list of 52b-folgen-01, which writes no :=",
     listed_not_written("52b", "52b-folgen-01", "defined-as"), True, "NOTATION.LAYER",
     "52b-folgen-01 lists defined-as, but its notation is never written"),
    ("duplicate-reversed", "the duplicate decision reversed in merge-53.json (acceptance probe D of order 53)",
     duplicate_reversed, True, "DUPLICATE",
     "merge-53.json overview.sample_cards[4] names set-builder-notation, but the duplicate decision "
     "set-builder-notation (52a) -> set-builder retires that ID"),
    ("matrix-listed-not-written", "augmented-matrix added to the list of 52a-lgs-01, which writes no matrix with a rule",
     listed_not_written("52a", "52a-lgs-01", "augmented-matrix"), True, "NOTATION.LAYER",
     "52a-lgs-01 lists augmented-matrix, but its notation is never written"),
    ("gap-without-rule", "a fourth task gap unit-meter -> mechanik-und-bewegung added to merge-53.json as data only",
     gap_without_rule, True, "GAPS", "52c-mechanik-08: no rule demands unit-meter"),
    ("keyboard-notation-added", "LaTeX of circle-area in batches/52c set to the keyboard-composed A=k*r*r",
     keyboard_notation_added, True, "RULE", "keyboard-composed notations without a recognition rule: ['circle-area']"),
)


# ---------------------------------------------------------------- running

def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--scratch", type=Path, required=True, help="parent directory for the disposable copies")
    args = parser.parse_args()
    args.scratch.mkdir(parents=True, exist_ok=True)
    before = tree_hash(ROOT)
    lines, results = [], []
    probes = [("53", probe) for probe in probes_53.PROBES] + [("53a", probe) for probe in PROBES]
    for number, (order, (name, description, change, rebuild, code, text)) in enumerate(probes, 1):
        base, stage = copy_tree(args.scratch, name)
        try:
            control, _ = run(["check_53.py"], stage)
            change(stage)
            build_code, build_output = run(["build_53.py"], stage) if rebuild else (None, "")
            check_code, check_output = run(["check_53.py"], stage)
        finally:
            shutil.rmtree(base)
        first = next((line for line in check_output.splitlines() if line.startswith("FAIL")), check_output[:300])
        ok = control == 0 and check_code == 1 and first.startswith(f"FAIL {code}:") and text in first
        results.append(ok)
        lines += [f"== probe {number} (order {order}): {name} ==", f"change: {description}",
                  f"control on the unchanged copy: exit {control}"]
        if rebuild:
            lines.append(f"rebuild with build_53.py: exit {build_code}" + (f" -> {build_output.splitlines()[-1]}" if build_code else ""))
        lines += [f"check_53.py: exit {check_code}", first,
                  f"expected: exit 1, FAIL {code}: ... {text} ... -> {'as expected' if ok else 'NOT AS EXPECTED'}",
                  f"copy removed: {not base.exists()}", ""]
        print(f"probe {number:2d} (order {order}) {name}: {'red as expected' if ok else 'NOT AS EXPECTED'} ({first[:140]})", flush=True)
    after = tree_hash(ROOT)
    unchanged = before == after
    leftovers = sorted(path.name for path in args.scratch.glob("probe-53-*"))
    passed = all(results) and unchanged and not leftovers
    summary = (f"{'PASS' if passed else 'FAIL'} PROBES: {sum(results)}/{len(results)} red as expected "
               f"({len(probes_53.PROBES)} of order 53, {len(PROBES)} of order 53a); every copy removed: {not leftovers}; "
               f"original tree unchanged: {unchanged} ({len(after)} files hashed before and after)")
    lines.append(summary)
    LOG.parent.mkdir(exist_ok=True)
    LOG.write_text("\n".join(lines) + "\n")
    print(summary)
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
