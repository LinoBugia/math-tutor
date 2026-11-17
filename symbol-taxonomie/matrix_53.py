#!/usr/bin/env python3
"""The two-tier quality matrix of order 53 and its evidence log.

Decision of 2026-09-25 on stop 2: the old guards pin the pre-53 bytes of
symbole-v2.json, symbole-v3.json and explanation-order-v2.json, so they run
green on the historical layers and the merge is checked by check_53.py.

Tier A, the historical layers, in a disposable copy. The delivered tree minus
every file order 53 added, after one run of the unchanged order-47/48 builders
(build_v2.py, build_explanations.py), must be the pre-53 tree byte for byte:
every file of verification-53/tree-before-53.sha256 and no other file. On that
copy the unchanged old matrix (batches/52e/run_matrix.py --label final: the four
package guards, pruefe-v2.py, verify_explanations.py,
verify-explanation-formats.py --json and the old manifests) must be all green.

Tier B, the delivered merge. check_53.py, read-only in the original tree; two
rebuilds in a disposable copy, byte-identical to each other and to the delivered
products; every historical checksum manifest of the tree, whose failures on the
delivered tree may differ from its failures on the pre-53 tree by the three
merge products only; the unchanged old guards on a copy of the delivered tree,
which must fail at their pin on the pre-53 bytes; the new end-state manifest
verification-53/delivery-53.sha256.

Writes only verification-53/final-matrix-53.txt. Run with -B and --scratch <dir>.
"""

import argparse
import hashlib
import shutil
import subprocess
import sys
import tempfile

from pathlib import Path

sys.dont_write_bytecode = True

ROOT = Path(__file__).resolve().parent
CLIENT = ROOT.parent / "math-tutor-poc"
PRE_53 = "verification-53/tree-before-53.sha256"
DELIVERY = "verification-53/delivery-53.sha256"
LOG = "verification-53/final-matrix-53.txt"
MERGE_PRODUCTS = {"symbole-v2.json", "symbole-v3.json", "explanation-order-v2.json"}
BUILD_PRODUCTS = ("symbole-v2.json", "explanation-order-v2.json", "symbole-v3.json", "sample-53.html")
# The unchanged old guards on the delivered tree: directory, command, the pin they must name.
OLD_GUARDS = (
    ("batches/52a", ["check_52a.py"], "expected 320 V2 symbols, got 388"),
    ("batches/52b", ["verify_52b.py"], "expected 320 V2 symbols, got 388"),
    ("batches/52c", ["verify_52c.py"], "expected 320 old symbols, got 388"),
    ("batches/52d", ["check_batch.py"], "shared input changed since the start: symbole-v2.json"),
    (".", ["pruefe-v2.py"], "K3: Symbol IDs, count or order changed"),
    (".", ["verify-explanation-formats.py", "--json"], "HANDOFF: handoff checksum differs: symbole-v2.json"),
    (".", ["verify_explanations.py"], "ORIGINAL: Protected file changed: explanation-order-v2.json"),
)


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def files(root, skip=()):
    return {path.relative_to(root).as_posix(): sha256(path) for path in sorted(root.rglob("*"))
            if path.is_file() and path.name != ".DS_Store" and path.relative_to(root).as_posix() not in skip}


def read_manifest(path):
    entries = {}
    for line in Path(path).read_text().splitlines():
        if line.strip():
            digest, name = line.split("  ", 1)
            entries[name] = digest
    return entries


def disposable(scratch, name):
    base = Path(tempfile.mkdtemp(prefix=f"matrix-53-{name}-", dir=scratch))
    stage = base / "symbol-taxonomie"
    shutil.copytree(ROOT, stage, ignore=shutil.ignore_patterns("__pycache__"))
    (base / "math-tutor-poc").symlink_to(CLIENT, target_is_directory=True)
    return base, stage


