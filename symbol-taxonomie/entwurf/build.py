#!/usr/bin/env python3
"""Build the three data files of order 42 from the research indices.

    python3 build.py

Reads `../recherche/index-*.json` (read only, never written), applies
`mapping.py` and writes `themenklassen.json`, `zuordnung.json` and
`ausschluss.json` next to this script.

The script refuses to write anything if a single source line is neither
assigned nor excluded, or if a class id, a superclass id or an exclusion
reason is unknown.  A silent gap would be exactly the kind of defect the
verification in `pruefe.py` is built to catch, so it must not be producible
here in the first place.
"""

import collections
import json
import pathlib
import sys

import classes
import mapping

HERE = pathlib.Path(__file__).resolve().parent
RESEARCH = HERE.parent / "recherche"

# The three indices, in the order in which order 42 counts them.
INDEX_FILES = {
    "A": ("index-schule.json", "Schule"),
    "B": ("index-universitaet-mathematik.json", "Universitätsmathematik"),
    "C": ("index-ingenieurmathematik.json", "Ingenieurmathematik"),
}


def load_indices():
    """Return {index_key: [entry, ...]} read from the research folder."""
    out = {}
    for key, (filename, _) in INDEX_FILES.items():
        path = RESEARCH / filename
        with path.open(encoding="utf-8") as handle:
            out[key] = json.load(handle)
    return out


def decide(index_key, entry):
    """Return ("zuordnung", class_id) or ("ausschluss", reason) for one line.

    Raises KeyError if the line is covered by neither table.  Index A is keyed
    by label, B and C by entry id; `OVERRIDE_BY_ID` wins over the label in
    index A.
    """
    entry_id = entry["id"]
    if entry_id in mapping.OVERRIDE_BY_ID:
        return "zuordnung", mapping.OVERRIDE_BY_ID[entry_id]
    if index_key == "A":
        label = entry["label"]["de"]
        if label in mapping.LABEL_TO_EXCLUSION:
            return "ausschluss", mapping.LABEL_TO_EXCLUSION[label]
        if label in mapping.LABEL_TO_CLASS:
            return "zuordnung", mapping.LABEL_TO_CLASS[label]
        raise KeyError(f"index A: no decision for label {label!r} (id {entry_id})")
    if entry_id in mapping.ID_TO_EXCLUSION:
        return "ausschluss", mapping.ID_TO_EXCLUSION[entry_id]
    if entry_id in mapping.ID_TO_CLASS:
        return "zuordnung", mapping.ID_TO_CLASS[entry_id]
    raise KeyError(f"index {index_key}: no decision for id {entry_id!r}")


