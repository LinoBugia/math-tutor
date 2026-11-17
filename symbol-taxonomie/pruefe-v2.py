#!/usr/bin/env python3
"""Validate order 47, recompute its figures, and fail loudly on any violation.

Run with -B to avoid bytecode files. --report prints the German data section
for BERICHT-47.md; --json prints the computed evidence. Normal operation is
read-only. No host import, database, browser, network or provider is used.
"""

import argparse
import collections
import hashlib
import json
import re
import sys

from jsonschema import Draft202012Validator

from build_v2 import CLASS_ARRAY, ROOT, migration_targets, products
from v2_decisions import NOTATION, RETAINED_ID_SPLITS, SAMPLE_IDS, SPLITS

START = "<!-- BEGIN COMPUTED ORDER-47 EVIDENCE -->"
END = "<!-- END COMPUTED ORDER-47 EVIDENCE -->"

# These are editorial explanations for a named exception list, not symbol texts.
NOTATION_REASONS = {
    "ungleich": "Allgemeine Ungleichheitsrelation; der Altbestand weist ihr kein Thema zu.",
    "kleiner": "Allgemeine Ordnungsrelation; der Altbestand weist ihr kein Thema zu.",
    "groesser": "Allgemeine Ordnungsrelation; der Altbestand weist ihr kein Thema zu.",
    "klammer-eckig": "Intervallschreibweise über Themen hinweg; bisher nur Struktur und Vergleich.",
    "text-in-formel": "Textsatz innerhalb einer Formel, ohne mathematischen Gegenstand.",
    "abstand-quad": "Typografischer Abstand zwischen Formelteilen.",
    "abstand-doppelquad": "Typografischer Abstand zwischen Formelteilen.",
    "tilde-breit": "Breiter Akzent; sein mathematischer Gegenstand entsteht erst im Kontext.",
    "dach-breit": "Breiter Akzent; sein mathematischer Gegenstand entsteht erst im Kontext.",
    "akut-akzent": "Unterscheidungsakzent ohne festes mathematisches Thema.",
    "gravis-akzent": "Unterscheidungsakzent ohne festes mathematisches Thema.",
    "breve-akzent": "Unterscheidungsakzent ohne festes mathematisches Thema.",
    "haken-akzent": "Kontextabhängige Markierung; keine Fachzuordnung im Altbestand.",
    "unterstrich": "Unterstreichung ohne festgelegten mathematischen Gegenstand.",
}


class CheckError(Exception):
    """A failed delivery assurance, with an actionable message."""


def require(condition, code, message):
    if not condition:
        raise CheckError(f"{code}: {message}")


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, "JSON", f"Duplicate key: {key}")
        result[key] = value
    return result


def read(name):
    return json.loads((ROOT / name).read_bytes(), object_pairs_hook=unique_object)


def raw_records(name):
    """Extract top-level inventory records including their original formatting."""
    blocks = re.findall(rb"^    \{\n.*?^    \}", (ROOT / name).read_bytes(), re.M | re.S)
    return {json.loads(block)["id"]: block for block in blocks}


def schema_check(data, name, schema_name):
    schema = read(schema_name)
    Draft202012Validator.check_schema(schema)
    errors = list(Draft202012Validator(schema).iter_errors(data))
    if errors:
        error = errors[0]
        location = "/".join(map(str, error.absolute_path))
        raise CheckError(f"SCHEMA: {name}/{location}: {error.message}")


def verify_originals():
    lines = (ROOT / "verification-47/original.sha256").read_text().splitlines()
    paths = set()
    for line in lines:
        digest, name = line.split("  ", 1)
        path = ROOT / name
        require(path.is_file(), "K9", f"Original file missing: {name}")
        require(hashlib.sha256(path.read_bytes()).hexdigest() == digest,
                "K9", f"Original file changed: {name}")
        paths.add(name)
    protected = {"klassen.json", "symbole.json"}
    for folder in ("recherche", "entwurf"):
        protected.update(str(p.relative_to(ROOT)) for p in (ROOT / folder).rglob("*") if p.is_file())
    require(protected <= paths, "K9", "A protected file is missing from the original checksum manifest")
    # Verify the independent architect's anchors, not just our own manifest.
    anchors = re.findall(r"(?m)^([a-f0-9]{64})  (.+)$",
                         (ROOT / "recherche/PRUEFUNG-2026-09-21.md").read_text())
    require(len(anchors) == 7, "K9", "Expected seven architect checksum anchors")
    for digest, name in anchors:
        require(hashlib.sha256((ROOT / name).read_bytes()).hexdigest() == digest,
                "K9", f"Architect checksum mismatch: {name}")
    return len(lines)


