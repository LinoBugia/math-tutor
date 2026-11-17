#!/usr/bin/env python3
"""Validate the order-48 delivery. Negative fixtures may use --candidate."""

import argparse
import json
import sys
from pathlib import Path

from explanations import CheckError, validate


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate", type=Path, help="Validate a fixture without comparing to authored content")
    parser.add_argument("--json", action="store_true", help="Print the measured quality matrix")
    args = parser.parse_args()
    try:
        metrics = validate(args.candidate, check_content=args.candidate is None)
    except (CheckError, ValueError, KeyError, TypeError, OSError) as error:
        print(f"FAIL {error}")
        return 1
    if args.json:
        print(json.dumps(metrics, ensure_ascii=False, indent=2))
    else:
        print(f"PASS: {metrics['symbols']} symbols; {metrics['structured']} structured / {metrics['legacy']} unchanged legacy; "
              f"{metrics['rendered']} strict KaTeX + real CatalogMarkdown renders; {metrics['protected_files']} protected files unchanged.")
        for locale, stats in metrics["similarity"].items():
            print(f"SIMILARITY {locale}: {stats['pairs']} pairs; max={stats['maximum']['score']:.6f}; findings={len(stats['findings'])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
