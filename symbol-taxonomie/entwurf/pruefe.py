#!/usr/bin/env python3
"""Check the three data files of order 42 and recompute every reported figure.

    python3 pruefe.py            # report and checks
    python3 pruefe.py --stille   # checks only, no report

Exit code 0 only if every check holds.  Every figure printed here is computed
from `themenklassen.json`, `zuordnung.json`, `ausschluss.json` and the three
research indices; BERICHT-42.md quotes no figure that this run does not print.

The script reads the research indices but never writes them.  Check P10 holds
their SHA-256 against the values the architect recorded in
`../recherche/PRUEFUNG-2026-09-21.md`, so a violation cannot be made to
disappear by editing the evidence.
"""

import collections
import hashlib
import json
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
RESEARCH = HERE.parent / "recherche"

INDEX_FILES = {
    "A": "index-schule.json",
    "B": "index-universitaet-mathematik.json",
    "C": "index-ingenieurmathematik.json",
}

# From ../recherche/PRUEFUNG-2026-09-21.md, "Prüfsummen zum Prüfzeitpunkt".
INDEX_SHA256 = {
    "A": "117ad7846a1f66f8fe4c83aba9bf658c118febb7275681fe883b74be6f4061c0",
    "B": "9508a99a4451f0a101ec1d9fbf95c467631eeeab0f4c408ad7d0cd748433a98d",
    "C": "9962681e0c9400d921d7e9765281e915a4358ad6b5a643249666ee7db533f5ea",
}

# Same source.  Order 42 §7 forbids touching these two files; check P12 proves
# it rather than claiming it.
LIVE_SHA256 = {
    "klassen.json": "5f6488571cec7e110d506ab2b2b634c428aaef6f2668b84361634832ce79050c",
    "symbole.json": "90553bc6327fb3e2b2d7f98bfbef285feac9c8bfb628bd381d18719c308ed93a",
}

# Closed set of decisions in the old-to-new table (order 42 §5).
ENTSCHEIDUNGEN = ("bleibt", "umbenannt", "aufgeteilt", "verschmolzen", "entfaellt")

# Limits from order 42 §6.1.
SHARE_LIMIT_A = 0.15          # no topic class covers more than 15 % of index A
SHARE_LIMIT_BC = 1.0 / 3.0    # ... and not more than a third of index B or C
SUPERCLASS_MIN = 8
SUPERCLASS_MAX = 14
TOPICS_PER_SUPERCLASS_MIN = 2
EXCLUSION_STOP_SHARE = 0.25   # order 42 §8: more than a quarter excluded -> stop

# Labels quoted in BERICHT-42.md.  Their counts are printed below so that no
# figure in the report is unbacked.
QUOTED_LABELS = [
    "Anzeigeeinstellungen",
    "Daten und Zufall",
    "Gleichungen und Formeln",
    "Geometrische Figuren, Körper und Lagebeziehungen",
    "Prozentrechnung",
    "Gleichungen",
    "Methodenkompetenzen",
    "Modellieren",
    "Verwenden eines Taschenrechners",
    "Freies Projekt (optional)",
    "Statistik und Wahrscheinlichkeit",
    "Stochastik",
    "Analysis",
    "Geometrie",
    "Vektoren im IR2 und IR3, lineare Unabhängigkeit und lineare Gleichungssysteme",
    "Vektoren im zwei- und dreidimensionalen Anschauungsraum und lineare Gleichungssysteme",
]


class Checker:
    """Collects failures instead of stopping at the first one."""

    def __init__(self):
        self.failures = []

    def check(self, check_id, condition, message):
        if not condition:
            self.failures.append(f"{check_id}: {message}")
        return condition

    def report(self):
        if not self.failures:
            print("\nAlle Pruefungen bestanden.")
            return 0
        print("\nFEHLGESCHLAGEN:")
        for failure in self.failures:
            print(f"  {failure}")
        print(f"\n{len(self.failures)} Pruefung(en) fehlgeschlagen.")
        return 1