def validate(check_report=True):
    original_count = verify_originals()
    old_classes = read("klassen.json")
    old_symbols = read("symbole.json")["symbole"]
    new_classes = read("klassen-v2.json")
    symbol_document = read("symbole-v2.json")
    symbols = symbol_document["symbole"]
    mapping = read("migration-klassen.json")
    design = read("entwurf/themenklassen.json")
    old_by_id = {s["id"]: s for s in old_symbols}
    class_by_id = {c["id"]: c for c in new_classes["klassen"]}
    stage_ids = {c["id"] for c in old_classes["klassen"] if c["axis"] == "stufe"}
    topic_ids = {t["id"] for t in design["themenklassen"]}
    superclass_ids = {c["id"] for c in design["oberklassen"]}
    notation_ids = set(NOTATION.values())
    retired_ids = {c["id"] for c in design["altklassen"] if c["entscheidung"] != "bleibt"}
    retained_ids = {c["id"] for c in design["altklassen"] if c["entscheidung"] == "bleibt"}
    require(len(old_by_id) == 320 and len(old_classes["klassen"]) == 34,
            "BASE", "Unexpected baseline inventory")
    require([s["id"] for s in symbols] == [s["id"] for s in old_symbols],
            "K3", "Symbol IDs, count or order changed")
    require(retained_ids <= set(class_by_id), "K4b", f"Retained IDs changed or missing: {sorted(retained_ids-set(class_by_id))}")
    for symbol in symbols:
        identifier = symbol["id"]
        old = old_by_id[identifier]
        classes = symbol["class_ids"]
        require(isinstance(classes, list) and bool(classes), "K1", f"Symbol '{identifier}' has no classes")
        require(all(isinstance(key, str) for key in classes), "K4", f"Invalid class ID on '{identifier}'")
        require(len(classes) == len(set(classes)), "K4", f"Duplicate class ID on '{identifier}'")
        before = [key for key in old["class_ids"] if key in stage_ids]
        after = [key for key in classes if key in stage_ids]
        require(before == after, "K2", f"Stage assignment changed for '{identifier}': {before} -> {after}")
        for field in set(old) | set(symbol):
            if field != "class_ids":
                require(field in old and field in symbol and old[field] == symbol[field],
                        "K3", f"Protected field changed for '{identifier}': {field}")
        require(not set(classes) & retired_ids, "K4a", f"Retired class ID on '{identifier}': {sorted(set(classes)&retired_ids)}")
        require(set(classes) <= set(class_by_id), "K4", f"Unknown class ID on '{identifier}'")
        require(not set(classes) & superclass_ids, "HIERARCHY", f"Superclass directly assigned to '{identifier}'")
        require(bool(set(classes) & (topic_ids | notation_ids)), "K1", f"Symbol '{identifier}' has no topic or notation home")
    original_raw = (ROOT / "symbole.json").read_bytes()
    new_raw = (ROOT / "symbole-v2.json").read_bytes()
    mask = lambda data: CLASS_ARRAY.sub(lambda match: match[1] + b"[]", data)
    require(mask(original_raw) == mask(new_raw), "K3.BYTES", "Bytes outside class_ids changed (including metadata or formatting)")
    expected_mapping = migration_targets(design)
    missing = sorted(set(expected_mapping) - set(mapping))
    require(not missing, "K4c", f"Old class IDs without migration: {missing}")
    require(set(mapping) == set(expected_mapping), "K4c", "Unexpected migration source ID")
    for key, targets in mapping.items():
        require(targets == expected_mapping[key], "K4c", f"Wrong migration targets for '{key}'")
        require(bool(targets) and len(targets) == len(set(targets)), "K4c", f"Empty or duplicate targets for '{key}'")
        require(set(targets) <= topic_ids | notation_ids | stage_ids, "K4c", f"Invalid migration target for '{key}'")
    require(set(class_by_id) == topic_ids | superclass_ids | notation_ids | stage_ids,
            "HIERARCHY", "Classes do not exactly match design + notation + unchanged stages")
    require(len(class_by_id) == len(new_classes["klassen"]), "HIERARCHY", "Duplicate class IDs")
    old_raw_classes = raw_records("klassen.json")
    new_raw_classes = raw_records("klassen-v2.json")
    for key in stage_ids:
        require(old_raw_classes[key] == new_raw_classes[key], "K2.BYTES", f"Stage class bytes changed: {key}")
    for topic in design["themenklassen"]:
        row = class_by_id[topic["id"]]
        require(row["parent_id"] == topic["oberklasse"] and row["art"] == "fach",
                "HIERARCHY", f"Wrong parent or kind: {topic['id']}")
        require(row["label"] == topic["label"] and row["description"] == topic["beschreibung"],
                "DESIGN", f"Approved topic text changed: {topic['id']}")
    for parent in design["oberklassen"]:
        row = class_by_id[parent["id"]]
        require(row["parent_id"] is None and row["art"] == "fach", "HIERARCHY", f"Invalid superclass: {parent['id']}")
        require(row["label"] == parent["label"] and row["description"] == parent["beschreibung"],
                "DESIGN", f"Approved superclass text changed: {parent['id']}")
    schema_check(new_classes, "klassen-v2.json", "schema/klassen-v2.schema.json")
    schema_check(symbol_document, "symbole-v2.json", "schema/symbole.schema.json")
    require(1 <= len(notation_ids) <= 6, "NOTATION", "Notation requires more than six groups")
    require(new_classes["fallback_locale"] == symbol_document["fallback_locale"], "LOCALE", "Inconsistent fallback locale")
    fallback = new_classes["fallback_locale"]
    for row in new_classes["klassen"]:
        require(row["name"] == row["id"], "HIERARCHY", f"Class name and ID differ: {row['id']}")
        for field in ("label", "description"):
            require(bool(row[field].get(fallback, "").strip()), "LOCALE", f"Missing fallback text: {row['id']}.{field}")
    # All numeric and semantic-source consistency checks also run independently
    # of the exact generated-byte check below.
    counts = collections.Counter(key for symbol in symbols for key in symbol["class_ids"])
    old_counts = collections.Counter(key for symbol in old_symbols for key in symbol["class_ids"])
    by_id = {s["id"]: s for s in symbols}
    notation_only = []
    for symbol in symbols:
        if not topic_ids & set(symbol["class_ids"]):
            reason = NOTATION_REASONS.get(symbol["id"])
            if symbol["id"] == "kappa-gross":
                reason = "Griechischer Buchstabe und Schriftzeichen; der Altbestand benennt kein Fachthema."
            elif "notation-greek-letters" in symbol["class_ids"] and not reason:
                reason = "Griechischer Buchstabe ohne bisherige Fachzuordnung; der Buchstabe allein legt kein Thema fest."
            require(bool(reason), "K1", f"Missing notation-only reason: {symbol['id']}")
            notation_only.append({"symbol_id": symbol["id"], "reason": reason})
    topics = [{"id": t["id"], "label": t["label"]["de"],
               "symbols": counts[t["id"]], "evidence": t["belege"]["gesamt"]}
              for t in design["themenklassen"]]
    # Recount evidence from the assignment rows, not the cached count alone.
    evidence = collections.Counter(row["themenklasse"] for row in read("entwurf/zuordnung.json"))
    for topic in topics:
        require(topic["evidence"] == evidence[topic["id"]], "EVIDENCE", f"Wrong evidence count: {topic['id']}")
    splits = []
    original_splits = [row for row in design["altklassen"] if row["entscheidung"] == "aufgeteilt"]
    for source in [row["id"] for row in original_splits] + list(RETAINED_ID_SPLITS):
        members = [s["id"] for s in old_symbols if source in s["class_ids"]]
        targets = mapping[source]
        target_members = {target: [key for key in members if target in by_id[key]["class_ids"]] for target in targets}
        all_targets = [key for key in members if set(targets) <= set(by_id[key]["class_ids"])]
        original_targets = next((r["ziel"] for r in original_splits if r["id"] == source), targets)
        original_all = [key for key in members if set(original_targets) <= set(by_id[key]["class_ids"])]
        uncovered = [key for key in members if not set(targets) & set(by_id[key]["class_ids"])]
        require(not uncovered, "SCOPE", f"Old scope has no migration home: {source}: {uncovered}")
        splits.append({"source": source, "members": len(members), "targets": target_members,
                       "all_targets": all_targets, "original_all_targets": original_all,
                       "retains_id": source in RETAINED_ID_SPLITS, "uncovered": uncovered})
    queue = read("explanation-order-v2.json")["symbols"]
    require(len(queue) == len(symbols) and {r["symbol_id"] for r in queue} == set(by_id),
            "ORDER48", "Explanation queue must cover every symbol exactly once")
    require([row["rank"] for row in queue] == list(range(1, len(symbols) + 1)), "ORDER48", "Queue ranks are not consecutive")
    scores = [row["evidence_count"] for row in queue]
    require(scores == sorted(scores, reverse=True), "ORDER48", "Queue is not ordered by evidence count")
    for row in queue:
        symbol = by_id[row["symbol_id"]]
        eligible = [t for t in topics if t["id"] in symbol["class_ids"]]
        require(row["evidence_count"] == max((t["evidence"] for t in eligible), default=0),
                "ORDER48", f"Wrong priority for {symbol['id']}")
        require((row["priority_topic"] in symbol["class_ids"]) if eligible else row["priority_topic"] is None,
                "ORDER48", f"Invalid priority topic for {symbol['id']}")
    for name, content in products().items():
        require((ROOT / name).read_bytes() == content, "BUILD", f"Delivery differs from curated source decisions: {name}")
    summary = {
        "classes": len(class_by_id), "superclasses": len(superclass_ids), "topics": len(topic_ids),
        "notation_groups": {key: counts[key] for key in NOTATION.values()},
        "stages": {c["id"]: counts[c["id"]] for c in old_classes["klassen"] if c["axis"] == "stufe"},
        "symbols": len(symbols), "with_topic": len(symbols) - len(notation_only),
        "notation_only": notation_only, "topic_distribution": sorted(topics, key=lambda t: -t["symbols"]),
        "empty_topics": sorted((t for t in topics if not t["symbols"]), key=lambda t: -t["evidence"]),
        "priority_topics": sorted(topics, key=lambda t: -t["evidence"]),
        "splits": splits, "retained_ids": sorted(retained_ids), "retired_ids": sorted(retired_ids),
        "identity_migrations": [key for key, targets in mapping.items() if targets == [key]],
        "mapping_count": len(mapping), "assignments": sum(counts.values()),
        "topic_assignment_counts": dict(sorted(collections.Counter(len(topic_ids & set(s["class_ids"])) for s in symbols).items())),
        "original_file_count": original_count, "split_symbol_decisions": sum(len(rows) for rows in SPLITS.values()),
        "samples": [{"id": key, "label": old_by_id[key]["label"]["de"],
                     "old": old_by_id[key]["class_ids"], "new": by_id[key]["class_ids"]} for key in SAMPLE_IDS],
        "queue": queue,
        "comparison": [{"old_id": key, "old_count": old_counts[key],
                        "targets": {target: counts[target] for target in mapping[key]}}
                       for key in ("prozent-und-einheiten", "bruchrechnung", "potenzen-und-wurzeln",
                                   "mengenlehre", "matrizen-und-determinanten")],
    }
    if check_report:
        path = ROOT / "BERICHT-47.md"
        require(path.is_file(), "REPORT", "BERICHT-47.md is missing")
        text = path.read_text()
        require(START in text and END in text, "REPORT", "Computed report section missing")
        actual = text.split(START, 1)[1].split(END, 1)[0].strip()
        expected = render_report(summary).split(START, 1)[1].split(END, 1)[0].strip()
        require(actual == expected, "REPORT", "Report figures or tables differ from the delivery")
    return summary


