#!/usr/bin/env python3
"""The two-tier quality matrix of order 53 on the state of order 53a.

matrix_53.py is imported unchanged and runs both tiers as before. Three names
differ: the end-state manifest and the log are those of order 53a, and the
manifests in verification-53a/ are, like those in verification-53/, no
historical manifests of the pre-53 tree.

matrix_53.py itself is not run in the original tree any more: it would rewrite
verification-53/final-matrix-53.txt and fail at verification-53/delivery-53.sha256,
which pins the three files order 53a changed (check_53.py, PINS, names them).

Writes only verification-53a/final-matrix-53a.txt. Run with -B and --scratch <dir>.
"""

import sys

from pathlib import Path

sys.dont_write_bytecode = True

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

import matrix_53  # noqa: E402  (order 53, unchanged)

EVIDENCE = "verification-53a/"
matrix_53.DELIVERY = EVIDENCE + "delivery-53a.sha256"
matrix_53.LOG = EVIDENCE + "final-matrix-53a.txt"
historical_manifests = matrix_53.manifests_in


def manifests_in(root):
    return {name: entry for name, entry in historical_manifests(root).items() if not name.startswith(EVIDENCE)}


matrix_53.manifests_in = manifests_in


if __name__ == "__main__":
    (ROOT / EVIDENCE).mkdir(exist_ok=True)
    sys.exit(matrix_53.main())