def main():
    known_super = {o["id"] for o in classes.OBERKLASSEN}
    known_class = {t["id"] for t in classes.THEMENKLASSEN}

    # The class system has to be sound before it is applied to any line.
    for topic in classes.THEMENKLASSEN:
        if topic["oberklasse"] not in known_super:
            sys.exit(f"unknown superclass {topic['oberklasse']!r} in {topic['id']!r}")
    for sup in classes.OBERKLASSEN:
        if sup["kern"] not in known_class:
            sys.exit(f"unknown kern {sup['kern']!r} in superclass {sup['id']!r}")
    if len(known_class) != len(classes.THEMENKLASSEN):
        sys.exit("duplicate topic class id")
    if len(known_super) != len(classes.OBERKLASSEN):
        sys.exit("duplicate superclass id")

    indices = load_indices()
    assignments, exclusions = [], []
    for index_key, entries in indices.items():
        for entry in entries:
            kind, value = decide(index_key, entry)
            source = entry["quellen"][0]
            row = {
                "id": entry["id"],
                "index": index_key,
                "label_de": entry["label"]["de"],
                "quelle": source["quelle"],
                "kennung": source["kennung"],
            }
            if kind == "zuordnung":
                if value not in known_class:
                    sys.exit(f"unknown topic class {value!r} for {entry['id']!r}")
                row["themenklasse"] = value
                assignments.append(row)
            else:
                if value not in mapping.AUSSCHLUSSGRUENDE:
                    sys.exit(f"unknown exclusion reason {value!r} for {entry['id']!r}")
                row["grund"] = value
                exclusions.append(row)

    # Evidence per class, straight from the assignments above.  A class that
    # collects nothing here does not exist (order 42 §6.1.3) and the build
    # stops, because writing it out would create a class without evidence.
    topics = []
    for topic in classes.THEMENKLASSEN:
        rows = [r for r in assignments if r["themenklasse"] == topic["id"]]
        if not rows:
            sys.exit(f"topic class without evidence: {topic['id']!r}")
        counts = {key: sum(1 for r in rows if r["index"] == key) for key in INDEX_FILES}
        counts["gesamt"] = len(rows)
        by_id = {}
        for entries in indices.values():
            for entry in entries:
                by_id[entry["id"]] = entry
        levels = sorted({by_id[r["id"]]["stufe"] for r in rows})
        topics.append(
            {
                "id": topic["id"],
                "label": topic["label"],
                "beschreibung": topic["beschreibung"],
                "oberklasse": topic["oberklasse"],
                "belege": counts,
                "stufen": levels,
                "schwach_belegt": len(rows) == 1,
            }
        )

    supers = []
    for sup in classes.OBERKLASSEN:
        members = [t for t in topics if t["oberklasse"] == sup["id"]]
        counts = {
            key: sum(t["belege"][key] for t in members) for key in INDEX_FILES
        }
        counts["gesamt"] = sum(t["belege"]["gesamt"] for t in members)
        supers.append(
            {
                "id": sup["id"],
                "label": sup["label"],
                "beschreibung": sup["beschreibung"],
                "kern": sup["kern"],
                "themenklassen": [t["id"] for t in members],
                "belege": counts,
            }
        )

    # The old-to-new table is validated here so that `alt-neu.md` can be the
    # readable form of checked data instead of unchecked prose.
    legacy_path = HERE.parent / "klassen.json"
    with legacy_path.open(encoding="utf-8") as handle:
        legacy = json.load(handle)["klassen"]
    axis_of = {c["id"]: c["axis"] for c in legacy}
    decided = [d["id"] for d in classes.ALT_NEU]
    if sorted(decided) != sorted(axis_of):
        sys.exit("ALT_NEU does not cover exactly the 34 classes of klassen.json")
    if len(set(decided)) != len(decided):
        sys.exit("ALT_NEU decides a class twice")
    targets_seen = collections.Counter()
    for entry in classes.ALT_NEU:
        if entry["entscheidung"] not in classes.ENTSCHEIDUNGEN:
            sys.exit(f"unknown decision {entry['entscheidung']!r} for {entry['id']!r}")
        for target in entry["ziel"]:
            if target not in known_class:
                sys.exit(f"{entry['id']!r} points at unknown class {target!r}")
            targets_seen[target] += 1
    for entry in classes.ALT_NEU:
        kind, targets = entry["entscheidung"], entry["ziel"]
        if kind == "entfaellt" or axis_of[entry["id"]] != "fach":
            if targets:
                sys.exit(f"{entry['id']!r}: decision {kind!r} must name no successor")
        elif kind == "bleibt" and targets != [entry["id"]]:
            sys.exit(f"{entry['id']!r}: 'bleibt' must name itself as successor")
        elif kind == "umbenannt" and (len(targets) != 1 or targets[0] == entry["id"]):
            sys.exit(f"{entry['id']!r}: 'umbenannt' needs exactly one other successor")
        elif kind == "aufgeteilt" and len(targets) < 2:
            sys.exit(f"{entry['id']!r}: 'aufgeteilt' needs at least two successors")
        elif kind == "verschmolzen" and (
            len(targets) != 1 or targets_seen[targets[0]] < 2
        ):
            sys.exit(
                f"{entry['id']!r}: 'verschmolzen' needs one successor that another "
                "old class feeds as well"
            )

    document = {
        "version": "0.1.0-entwurf",
        "stand": "2026-09-21",
        "hinweis": (
            "Entwurf aus Auftrag 42. Abgeleitet aus symbol-taxonomie/recherche/ "
            "(1397 Kategoriezeilen). Ersetzt klassen.json nicht; klassen.json "
            "bleibt unveraendert, bis eine Uebernahme entschieden ist."
        ),
        "indizes": {key: name for key, (_, name) in INDEX_FILES.items()},
        "ausschlussgruende": mapping.AUSSCHLUSSGRUENDE,
        "oberklassen": supers,
        "themenklassen": topics,
        "altklassen": [
            {
                "id": e["id"],
                "achse": axis_of[e["id"]],
                "entscheidung": e["entscheidung"],
                "ziel": e["ziel"],
                "begruendung": e["begruendung"],
            }
            for e in classes.ALT_NEU
        ],
    }

    write(HERE / "themenklassen.json", document)
    write(HERE / "zuordnung.json", assignments)
    write(HERE / "ausschluss.json", exclusions)
    write_alt_neu(HERE / "alt-neu.md", document, topics)

    print(f"assigned : {len(assignments)}")
    print(f"excluded : {len(exclusions)}")
    print(f"total    : {len(assignments) + len(exclusions)}")
    print(f"classes  : {len(topics)} in {len(supers)} superclasses")


