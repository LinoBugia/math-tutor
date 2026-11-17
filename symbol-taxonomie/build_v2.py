#!/usr/bin/env python3
"""Build the separate order-47 delivery without rewriting any legacy file."""

import copy
import json
import re
from pathlib import Path

from v2_decisions import (
    EXTRA_TOPICS, MIGRATION_ADDITIONS, NOTATION, RETAINED_ID_SPLITS, SPLITS,
)

ROOT = Path(__file__).resolve().parent
CLASS_ARRAY = re.compile(rb'("class_ids":\s*)(\[[^\]]*\])')


def load(name):
    return json.loads((ROOT / name).read_bytes())


def encode(value):
    return (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode()


def migration_targets(design):
    mapping = {}
    for row in design["altklassen"]:
        key = row["id"]
        if key in RETAINED_ID_SPLITS:
            targets = RETAINED_ID_SPLITS[key]
        elif row["achse"] == "stufe":
            targets = [key]
        elif key in NOTATION:
            targets = [NOTATION[key]]
        else:
            targets = row["ziel"] + MIGRATION_ADDITIONS.get(key, [])
        mapping[key] = list(targets)
    return mapping


def make_classes(old, design):
    document = {key: value for key, value in old.items() if key != "klassen"}
    document.update({
        "$schema": "./schema/klassen-v2.schema.json",
        "version": "2.0.0", "stand": "2026-09-21",
        "hinweis": "Separate order-47 delivery. Apply only through order 49. "
        "Topic parent_id references an approved superclass. Superclasses have "
        "parent_id null and are navigation only. Notation is art=notation. "
        "Legacy stage records are unchanged; their art is inferred from axis.",
    })
    records = []
    for section in ("oberklassen", "themenklassen"):
        for row in design[section]:
            records.append({
                "id": row["id"], "name": row["id"], "axis": "fach", "art": "fach",
                "parent_id": row.get("oberklasse"),
                "label": row["label"], "description": row["beschreibung"],
            })
    old_by_id = {row["id"]: row for row in old["klassen"]}
    for old_id, new_id in NOTATION.items():
        row = copy.deepcopy(old_by_id[old_id])
        row.update(id=new_id, name=new_id, art="notation")
        records.append(row)
    records.extend(copy.deepcopy(row) for row in old["klassen"] if row["axis"] == "stufe")
    document["klassen"] = records
    return document


def assignments(old_symbols, mapping):
    decisions = {}
    audit = {}
    for source, rows in SPLITS.items():
        expected = {s["id"] for s in old_symbols if source in s["class_ids"]}
        identifiers = [row[0] for row in rows]
        if set(identifiers) != expected or len(identifiers) != len(expected):
            raise ValueError(f"Incomplete or duplicate decisions for {source}: "
                             f"missing={sorted(expected-set(identifiers))}, "
                             f"unexpected={sorted(set(identifiers)-expected)}")
        decisions[source] = {}
        audit[source] = []
        for symbol_id, positions, reason in rows:
            targets = [mapping[source][position - 1] for position in positions]
            if not targets or len(targets) != len(set(targets)) or not reason.strip():
                raise ValueError(f"Invalid split decision: {source}/{symbol_id}")
            decisions[source][symbol_id] = targets
            audit[source].append({"symbol_id": symbol_id, "targets": targets, "reason": reason})
    output = {}
    for symbol in old_symbols:
        selected = []
        for source in symbol["class_ids"]:
            targets = (decisions[source][symbol["id"]]
                       if source in decisions else mapping[source])
            selected.extend(targets)
        selected.extend(target for target, _ in EXTRA_TOPICS.get(symbol["id"], []))
        output[symbol["id"]] = list(dict.fromkeys(selected))
    if set(EXTRA_TOPICS) - set(output):
        raise ValueError("An extra placement refers to an unknown symbol")
    return output, audit


def make_symbols(raw, old_symbols, selected):
    """Replace only class_ids array bytes, preserving even unrelated whitespace."""
    index = iter(old_symbols)

    def replace(match):
        symbol = next(index)
        values = selected[symbol["id"]]
        body = b"[\n" + b",\n".join(
            b"        " + json.dumps(value).encode() for value in values
        ) + b"\n      ]"
        return match[1] + body

    result, count = CLASS_ARRAY.subn(replace, raw)
    if count != len(old_symbols):
        raise ValueError("The symbol file does not have exactly one class_ids array per symbol")
    return result


def make_order(design, symbols):
    """Deduplicate symbols at their highest-evidence topic; keep source-order ties."""
    topics = sorted(design["themenklassen"], key=lambda row: -row["belege"]["gesamt"])
    seen = set()
    queue = []
    for topic in topics:
        for symbol in symbols:
            if symbol["id"] not in seen and topic["id"] in symbol["class_ids"]:
                queue.append({"rank": len(queue) + 1, "symbol_id": symbol["id"],
                              "priority_topic": topic["id"],
                              "evidence_count": topic["belege"]["gesamt"]})
                seen.add(symbol["id"])
    for notation_id in NOTATION.values():
        for symbol in symbols:
            if symbol["id"] not in seen and notation_id in symbol["class_ids"]:
                queue.append({"rank": len(queue) + 1, "symbol_id": symbol["id"],
                              "priority_topic": None, "notation_class": notation_id,
                              "evidence_count": 0})
                seen.add(symbol["id"])
    if seen != {s["id"] for s in symbols}:
        raise ValueError("The explanation queue does not cover the whole symbol inventory")
    return {"rule": "Descending topic evidence count from order 42; ties use approved "
            "topic order, then legacy symbol order. Each symbol appears once at its "
            "highest-evidence topic. Notation-only symbols follow by notation group "
            "and legacy symbol order. Evidence counts are curriculum-index rows, "
            "not measured exercise frequencies.", "symbols": queue}


def migration_protocol(design, mapping):
    """Render the updated German management protocol next to the delivery."""
    lines = ["# Alt → Neu für Auftrag 47", "",
             "Erzeugt aus Auftrag 42 und Linos Entscheidungen im Gespräch zu 47. "
             "`entwurf/alt-neu.md` bleibt als unveränderte Quelle bestehen. "
             "Maßgebliche Migrationsdaten: `migration-klassen.json`.", "",
             "| Alt-ID | Urteil in 42 | Urteil für 47/49 | Ziele | Begründung der Änderung |",
             "|---|---|---|---|---|"]
    for row in design["altklassen"]:
        key = row["id"]
        decision = row["entscheidung"]
        reason = "Urteil aus 42 unverändert."
        if key in RETAINED_ID_SPLITS:
            decision = "aufgeteilt, Haupterbe behält die id"
            reason = "Lino: alte Reichweite aufspreizen; Beschreibung eng nach 42; Symbole einzeln neu zuordnen."
        elif key in MIGRATION_ADDITIONS:
            reason = "Lino: fehlendes Ziel der alten Reichweite ergänzen: " + ", ".join(MIGRATION_ADDITIONS[key]) + "."
        elif key in NOTATION:
            reason = "Als Thema entfallen; auf der vorgesehenen Notationsachse mit art=notation auffindbar."
        elif row["achse"] == "stufe":
            reason = "Stufenklasse und jede Stufenzuordnung zeichengleich; ausdrückliche Identitätsabbildung."
        targets = ", ".join(f"`{target}`" for target in mapping[key])
        lines.append(f"| `{key}` | {row['entscheidung']} | {decision} | {targets} | {reason} |")
    return ("\n".join(lines) + "\n").encode()


def products():
    old_classes = load("klassen.json")
    raw = (ROOT / "symbole.json").read_bytes()
    old_symbols = json.loads(raw)["symbole"]
    design = load("entwurf/themenklassen.json")
    mapping = migration_targets(design)
    classes = make_classes(old_classes, design)
    selected, audit = assignments(old_symbols, mapping)
    symbols_raw = make_symbols(raw, old_symbols, selected)
    symbols = json.loads(symbols_raw)["symbole"]
    class_ids = {row["id"] for row in classes["klassen"]}
    if any(set(row["class_ids"]) - class_ids for row in symbols):
        raise ValueError("Unknown target class")
    return {
        "klassen-v2.json": encode(classes),
        "symbole-v2.json": symbols_raw,
        "migration-klassen.json": encode(mapping),
        "alt-neu-v2.md": migration_protocol(design, mapping),
        "assignment-audit-v2.json": encode({
            "splits": audit,
            "additional_assignments": {
                key: [{"target": target, "reason": reason} for target, reason in rows]
                for key, rows in EXTRA_TOPICS.items()
            },
        }),
        "explanation-order-v2.json": encode(make_order(design, symbols)),
    }


def main():
    generated = products()
    for name, content in generated.items():
        (ROOT / name).write_bytes(content)
        print(f"Wrote {name}")


if __name__ == "__main__":
    main()