def sha256_of(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_json(path):
    with path.open(encoding="utf-8") as handle:
        return json.load(handle)


def sample_rows(rows, count):
    """Evenly spaced pick from rows sorted by id — reproducible, no seed.

    Positions are round(i * (n - 1) / (count - 1)) for i = 0 .. count - 1, so
    the first and the last row of the sorted list are always included and the
    rest lie at equal distance between them.
    """
    ordered = sorted(rows, key=lambda r: r["id"])
    n = len(ordered)
    if count >= n:
        return ordered
    positions = [round(i * (n - 1) / (count - 1)) for i in range(count)]
    return [ordered[p] for p in positions]


def main():
    quiet = "--stille" in sys.argv
    check = Checker()

    def say(*args):
        if not quiet:
            print(*args)

    # ---- load ------------------------------------------------------------
    indices = {}
    for key, filename in INDEX_FILES.items():
        path = RESEARCH / filename
        indices[key] = load_json(path)
        check.check(
            "P10",
            sha256_of(path) == INDEX_SHA256[key],
            f"Evidenzbasis veraendert: {filename} weicht von der Pruefsumme "
            "aus PRUEFUNG-2026-09-21.md ab",
        )

    document = load_json(HERE / "themenklassen.json")
    assignments = load_json(HERE / "zuordnung.json")
    exclusions = load_json(HERE / "ausschluss.json")

    topics = document["themenklassen"]
    supers = document["oberklassen"]
    reasons = document["ausschlussgruende"]

    index_sizes = {key: len(entries) for key, entries in indices.items()}
    total_lines = sum(index_sizes.values())

    by_id = {}
    for key, entries in indices.items():
        for entry in entries:
            by_id[entry["id"]] = (key, entry)

    # ---- P1  no line lost, no line counted twice -------------------------
    say("=" * 72)
    say("P1  Vollstaendigkeit und Dichtheit")
    say("=" * 72)
    assigned_ids = [r["id"] for r in assignments]
    excluded_ids = [r["id"] for r in exclusions]
    both = set(assigned_ids) & set(excluded_ids)
    all_covered = collections.Counter(assigned_ids + excluded_ids)
    missing = sorted(set(by_id) - set(all_covered))
    unknown = sorted(set(all_covered) - set(by_id))
    duplicated = sorted(i for i, c in all_covered.items() if c > 1)

    say(f"  Indexzeilen gesamt          : {total_lines}")
    for key in INDEX_FILES:
        say(f"    Index {key}                  : {index_sizes[key]}")
    say(f"  zuordnung.json              : {len(assignments)}")
    say(f"  ausschluss.json             : {len(exclusions)}")
    say(f"  Summe beider Dateien        : {len(assignments) + len(exclusions)}")
    say(f"  Schnittmenge                : {len(both)}")
    say(f"  Zeilen ohne Entscheidung    : {len(missing)}")
    say(f"  Zeilen ohne Indexherkunft   : {len(unknown)}")
    say(f"  mehrfach entschieden        : {len(duplicated)}")

    check.check(
        "P1.1",
        len(assignments) + len(exclusions) == total_lines,
        f"Summe {len(assignments) + len(exclusions)} != {total_lines} Indexzeilen",
    )
    check.check("P1.2", not both, f"Schnittmenge nicht leer: {sorted(both)[:5]}")
    check.check("P1.3", not missing, f"Zeilen ohne Entscheidung: {missing[:5]}")
    check.check("P1.4", not unknown, f"Zeilen ohne Indexherkunft: {unknown[:5]}")
    check.check("P1.5", not duplicated, f"mehrfach entschieden: {duplicated[:5]}")

    # ---- P11 the rows really are the research rows -----------------------
    wrong = []
    for row in assignments + exclusions:
        if row["id"] not in by_id:
            continue
        key, entry = by_id[row["id"]]
        if (
            row["index"] != key
            or row["label_de"] != entry["label"]["de"]
            or row["quelle"] != entry["quellen"][0]["quelle"]
            or row["kennung"] != entry["quellen"][0]["kennung"]
        ):
            wrong.append(row["id"])
    say(f"  Zeilen mit abweichendem Beleg: {len(wrong)}")
    check.check(
        "P11",
        not wrong,
        f"Zeile weicht vom Index ab (Index, Label, Quelle oder Kennung): {wrong[:5]}",
    )

    # ---- P9  stop rule on the exclusion share ----------------------------
    say("")
    say("=" * 72)
    say("P9  Ausschlussanteil je Index (Stop-Regel: mehr als ein Viertel)")
    say("=" * 72)
    excluded_per_index = collections.Counter(r["index"] for r in exclusions)
    assigned_per_index = collections.Counter(r["index"] for r in assignments)
    say(f"  {'Index':<6}{'gesamt':>8}{'zugeordnet':>12}{'ausgeschlossen':>16}{'Anteil':>9}")
    for key in INDEX_FILES:
        share = excluded_per_index[key] / index_sizes[key]
        say(
            f"  {key:<6}{index_sizes[key]:>8}{assigned_per_index[key]:>12}"
            f"{excluded_per_index[key]:>16}{share * 100:>8.1f}%"
        )
        check.check(
            "P9",
            share <= EXCLUSION_STOP_SHARE,
            f"Index {key}: {share * 100:.1f} % ausgeschlossen, mehr als ein Viertel",
        )
    say(
        f"  {'Summe':<6}{total_lines:>8}{len(assignments):>12}{len(exclusions):>16}"
        f"{len(exclusions) / total_lines * 100:>8.1f}%"
    )

    # ---- P6  closed list of exclusion reasons ----------------------------
    say("")
    say("=" * 72)
    say("P6  Ausschlussgruende (geschlossene Liste)")
    say("=" * 72)
    reason_counts = collections.Counter(r["grund"] for r in exclusions)
    for reason, count in reason_counts.most_common():
        say(f"  {count:>5}  {reason}")
        check.check(
            "P6",
            reason in reasons,
            f"Ausschlussgrund {reason!r} steht nicht in der geschlossenen Liste",
        )
    per_reason_index = collections.Counter(
        (r["grund"], r["index"]) for r in exclusions
    )
    say("  je Index:")
    for (reason, key), count in sorted(per_reason_index.items()):
        say(f"    {reason} / {key}: {count}")

    # ---- effect of the subject filter, per source ------------------------
    say("")
    say("=" * 72)
    say("Gegenstandsfilter je Quelle (Auftrag 42 §6.2.6)")
    say("=" * 72)
    per_source = collections.Counter(
        (row["quelle"], "aus") for row in exclusions
    ) + collections.Counter((row["quelle"], "zu") for row in assignments)
    sources = sorted({row["quelle"] for row in assignments + exclusions})
    say(f"  {'zu':>6}{'aus':>6}   Quelle")
    for source in sources:
        say(
            f"  {per_source[(source, 'zu')]:>6}{per_source[(source, 'aus')]:>6}   "
            f"{source[:60]}"
        )

    # ---- P4  superclasses -------------------------------------------------
    say("")
    say("=" * 72)
    say("P4  Oberklassen")
    say("=" * 72)
    topic_ids = {t["id"] for t in topics}
    super_ids = {s["id"] for s in supers}
    members = collections.defaultdict(list)
    for topic in topics:
        members[topic["oberklasse"]].append(topic["id"])

    say(f"  Oberklassen : {len(supers)}  (zulaessig {SUPERCLASS_MIN}..{SUPERCLASS_MAX})")
    say(f"  Themenklassen: {len(topics)}")
    check.check(
        "P4.1",
        SUPERCLASS_MIN <= len(supers) <= SUPERCLASS_MAX,
        f"{len(supers)} Oberklassen, zulaessig sind {SUPERCLASS_MIN} bis {SUPERCLASS_MAX}",
    )
    check.check("P4.5", len(topic_ids) == len(topics), "doppelte Themenklassen-id")
    check.check("P4.6", len(super_ids) == len(supers), "doppelte Oberklassen-id")
    for topic in topics:
        check.check(
            "P4.2",
            topic["oberklasse"] in super_ids,
            f"Themenklasse {topic['id']!r} zeigt auf unbekannte Oberklasse "
            f"{topic['oberklasse']!r}",
        )
    for sup in supers:
        own = sorted(members[sup["id"]])
        check.check(
            "P4.3",
            len(own) >= TOPICS_PER_SUPERCLASS_MIN,
            f"Oberklasse {sup['id']!r} hat {len(own)} Themenklasse(n), "
            f"mindestens {TOPICS_PER_SUPERCLASS_MIN} sind gefordert",
        )
        check.check(
            "P4.4",
            sorted(sup["themenklassen"]) == own,
            f"Oberklasse {sup['id']!r}: Mitgliederliste weicht vom Feld "
            "'oberklasse' der Themenklassen ab",
        )
        check.check(
            "P4.7",
            sup["kern"] in own,
            f"Oberklasse {sup['id']!r}: kern {sup['kern']!r} ist keine ihrer "
            "Themenklassen",
        )

    # ---- P5  evidence per superclass, per index --------------------------
    say("")
    say("=" * 72)
    say("P5  Belege je Oberklasse, je Index einzeln")
    say("=" * 72)
    counted = collections.Counter(
        (r["themenklasse"], r["index"]) for r in assignments
    )
    topic_by_id = {t["id"]: t for t in topics}
    say(f"  {'Oberklasse':<28}{'TK':>4}{'A':>7}{'B':>5}{'C':>4}{'ges':>6}   Indizes")
    for sup in supers:
        own = members[sup["id"]]
        totals = {key: sum(counted[(t, key)] for t in own) for key in INDEX_FILES}
        total = sum(totals.values())
        present = "".join(key for key in INDEX_FILES if totals[key] > 0)
        say(
            f"  {sup['id']:<28}{len(own):>4}{totals['A']:>7}{totals['B']:>5}"
            f"{totals['C']:>4}{total:>6}   {present}"
        )
        for key in INDEX_FILES:
            check.check(
                "P5.1",
                sup["belege"][key] == totals[key],
                f"Oberklasse {sup['id']!r}: belege[{key}]={sup['belege'][key]} "
                f"gezaehlt {totals[key]}",
            )
        check.check(
            "P5.2",
            sup["belege"]["gesamt"] == total,
            f"Oberklasse {sup['id']!r}: belege[gesamt]={sup['belege']['gesamt']} "
            f"gezaehlt {total}",
        )

    # ---- P2, P3, P7, P8  topic classes -----------------------------------
    say("")
    say("=" * 72)
    say("P2/P3/P7/P8  Themenklassen")
    say("=" * 72)
    say(
        f"  {'Themenklasse':<38}{'A':>5}{'%A':>7}{'B':>4}{'%B':>7}"
        f"{'C':>3}{'%C':>7}{'ges':>5} {'St':>3}"
    )
    weak = []
    for topic in sorted(topics, key=lambda t: -t["belege"]["gesamt"]):
        rows = [r for r in assignments if r["themenklasse"] == topic["id"]]
        totals = {key: counted[(topic["id"], key)] for key in INDEX_FILES}
        total = len(rows)
        shares = {key: totals[key] / index_sizes[key] for key in INDEX_FILES}
        levels = sorted({by_id[r["id"]][1]["stufe"] for r in rows if r["id"] in by_id})
        mark = " schwach" if topic["schwach_belegt"] else ""
        say(
            f"  {topic['id']:<38}{totals['A']:>5}{shares['A'] * 100:>6.1f}%"
            f"{totals['B']:>4}{shares['B'] * 100:>6.1f}%{totals['C']:>3}"
            f"{shares['C'] * 100:>6.1f}%{total:>5} {len(levels):>3}{mark}"
        )

        # P3 -- a class without evidence does not exist
        check.check(
            "P3.1",
            total >= 1,
            f"Themenklasse ohne Beleg: {topic['id']!r}",
        )
        check.check(
            "P3.2",
            topic["schwach_belegt"] == (total == 1),
            f"Themenklasse {topic['id']!r}: schwach_belegt="
            f"{topic['schwach_belegt']}, Belege={total}",
        )
        if topic["schwach_belegt"]:
            weak.append(topic["id"])

        # P2 -- no collecting basin
        check.check(
            "P2.1",
            shares["A"] <= SHARE_LIMIT_A,
            f"Themenklasse {topic['id']!r} deckt {shares['A'] * 100:.1f} % von "
            f"Index A ab, erlaubt sind {SHARE_LIMIT_A * 100:.0f} %",
        )
        for key in ("B", "C"):
            check.check(
                "P2.2",
                shares[key] <= SHARE_LIMIT_BC,
                f"Themenklasse {topic['id']!r} deckt {shares[key] * 100:.1f} % von "
                f"Index {key} ab, erlaubt ist ein Drittel",
            )

        # P8 -- the recorded counts are the counted ones
        for key in INDEX_FILES:
            check.check(
                "P8.1",
                topic["belege"][key] == totals[key],
                f"Themenklasse {topic['id']!r}: belege[{key}]="
                f"{topic['belege'][key]}, gezaehlt {totals[key]}",
            )
        check.check(
            "P8.2",
            topic["belege"]["gesamt"] == total,
            f"Themenklasse {topic['id']!r}: belege[gesamt]="
            f"{topic['belege']['gesamt']}, gezaehlt {total}",
        )

        # P7 -- the levels are read off the source lines, not estimated
        check.check(
            "P7",
            topic["stufen"] == levels,
            f"Themenklasse {topic['id']!r}: stufen weichen von den "
            f"Quellzeilen ab ({len(topic['stufen'])} statt {len(levels)})",
        )

    say("")
    say(f"  schwach belegte Themenklassen ({len(weak)}): {', '.join(sorted(weak)) or '-'}")
    largest = max(topics, key=lambda t: t["belege"]["A"])
    say(
        f"  groesste Klasse in A          : {largest['id']} mit "
        f"{largest['belege']['A']} Zeilen "
        f"({largest['belege']['A'] / index_sizes['A'] * 100:.1f} % von A, "
        f"{largest['belege']['A'] / assigned_per_index['A'] * 100:.1f} % der "
        "uebernommenen A-Zeilen)"
    )
    say(f"  Stufenwerte gesamt            : {len(set(e['stufe'] for _, e in by_id.values()))}")

    # ---- single figures the report quotes --------------------------------
    say("")
    say("=" * 72)
    say("Einzelzahlen, die BERICHT-42.md nennt")
    say("=" * 72)
    label_assigned = collections.Counter(r["label_de"] for r in assignments)
    label_excluded = collections.Counter(r["label_de"] for r in exclusions)
    for label in QUOTED_LABELS:
        say(
            f"  {label_assigned[label]:>5} zugeordnet /"
            f" {label_excluded[label]:>4} ausgeschlossen   {label!r}"
        )
    developmental = sum(
        c for lbl, c in label_excluded.items() if "Entwicklungsbezogene" in lbl
    )
    variants = len([lbl for lbl in label_excluded if "Entwicklungsbezogene" in lbl])
    say(
        f"  {developmental:>5} ausgeschlossen                   "
        f"'Entwicklungsbezogene Kompetenzen' in {variants} Stufenvarianten"
    )
    say(
        f"  {len(exclusions) - label_excluded['Anzeigeeinstellungen']:>5} "
        "ausgeschlossen                   ueber den bekannten Fall hinaus"
    )

    # ---- P12/P13  the 34 classes of today --------------------------------
    say("")
    say("=" * 72)
    say("P12/P13  Die 34 heutigen Klassen")
    say("=" * 72)
    for filename, digest in LIVE_SHA256.items():
        path = HERE.parent / filename
        check.check(
            "P12",
            sha256_of(path) == digest,
            f"{filename} wurde veraendert; Auftrag 42 §7 verbietet das",
        )
    legacy = load_json(HERE.parent / "klassen.json")["klassen"]
    symbols = load_json(HERE.parent / "symbole.json")
    symbols = symbols["symbole"] if isinstance(symbols, dict) else symbols
    symbol_counts = collections.Counter(
        class_id for s in symbols for class_id in s["class_ids"]
    )
    legacy_ids = {c["id"] for c in legacy}
    old_rows = document["altklassen"]
    decided = [r["id"] for r in old_rows]

    say(f"  Klassen in klassen.json     : {len(legacy)}")
    say(f"  Symbole in symbole.json     : {len(symbols)}")
    say(f"  Zeilen in altklassen        : {len(old_rows)}")
    check.check(
        "P13.1",
        sorted(decided) == sorted(legacy_ids),
        "altklassen deckt nicht genau die Klassen aus klassen.json ab",
    )
    check.check(
        "P13.2",
        len(set(decided)) == len(decided),
        "altklassen entscheidet eine Klasse mehrfach",
    )
    target_users = collections.Counter()
    for row in old_rows:
        check.check(
            "P13.3",
            row["entscheidung"] in ENTSCHEIDUNGEN,
            f"{row['id']!r}: Entscheidung {row['entscheidung']!r} steht nicht in "
            "der geschlossenen Liste",
        )
        for target in row["ziel"]:
            check.check(
                "P13.4",
                target in topic_ids,
                f"{row['id']!r} zeigt auf unbekannte Themenklasse {target!r}",
            )
            target_users[target] += 1
    for row in old_rows:
        kind, targets = row["entscheidung"], row["ziel"]
        if kind == "entfaellt" or row["achse"] != "fach":
            check.check("P13.5", not targets, f"{row['id']!r}: darf keinen Nachfolger nennen")
        elif kind == "bleibt":
            check.check("P13.6", targets == [row["id"]], f"{row['id']!r}: 'bleibt' muss sich selbst nennen")
        elif kind == "umbenannt":
            check.check(
                "P13.7",
                len(targets) == 1 and targets[0] != row["id"],
                f"{row['id']!r}: 'umbenannt' braucht genau einen anderen Nachfolger",
            )
        elif kind == "aufgeteilt":
            check.check(
                "P13.8", len(targets) >= 2, f"{row['id']!r}: 'aufgeteilt' braucht mindestens zwei Nachfolger"
            )
        elif kind == "verschmolzen":
            check.check(
                "P13.9",
                len(targets) == 1 and target_users[targets[0]] >= 2,
                f"{row['id']!r}: 'verschmolzen' braucht einen Nachfolger, den eine "
                "zweite Altklasse ebenfalls speist",
            )

    by_decision = collections.Counter(r["entscheidung"] for r in old_rows)
    say("  Entscheidungen:")
    for kind in ENTSCHEIDUNGEN:
        say(f"    {by_decision[kind]:>3}  {kind}")
    unreadable = [
        r["id"] for r in old_rows if r["achse"] == "fach" and r["entscheidung"] != "bleibt"
    ]
    surviving = [
        r["id"] for r in old_rows if r["achse"] == "fach" and r["entscheidung"] == "bleibt"
    ]
    say(f"  ids, die bei Uebernahme unlesbar wuerden : {len(unreadable)}")
    say(f"  ids, die unveraendert weitergelten       : {len(surviving)} "
        f"(plus {sum(1 for r in old_rows if r['achse'] == 'stufe')} auf der Stufenachse)")
    without_ancestor = sorted(topic_ids - set(target_users))
    say(f"  neue Klassen ohne Vorgaengerin           : {len(without_ancestor)}")
    say(f"    {', '.join(without_ancestor)}")
    # How many symbols hang on the two classes that name no topic at all.
    fach_ids = {c["id"] for c in legacy if c["axis"] == "fach"}
    dropped = {
        row["id"]
        for row in old_rows
        if row["entscheidung"] == "entfaellt" and row["id"] in fach_ids
    }
    stranded = [
        s
        for s in symbols
        if set(s["class_ids"]) & fach_ids and set(s["class_ids"]) & fach_ids <= dropped
    ]
    notation = {"notation-und-struktur", "griechische-buchstaben"}
    on_notation = [
        s
        for s in symbols
        if set(s["class_ids"]) & fach_ids and set(s["class_ids"]) & fach_ids <= notation
    ]
    say(
        f"  Symbole, deren einzige Fachklasse eine Notationsklasse ist: "
        f"{len(on_notation)} ({', '.join(sorted(notation))})"
    )
    say(
        f"  Symbole, deren einzige Fachklasse ueberhaupt entfaellt    : {len(stranded)} "
        f"({', '.join(sorted(dropped))})"
    )
    say("  Symbole je heutiger Klasse:")
    for row in old_rows:
        say(
            f"    {symbol_counts[row['id']]:>3}  {row['id']:<28} "
            f"{row['entscheidung']}"
        )

    # ---- reverse sample (order 42 §6.2.7) --------------------------------
    say("")
    say("=" * 72)
    say("Rueckwaertsprobe: 20 gezogene Zeilen (12 aus A, 5 aus B, 3 aus C)")
    say("=" * 72)
    for key, count in (("A", 12), ("B", 5), ("C", 3)):
        rows = [r for r in assignments if r["index"] == key]
        for row in sample_rows(rows, count):
            say(f"  {key} | {row['kennung'][:28]:<28} | {row['label_de'][:46]:<46} | {row['themenklasse']}")

    # ---- sample for the subject-matter sign-off (order 42 §6.4.11) -------
    # Two per superclass: the best and the least attested topic class, ties
    # broken by id.  Two source lines each: first and last by id.
    say("")
    say("=" * 72)
    say("Stichprobe fuer Lino: 20 Themenklassen (je Oberklasse die am besten")
    say("und die am schwaechsten belegte)")
    say("=" * 72)
    for sup in supers:
        own = sorted(
            (topic_by_id[t] for t in members[sup["id"]]),
            key=lambda t: (-t["belege"]["gesamt"], t["id"]),
        )
        for topic in (own[0], own[-1]):
            rows = sorted(
                [r for r in assignments if r["themenklasse"] == topic["id"]],
                key=lambda r: r["id"],
            )
            # A class without rows is a P3 failure, already recorded above.  The
            # sample must not die on it, or the failure report would never be
            # printed -- found by the red test for criterion 3 on 2026-09-21.
            examples = [rows[0], rows[-1]] if len(rows) > 1 else rows[:1]
            say("")
            say(f"  [{sup['label']['de']}] {topic['label']['de']} / {topic['label']['en']}")
            say(f"    id     : {topic['id']}  ({topic['belege']['gesamt']} Belege)")
            say(f"    de     : {topic['beschreibung']['de']}")
            say(f"    en     : {topic['beschreibung']['en']}")
            for example in examples:
                say(
                    f"    Beleg  : [{example['index']}] {example['label_de']} "
                    f"— {example['quelle']}, {example['kennung']}"
                )

    return check.report()


if __name__ == "__main__":
    sys.exit(main())