def write(path, payload):
    with path.open("w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)
        handle.write("\n")


# The readable form of the `altklassen` block.  It is generated so that it
# cannot drift away from the data `pruefe.py` checks (P13); the tree already
# handles symbole.json this way.
ALT_NEU_HEADER = """# Die 34 heutigen Klassen — was aus jeder wird

**Erzeugt** von `build.py` aus `classes.py`, nicht von Hand gepflegt.
Grundlage: `themenklassen.json`, Block `altklassen`. `pruefe.py` prueft die
Tabelle gegen `../klassen.json` (P13) und dass `../klassen.json` und
`../symbole.json` dabei unveraendert geblieben sind (P12).

**Dieser Entwurf aendert `../klassen.json` nicht.** Die Tabelle sagt, was bei
einer Uebernahme geschehen wuerde — die Entscheidung darueber trifft Lino.

Jede der 34 Klassen bekommt genau eine Entscheidung:

| Entscheidung | Bedeutung |
|---|---|
| `bleibt` | id und Gegenstand gelten unveraendert weiter |
| `umbenannt` | eine Nachfolgerin unter anderer id |
| `aufgeteilt` | mehrere Nachfolgerinnen |
| `verschmolzen` | eine Nachfolgerin, die eine zweite Altklasse ebenfalls speist |
| `entfaellt` | keine Nachfolgerin auf der Themenachse |

Die Spalte **Symbole** ist der heutige Bestand aus `../symbole.json`; sie steht
hier, weil sie zeigt, wo Notationsvorrat und Unterrichtsvorkommen am weitesten
auseinanderliegen.

"""


def write_alt_neu(path, document, topics):
    label_of = {t["id"]: t["label"]["de"] for t in topics}
    counts = collections.Counter(
        class_id
        for symbol in json.loads(
            (HERE.parent / "symbole.json").read_text(encoding="utf-8")
        )["symbole"]
        for class_id in symbol["class_ids"]
    )
    lines = [ALT_NEU_HEADER]
    for axis, title in (("fach", "Fachachse"), ("stufe", "Stufenachse")):
        rows = [r for r in document["altklassen"] if r["achse"] == axis]
        lines.append(f"## {title} — {len(rows)} Klassen\n")
        if axis == "stufe":
            lines.append(
                "Diese fuenf liegen nicht auf der Themenachse. Auftrag 42 haelt die "
                "Stufe als eigene Dimension fest und entscheidet **S-2 nicht**; der "
                "Entwurf liefert je Themenklasse nur die Stufenwerte, die in ihren "
                "Quellzeilen stehen.\n"
            )
        lines.append("| heutige id | Symbole | Entscheidung | Nachfolgerin(nen) | Warum |")
        lines.append("|---|---:|---|---|---|")
        for row in rows:
            successors = (
                ", ".join(f"`{t}` ({label_of[t]})" for t in row["ziel"]) or "—"
            )
            lines.append(
                f"| `{row['id']}` | {counts[row['id']]} | **{row['entscheidung']}** "
                f"| {successors} | {row['begruendung']} |"
            )
        lines.append("")
    used = {t for r in document["altklassen"] for t in r["ziel"]}
    fresh = sorted(t["id"] for t in topics if t["id"] not in used)
    lines.append(f"## Neue Klassen ohne Vorgaengerin — {len(fresh)}\n")
    lines.append(
        "Sie stehen fuer Gegenstaende, die in den Quellen vorkommen und im "
        "heutigen Bestand keine Klasse haben.\n"
    )
    lines.append("| id | Label | Belege |")
    lines.append("|---|---|---:|")
    by_id = {t["id"]: t for t in topics}
    for topic_id in fresh:
        topic = by_id[topic_id]
        lines.append(
            f"| `{topic_id}` | {topic['label']['de']} | {topic['belege']['gesamt']} |"
        )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