class Log:
    def __init__(self):
        self.lines, self.results = [], []

    def run(self, command, cwd, shown=None):
        result = subprocess.run(command, cwd=cwd, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        where = shown or Path(cwd).as_posix().replace(ROOT.as_posix(), "<symbol-taxonomie>")
        printable = " ".join("python3" if part == sys.executable else part for part in command)
        self.lines += [f"$ ({where}) {printable}", result.stdout.rstrip(), f"EXIT={result.returncode}", ""]
        return result

    def check(self, label, ok, detail=""):
        self.results.append((label, bool(ok)))
        self.lines += [f"{'PASS' if ok else 'FAIL'} {label}" + (f": {detail}" if detail else ""), ""]
        print(f"{'PASS' if ok else 'FAIL'} {label}" + (f": {detail}" if detail else ""), flush=True)

    def note(self, text):
        self.lines += [text, ""]


def manifests_in(root):
    """Every historical checksum manifest of the tree, with the directory its paths are relative to."""
    result = {}
    for path in sorted(root.rglob("*.sha256")):
        relative = path.relative_to(root).as_posix()
        if relative.startswith("verification-53/"):
            continue
        entries = read_manifest(path)
        candidates = [root, path.parent.parent, path.parent]
        base = max(candidates, key=lambda folder: sum((folder / name).is_file() for name in entries))
        result[relative] = (entries, base.relative_to(root).as_posix() if base != root else ".")
    return result


def manifest_failures(root, relative, entries, base):
    """Failing entries, named without a leading './' (some manifests write one)."""
    folder = root if base == "." else root / base
    return sorted(name.removeprefix("./") for name, digest in entries.items()
                  if not (folder / name).is_file() or sha256(folder / name) != digest)


def tier_a(log, scratch):
    log.note("== Tier A: the historical layers, rebuilt from the delivered tree in a disposable copy ==")
    base, stage = disposable(scratch, "A")
    try:
        pre = read_manifest(ROOT / PRE_53)
        removed = sorted(name for name in files(stage) if name not in pre)
        for name in removed:
            (stage / name).unlink()
        for folder in sorted((p for p in stage.rglob("*") if p.is_dir()), key=lambda p: -len(p.parts)):
            if not any(folder.iterdir()):
                folder.rmdir()
        log.note(f"files order 53 added, removed from the copy ({len(removed)}): {', '.join(removed)}")
        for script in ("build_v2.py", "build_explanations.py"):
            result = log.run([sys.executable, "-B", script], stage)
            log.check(f"A: unchanged builder {script}", result.returncode == 0)
        now = files(stage)
        differing = sorted(name for name, digest in pre.items() if now.get(name) != digest)
        extra = sorted(set(now) - set(pre))
        log.check("A: the copy is the pre-53 tree byte for byte", not differing and not extra,
                  f"{len(pre)} files of {PRE_53}; differing {differing or 'none'}; extra {extra or 'none'}")
        historical = {relative: manifest_failures(stage, relative, entries, folder)
                      for relative, (entries, folder) in manifests_in(stage).items()}
        result = log.run([sys.executable, "-B", "batches/52e/run_matrix.py", "--label", "final", "--scratch",
                          str(base / "inner")], stage)
        summary = [line for line in result.stdout.splitlines() if line.startswith("SUMMARY")]
        log.check("A: the unchanged old matrix run_matrix.py --label final on the historical layers",
                  result.returncode == 0 and summary == ["SUMMARY: all green"], summary[0] if summary else "no summary")
        old_log = stage / "batches/52e/verification/final-matrix.txt"
        log.note("-- log of run_matrix.py written inside the copy (batches/52e/verification/final-matrix.txt of the copy) --\n"
                 + old_log.read_text().rstrip() + "\n-- end of that log --")
    finally:
        shutil.rmtree(base)
    log.check("A: disposable copy removed", not base.exists())
    return historical


def tier_b(log, scratch, historical):
    log.note("== Tier B: the delivered merge ==")
    result = log.run([sys.executable, "-B", "check_53.py"], ROOT)
    passes = [line for line in result.stdout.splitlines() if line.startswith("PASS")]
    log.check("B: check_53.py on the delivered tree", result.returncode == 0 and len(passes) == 16, f"{len(passes)} PASS lines")

    base, stage = disposable(scratch, "B-build")
    try:
        rounds = []
        for _ in range(2):
            run = log.run([sys.executable, "-B", "build_53.py"], stage)
            rounds.append({name: sha256(stage / name) for name in BUILD_PRODUCTS} if run.returncode == 0 else None)
        delivered = {name: sha256(ROOT / name) for name in BUILD_PRODUCTS}
        log.note("products after build 1, build 2 and as delivered:\n" + "\n".join(
            f"  {name}: {rounds[0][name] if rounds[0] else '-'} / {rounds[1][name] if rounds[1] else '-'} / {delivered[name]}"
            for name in BUILD_PRODUCTS))
        log.check("B: two rebuilds are byte-identical to each other and to the delivered products",
                  rounds[0] is not None and rounds[0] == rounds[1] == delivered)
    finally:
        shutil.rmtree(base)
    log.check("B: disposable build copy removed", not base.exists())

    delivered_manifests = manifests_in(ROOT)
    delivered_failures = {relative: manifest_failures(ROOT, relative, entries, folder)
                          for relative, (entries, folder) in delivered_manifests.items()}
    lines, ok = [], set(delivered_failures) == set(historical)
    for relative in sorted(delivered_failures):
        entries, _ = delivered_manifests[relative]
        before, after = set(historical.get(relative, [])), set(delivered_failures[relative])
        new = sorted(after - before)
        ok = ok and set(new) <= MERGE_PRODUCTS and not (before - after)
        lines.append(f"  {relative}: {len(entries) - len(after)}/{len(entries)} OK on the delivered tree; "
                     f"failing before 53: {sorted(before) or 'none'}; new failures: {new or 'none'}")
    log.note("historical checksum manifests (read-only):\n" + "\n".join(lines))
    log.check("B: historical manifests differ from their pre-53 state by the three merge products only", ok,
              f"{len(delivered_failures)} manifests")

    base, stage = disposable(scratch, "B-old-guards")
    try:
        same = files(stage, skip={LOG}) == files(ROOT, skip={LOG})
        log.check("B: the copy for the old guards equals the delivered tree", same)
        for folder, command, pin in OLD_GUARDS:
            result = log.run([sys.executable, "-B", *command], stage / folder)
            text = result.stdout
            log.check(f"B: old guard {folder}/{' '.join(command)} fails at its pin on the pre-53 bytes",
                      result.returncode != 0 and pin in text, pin)
    finally:
        shutil.rmtree(base)
    log.check("B: disposable copy for the old guards removed", not base.exists())

    if (ROOT / DELIVERY).is_file():
        result = log.run(["shasum", "-a", "256", "-c", DELIVERY], ROOT)
        rows = [line for line in result.stdout.splitlines() if line.strip()]
        log.check("B: new end-state manifest", result.returncode == 0 and all(line.endswith(": OK") for line in rows),
                  f"{sum(line.endswith(': OK') for line in rows)}/{len(rows)} OK")
    else:
        log.check("B: new end-state manifest", False, f"{DELIVERY} is missing")
    result = log.run(["shasum", "-a", "256", "-c", "batches/52e/verification/delivery-52e.sha256"], ROOT)
    rows = [line for line in result.stdout.splitlines() if line.strip()]
    log.check("B: 52e delivery manifest (the input of 53)", result.returncode == 0,
              f"{sum(line.endswith(': OK') for line in rows)}/{len(rows)} OK")
    result = log.run(["shasum", "-a", "256", "-c", PRE_53], ROOT)
    failed = sorted(line.rsplit(":", 1)[0] for line in result.stdout.splitlines() if line.endswith("FAILED"))
    log.check("B: pre-53 tree: only the three merge products changed", set(failed) == MERGE_PRODUCTS,
              f"{sum(line.endswith(': OK') for line in result.stdout.splitlines())} OK, FAILED: {failed}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--scratch", type=Path, required=True, help="parent directory for the disposable copies")
    args = parser.parse_args()
    args.scratch.mkdir(parents=True, exist_ok=True)
    log = Log()
    before = files(ROOT, skip={LOG})
    historical = tier_a(log, args.scratch)
    tier_b(log, args.scratch, historical)
    after = files(ROOT, skip={LOG})
    leftovers = sorted(path.name for path in args.scratch.glob("matrix-53-*"))
    log.check("original tree unchanged by the matrix", before == after and not leftovers,
              f"{len(after)} files hashed before and after; leftover copies: {leftovers or 'none'}")
    failed = [label for label, ok in log.results if not ok]
    log.note("SUMMARY: " + ("all green" if not failed else "RED: " + "; ".join(failed)))
    for label, ok in log.results:
        log.lines.append(f"  {'PASS' if ok else 'FAIL'}  {label}")
    (ROOT / LOG).write_text("\n".join(log.lines).rstrip() + "\n")
    print("SUMMARY: " + ("all green" if not failed else "RED: " + "; ".join(failed)))
    print(f"log written: {LOG}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