def ids(values):
    return ", ".join(f"`{value}`" for value in values) or "—"


def render_report(data):
    lines = [START, "## Nachgerechnete Ergebnisse", "",
             f"**{data['symbols']} Symbole: {data['with_topic']} mit Themenklasse, "
             f"{len(data['notation_only'])} nur Notation.** "
             f"{data['classes']} Klassen: {data['superclasses']} Oberklassen, {data['topics']} Themenklassen, "
             f"{len(data['notation_groups'])} Notationsgruppen und {len(data['stages'])} unveränderte Stufen. "
             f"{data['assignments']} Zuordnungen insgesamt; "
             f"{data['split_symbol_decisions']} einzeln begründete Entscheidungen in den Aufteilungen.", "",
             f"Migration: {data['mapping_count']} Alt-IDs vollständig; {len(data['retired_ids'])} abgelöste IDs "
             f"in keiner Symbolzuordnung; {len(data['retained_ids'])} IDs zeichengleich erhalten. "
             f"Davon {len(data['identity_migrations'])} echte Identitätsabbildungen und "
             f"{len(RETAINED_ID_SPLITS)} Aufspreizungen mit erhaltener Haupt-ID.", "",
             "### Aufteilungen — zuerst der Befund ‚in alle Teile‘", "",
             "Die Mengen werden aus den **fertigen Symbolzuordnungen** gezählt. Ein Symbol wird je Ziel einmal gezählt; "
             "Mehrfachzuordnungen machen Zielspaltensummen größer als die Ausgangsmenge. „Alle 42“ zählt gegen die "
             "ursprünglichen Nachfolger aus 42, „alle endgültig“ gegen die freigegebene erweiterte Migrationsmenge. "
             "So verschwindet eine vollständige Mehrfachzuordnung nicht hinter einer zusätzlichen Nachfolgerin.", "",
             "| Altklasse | alle endgültig | alle 42 | Symbole vorher | Verteilung auf Ziele |",
             "|---|---:|---:|---:|---|"]
    for split in data["splits"]:
        if not split["retains_id"]:
            distribution = "; ".join(f"`{key}`: {len(members)}" for key, members in split["targets"].items())
            lines.append(f"| `{split['source']}` | {len(split['all_targets'])} | {len(split['original_all_targets'])} | {split['members']} | {distribution} |")
    lines += ["", "**Die konkreten vollständigen Mehrfachzuordnungen:**", ""]
    for split in data["splits"]:
        if not split["retains_id"] and split["original_all_targets"]:
            lines.append(f"- `{split['source']}` (ursprünglicher Schnitt): {ids(split['original_all_targets'])}.")
    lines += ["", "### Die fünf Aufspreizungen mit erhaltener Haupt-ID", "",
              "| Bisherige ID | Alte Symbole | Neuer Schnitt: Ziel und Anzahl | In allen Zielen | Ohne Ziel |",
              "|---|---:|---|---:|---:|"]
    for split in data["splits"]:
        if split["retains_id"]:
            distribution = "; ".join(f"`{key}`: {len(members)}" for key, members in split["targets"].items())
            lines.append(f"| `{split['source']}` | {split['members']} | {distribution} | {len(split['all_targets'])} | {len(split['uncovered'])} |")
    lines += ["", "Echte Identitätszeilen: " + ids(data["identity_migrations"]) + ".", "",
              "### Leere Themenklassen — Arbeitsliste für später", "",
              "| Themenklasse | Belegzeilen aus 42 | Symbole |", "|---|---:|---:|"]
    for topic in data["empty_topics"]:
        lines.append(f"| `{topic['id']}` | {topic['evidence']} | {topic['symbols']} |")
    lines += ["", "### Verteilung nach Symbolzahl, absteigend", "",
              "| Themenklasse | Symbole | Belegzeilen |", "|---|---:|---:|"]
    for topic in data["topic_distribution"]:
        lines.append(f"| `{topic['id']}` | {topic['symbols']} | {topic['evidence']} |")
    lines += ["", "**Vergleich mit dem bisherigen Ungleichgewicht:**", "",
              "| Alte Klasse | Bisherige Symbole | Heutige Nachfolger: Symbole im gesamten V2-Bestand |",
              "|---|---:|---|"]
    for row in data["comparison"]:
        targets = "; ".join(f"`{key}`: {count}" for key, count in row["targets"].items())
        lines.append(f"| `{row['old_id']}` | {row['old_count']} | {targets} |")
    lines += ["", "### Notationsgruppen und unveränderte Stufen", "",
              "| Klasse | Symbole |", "|---|---:|"]
    for key, count in (data["notation_groups"] | data["stages"]).items():
        lines.append(f"| `{key}` | {count} |")
    lines += ["", "### Nur Notation — vollständige benannte Ausnahmenliste", "",
              "„Nur“ bezieht sich auf den Gegenstand: Die unveränderte Stufenklasse ist zusätzlich vorhanden.", "",
              "| Symbol-ID | Grund |", "|---|---|"]
    for row in data["notation_only"]:
        lines.append(f"| `{row['symbol_id']}` | {row['reason']} |")
    lines += ["", "### Reihenfolge für Auftrag 48", "",
              "Die vollständige, durchnummerierte Schreibwarteschlange steht in `explanation-order-v2.json`: "
              "jedes Symbol genau einmal, bei seiner am stärksten belegten Themenklasse. "
              "Bei gleicher Belegzahl gilt die Reihenfolge der Klassen aus 42; innerhalb einer Klasse die "
              "bestehende Symbolreihenfolge. Nur-Notation folgt zuletzt. Es wird weder alphabetisch "
              "priorisiert noch werden Belege über mehrere Klassen eines Symbols aufsummiert. "
              "Die Belegzahl misst Indexzeilen unterschiedlicher Granularität, keine beobachtete Aufgabenhäufigkeit.", "",
              "| Reihenfolge | Themenklasse | Belegzeilen | Symbole im Thema | Erst hier zu schreiben | Positionen in der Warteschlange |",
              "|---:|---|---:|---:|---:|---|"]
    for rank, topic in enumerate(data["priority_topics"], 1):
        selected = [r for r in data["queue"] if r["priority_topic"] == topic["id"]]
        positions = f"{selected[0]['rank']}–{selected[-1]['rank']}" if selected else "—"
        lines.append(f"| {rank} | `{topic['id']}` | {topic['evidence']} | {topic['symbols']} | {len(selected)} | {positions} |")
    for key in data["notation_groups"]:
        selected = [r for r in data["queue"] if r.get("notation_class") == key]
        positions = f"{selected[0]['rank']}–{selected[-1]['rank']}" if selected else "—"
        lines.append(f"| danach | `{key}` (nur Notation) | 0 | {data['notation_groups'][key]} | {len(selected)} | {positions} |")
    lines += ["", "### Stichprobe für Lino: Zuordnungen abnehmen", "",
              "Die Stufen sind absichtlich mit abgedruckt. Die fachliche Zustimmung ist noch offen.", "",
              "| Symbol-ID · Bezeichnung | Alte Zuordnung | Neue Zuordnung |", "|---|---|---|"]
    for sample in data["samples"]:
        lines.append(f"| `{sample['id']}` · {sample['label']} | {ids(sample['old'])} | {ids(sample['new'])} |")
    lines += ["", f"Prüfsummenwache: {data['original_file_count']} ursprüngliche Dateien unverändert, "
              "einschließlich aller Dateien in `recherche/` und `entwurf/`.", END]
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", action="store_true", help="Print the computed German report section")
    parser.add_argument("--json", action="store_true", help="Print all recomputed evidence as JSON")
    args = parser.parse_args()
    try:
        result = validate(check_report=not args.report)
    except (CheckError, OSError, ValueError, KeyError, TypeError) as error:
        print(f"FAIL {error}", file=sys.stderr)
        return 1
    if args.report:
        print(render_report(result), end="")
    elif args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(f"PASS: {result['classes']} classes, {result['symbols']} symbols; "
              f"{result['with_topic']} with topics, {len(result['notation_only'])} notation-only; "
              f"{len(result['empty_topics'])} empty topics; {result['mapping_count']} migrations; "
              f"{result['split_symbol_decisions']} split decisions; all assurances hold.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
