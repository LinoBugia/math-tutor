#!/usr/bin/env python3
"""Merge the four corrected symbol packages into V2, V3 and the writing order (order 53).

The chain, every input read-only:

    symbole.json (V1)
      --build_v2.products() (order 47, unchanged)-->  V2 of order 47, in memory
      + batches/52a..52d (package sources in the state of order 52e, unchanged)
      + merge-53.json (merge decisions: duplicate, task gaps, overview)
      -->  symbole-v2.json, explanation-order-v2.json, symbole-v3.json, sample-53.html

build_v2.py and build_explanations.py stay unchanged and still build the
historical order-47/48 layers. Their main() writes the order-47/48 versions of
symbole-v2.json, explanation-order-v2.json and symbole-v3.json, so they run only
in a disposable copy (order 53, decision of 2026-09-25). check_53.py fails
loudly when the three files differ from this build and names the repair
command: python3 -B build_53.py

Run with -B. Writes exactly the four products above, nothing else.
"""

import copy
import html
import importlib.util
import json
import re
import subprocess
import sys

from pathlib import Path

sys.dont_write_bytecode = True

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

import build_v2  # noqa: E402  (order 47, unchanged)
import rule_53  # noqa: E402

MERGE_SOURCE = "merge-53.json"
PACKAGES = rule_53.PACKAGES
PACKAGE_FILES = ("task-probes.json", "new-symbols.json", "additional-memberships.json", "explanations.json")
MODES = {"52a": "latex", "52b": "latex", "52c": "latex", "52d": "plain"}
LOCALES = ("de", "en")
KINDS = ("operator", "relation", "structure", "modifier", "named_symbol", "greek_letter")
V2_SCHEMA = "./schema/symbole-v2.schema.json"
V3_SCHEMA = "./schema/symbole-v3.schema.json"
EXPLANATION_FORMAT = "forms-v2"
PRODUCTS = ("symbole-v2.json", "explanation-order-v2.json", "symbole-v3.json", "sample-53.html")
REPAIR = "python3 -B build_53.py"

# Symbols whose own LaTeX has no structural signature for render_explanations.mjs
# (spacing, a bare letter). Their example must contain the literal instead, and
# the card is rendered against the example. check_53.py proves the set is exact.
SIGNATURE_FREE = {
    "abstand-duenn": r"\\,",
    "abstand-quad": r"\\quad(?![A-Za-z])",
    "abstand-doppelquad": r"\\qquad(?![A-Za-z])",
    "unbekannte-x": r"(?<![A-Za-z\\])x(?![A-Za-z])",
}

# Visible line of a Greek letter card below its example (the heading or the
# no_canonical_use statement follows, composed by the package rule).
GREEK_POSITION = {
    "de": "**Alphabetplatz:** {position} von 24 · **Kleinbuchstabe:** {lower} · **Großbuchstabe:** {upper}",
    "en": "**Alphabet position:** {position} of 24 · **Lowercase:** {lower} · **Uppercase:** {upper}",
}
KIND_LABELS = {
    "operator": "Operator oder Funktion", "relation": "Relation oder Aussage",
    "structure": "Struktur oder Schema", "modifier": "Modifikator oder Schreibweise",
    "named_symbol": "Benanntes Objekt oder Zeichen", "greek_letter": "Griechischer Buchstabe",
}


class BuildError(Exception):
    """A merge that cannot be built unambiguously."""


def require(condition, code, message):
    if not condition:
        raise BuildError(f"{code}: {message}")


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, "JSON", f"duplicate key: {key}")
        result[key] = value
    return result


def read_json(path):
    return json.loads(Path(path).read_bytes(), object_pairs_hook=unique_object)


def encode(value):
    return (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode()


def load_formats():
    """The five-form contract of order 48a, imported unchanged."""
    spec = importlib.util.spec_from_file_location("explanation_formats_48a", ROOT / "verify-explanation-formats.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# ---------------------------------------------------------------- sources

def load_sources():
    merge = read_json(ROOT / MERGE_SOURCE)
    require(tuple(merge["packages"]) == PACKAGES, "SOURCE", f"{MERGE_SOURCE} must list the packages {PACKAGES}")
    packages = {}
    for batch in PACKAGES:
        packages[batch] = {}
        for name in PACKAGE_FILES:
            document = read_json(ROOT / "batches" / batch / name)
            require(document.get("batch_id") == batch, "ENVELOPE", f"batches/{batch}/{name} has batch_id {document.get('batch_id')}")
            packages[batch][name] = document
    layer = {name: json.loads(content) for name, content in build_v2.products().items() if name.endswith(".json")}
    return {
        "merge": merge, "packages": packages, "design": read_json(ROOT / "entwurf" / "themenklassen.json"),
        "v2_47": layer["symbole-v2.json"], "classes": layer["klassen-v2.json"],
        "order_47": layer["explanation-order-v2.json"],
    }


def topic_ids(classes):
    return [row["id"] for row in classes["klassen"]
            if row["axis"] == "fach" and row.get("art") == "fach" and row.get("parent_id")]


def stage_of(record):
    stages = [key for key in record["class_ids"] if key.startswith("stufe-")]
    require(len(stages) == 1, "STAGE", f"{record['id']} must carry exactly one stage, got {stages}")
    return stages[0]


# ---------------------------------------------------------------- the merge

def retired_ids(sources):
    """Map every retired duplicate ID to the ID that is kept."""
    new_ids = {batch: [row["id"] for row in sources["packages"][batch]["new-symbols.json"]["symbols"]]
               for batch in PACKAGES}
    mapping = {}
    for row in sources["merge"]["duplicates"]:
        kept, retired = row["kept_id"], row["retired_id"]
        require(kept in new_ids[row["kept_batch_id"]], "DUPLICATE", f"{kept} is not a new symbol of {row['kept_batch_id']}")
        require(retired in new_ids[row["retired_batch_id"]], "DUPLICATE",
                f"{retired} is not a new symbol of {row['retired_batch_id']}")
        require(kept != retired and retired not in mapping and kept not in mapping, "DUPLICATE",
                f"ambiguous duplicate decision {retired} -> {kept}")
        mapping[retired] = kept
    return mapping


def check_retired_references(sources):
    """No entry of merge-53.json may name an ID that a duplicate decision retires."""
    retired = retired_ids(sources)
    merge = sources["merge"]
    references = [(f"task_gaps[{index}].symbol_id", gap["symbol_id"]) for index, gap in enumerate(merge["task_gaps"])]
    references += [(f"overview.sample_cards[{index}]", key) for index, key in enumerate(merge["overview"]["sample_cards"])]
    references += [(f"overview.retained_edge_cases.cards[{index}].card", case["card"])
                   for index, case in enumerate(merge["overview"]["retained_edge_cases"]["cards"])]
    for place, identifier in references:
        if identifier in retired:
            raise BuildError(f"DUPLICATE: {MERGE_SOURCE} {place} names {identifier}, but the duplicate decision "
                             f"{identifier} ({retired_batch(sources, identifier)}) -> {retired[identifier]} retires that ID; "
                             f"the merged catalog has no record for it. Name the kept ID there or keep the decision.")


def new_record(sources, batch, identifier):
    matches = [row for row in sources["packages"][batch]["new-symbols.json"]["symbols"] if row["id"] == identifier]
    require(len(matches) == 1, "ID", f"{identifier} occurs {len(matches)} times in batches/{batch}/new-symbols.json")
    return matches[0]


def gap_tasks(sources):
    """task ID -> symbol IDs the task writes and the merge adds to its list (merge-53.json task_gaps)."""
    result = {}
    for gap in sources["merge"]["task_gaps"]:
        for task_id in gap["evidence"]:
            result.setdefault(task_id, []).append(gap["symbol_id"])
    return result


def merged_symbols(sources):
    """V2 records of the merge: the 320 of order 47 first, then the new symbols in package order."""
    packages = sources["packages"]
    topics = topic_ids(sources["classes"])
    position = {key: index for index, key in enumerate(topics)}
    retired = retired_ids(sources)
    old = [copy.deepcopy(row) for row in sources["v2_47"]["symbole"]]
    old_ids = {row["id"] for row in old}
    additions = {}

    def add(identifier, topic, origin):
        require(topic in position, "MEMBERSHIP", f"{origin}: {topic} is not a topic class")
        bucket = additions.setdefault(identifier, [])
        require(topic not in bucket, "MEMBERSHIP", f"{origin}: {identifier} -> {topic} is declared twice")
        bucket.append(topic)

    for batch in PACKAGES:
        for row in packages[batch]["additional-memberships.json"]["memberships"]:
            require(row["symbol_id"] in old_ids, "MEMBERSHIP",
                    f"batches/{batch}: a membership must refer to an old ID, got {row['symbol_id']}")
            add(row["symbol_id"], row["topic_class_id"], f"batches/{batch} membership")
    records = []
    for batch in PACKAGES:
        for row in packages[batch]["new-symbols.json"]["symbols"]:
            if row["id"] in retired:
                continue
            require(row["id"] not in old_ids and row["id"] not in {r["id"] for r in records}, "ID",
                    f"new ID {row['id']} of batches/{batch} is not unique")
            records.append(copy.deepcopy(row))
    for retired_id, kept_id in retired.items():
        retired_row = new_record(sources, retired_batch(sources, retired_id), retired_id)
        kept_row = next(row for row in records if row["id"] == kept_id)
        for key in retired_row["class_ids"]:
            if key in position and key not in kept_row["class_ids"]:
                add(kept_id, key, f"duplicate {retired_id}")
    for gap in sources["merge"]["task_gaps"]:
        add(gap["symbol_id"], gap["topic_class_id"], "merge-53.json task gap")
    for record in old + records:
        for topic in sorted(additions.pop(record["id"], []), key=position.__getitem__):
            require(topic not in record["class_ids"], "MEMBERSHIP", f"{record['id']} already belongs to {topic}")
            record["class_ids"].append(topic)
    require(not additions, "MEMBERSHIP", f"memberships for unknown IDs: {sorted(additions)}")
    return old + records


def retired_batch(sources, retired_id):
    return next(row["retired_batch_id"] for row in sources["merge"]["duplicates"] if row["retired_id"] == retired_id)


def merged_tasks(sources):
    """All task probes as the merged catalog reads them.

    Retired IDs read the kept ID, external dependencies are resolved into the
    list of required IDs, and the declared task gaps are listed. The package
    files are not touched; the original lists stay available for the checks.
    """
    retired = retired_ids(sources)
    gaps = gap_tasks(sources)
    tasks = []
    for batch in PACKAGES:
        for task in sources["packages"][batch]["task-probes.json"]["tasks"]:
            listed = [retired.get(key, key) for key in task["required_symbol_ids"]]
            dependencies = [retired.get(row["symbol_id"], row["symbol_id"])
                            for row in task.get("external_new_symbol_dependencies", [])]
            added = gaps.pop(task["id"], [])
            merged = {key: value for key, value in task.items() if key != "external_new_symbol_dependencies"}
            merged["required_symbol_ids"] = list(dict.fromkeys(listed + dependencies + added))
            merged["batch"] = batch
            merged["source_required_symbol_ids"] = list(task["required_symbol_ids"])
            merged["resolved_dependencies"] = task.get("external_new_symbol_dependencies", [])
            merged["gap_symbol_ids"] = added
            tasks.append(merged)
    require(not gaps, "GAP", f"task gaps for unknown task IDs: {sorted(gaps)}")
    return tasks


def merged_explanations(sources, symbols):
    """symbol ID -> (package, explanation): exactly one per merged symbol."""
    retired = retired_ids(sources)
    result = {}
    for batch in PACKAGES:
        for entry in sources["packages"][batch]["explanations.json"]["explanations"]:
            identifier = entry["symbol_id"]
            if identifier in retired:
                continue
            require(identifier not in result, "EXPLANATION",
                    f"{identifier} is explained twice, by {result.get(identifier, ('?',))[0]} and {batch}")
            result[identifier] = (batch, entry)
    wanted = [row["id"] for row in symbols]
    missing = sorted(set(wanted) - set(result))
    unknown = sorted(set(result) - set(wanted))
    require(not missing and not unknown, "EXPLANATION", f"missing explanations: {missing}; for unknown IDs: {unknown}")
    return result


# ---------------------------------------------------------------- composition (the renderer's Markdown)

def compose_markdown(entry, locale, formats, rule):
    """The visible card: five forms via the 48a composer, the Greek letter card via the package rule."""
    kind = entry["explanation_kind"]
    require(kind in KINDS, "KIND", f"{entry['symbol_id']} has unknown explanation_kind: {kind}")
    if kind != "greek_letter":
        return formats.compose_new_markdown(entry, locale)
    content = entry["content"][locale]
    block = content["greek_letter"]
    # The renderer shows the heading with its list or, at zero, the statement instead: the block must hold that shape.
    try:
        rule.check_card_block(entry["symbol_id"], locale, block, formats.text_value, formats.sentence_count)
    except (rule.RuleError, formats.ContractError) as error:
        raise BuildError(str(error))
    sections = [
        f"**{content['summary']}**",
        f"$$\n{content['example_latex']}\n$$",
        GREEK_POSITION[locale].format(position=block["alphabet_position"], lower=block["lowercase_glyph"],
                                      upper=block["uppercase_glyph"]),
        rule.card_uses_markdown(block, lambda item: f"- ${item['notation_latex']}$: {item['meaning']}"),
    ]
    labels = formats.CONTENT_LABELS[locale]
    sections.extend(f"**{labels[name]}:** {value}" for name, value in content.get("notes", {}).items())
    return "\n\n".join(sections)


def v3_record(symbol, entry, formats, rule):
    record = {}
    for key, value in symbol.items():
        if key != "explanation":
            record[key] = copy.deepcopy(value)
            continue
        record["explanation"] = {locale: compose_markdown(entry, locale, formats, rule) for locale in LOCALES}
        record["explanation_format"] = EXPLANATION_FORMAT
        record["explanation_kind"] = entry["explanation_kind"]
        record["format_reason"] = copy.deepcopy(entry["format_reason"])
        record["explanation_content"] = copy.deepcopy(entry["content"])
        record["speech"] = copy.deepcopy(entry["speech"])
    return record


def symbol_document(header, schema, symbols):
    document = {}
    for key, value in header.items():
        if key != "symbole":
            document[key] = schema if key == "$schema" else value
    document["symbole"] = symbols
    return document


# ---------------------------------------------------------------- rendering

def run_node(script, items, *arguments):
    result = subprocess.run(["node", str(ROOT / script), *arguments], cwd=ROOT, input=json.dumps(items),
                            text=True, capture_output=True)
    require(result.returncode == 0, "RENDERER", (result.stderr or result.stdout).strip()[:500])
    return json.loads(result.stdout)


def render_formulas(items):
    """Strict single-formula rendering (render_53.mjs): {id: html}."""
    if not items:
        return {}, None
    output = run_node("render_53.mjs", items)
    result = {}
    for item in output["items"]:
        require(item["ok"], "KATEX", f"{item['id']}: {item.get('error', '')}")
        result[item["id"]] = item["html"]
    return result, output["katex_version"]


def render_cards(items, with_css=False):
    """Cards through the unchanged shared renderer (strict KaTeX, structural example check, CatalogMarkdown)."""
    output = run_node("render_explanations.mjs", items, *(["--css"] if with_css else []))
    rendered, retry, signature_free = {}, [], set()
    for item, result in zip(items, output["items"]):
        if not result["ok"] and "no structural signature" in result.get("error", ""):
            signature_free.add(item["id"])
            require(item["id"] in SIGNATURE_FREE, "SIGNATURE", f"{item['id']} has no structural signature and no declared literal")
            require(re.search(SIGNATURE_FREE[item["id"]], item["example"]) is not None, "SIGNATURE",
                    f"{item['id']}.{item['locale']} example must contain the literal {SIGNATURE_FREE[item['id']]}")
            retry.append(item)
            continue
        require(result["ok"], result.get("code", "RENDERER"), f"{item['id']}.{item['locale']}: {result.get('error', '')}")
        rendered[(item["id"], item["locale"])] = result["html"]
    if retry:
        second = run_node("render_explanations.mjs", [{**item, "latex": item["example"]} for item in retry])
        for item, result in zip(retry, second["items"]):
            require(result["ok"], result.get("code", "RENDERER"),
                    f"{item['id']}.{item['locale']} (against its example): {result.get('error', '')}")
            rendered[(item["id"], item["locale"])] = result["html"]
    return rendered, output.get("css"), output["katex_version"], signature_free


def card_items(records, ids):
    items = []
    for identifier in ids:
        record = records[identifier]
        for locale in LOCALES:
            items.append({"id": identifier, "locale": locale, "latex": record["latex"],
                          "example": record["explanation_content"][locale]["example_latex"],
                          "markdown": record["explanation"][locale]})
    return items


# ---------------------------------------------------------------- the overview for Lino (sample-53.html)

PAGE_CSS = """
*{box-sizing:border-box}html{scroll-behavior:smooth}body{margin:0;background:#f5f3ec;color:#202d36;font:16px/1.6 Georgia,serif}
header,main,nav{max-width:1180px;margin:auto;padding:24px 32px}header{padding-top:56px}h1{font-size:40px;line-height:1.15;font-weight:normal;margin:12px 0}
h2{font:600 26px/1.3 system-ui,sans-serif;margin:48px 0 16px}h3{font:600 19px/1.35 system-ui,sans-serif;margin:28px 0 10px}h4{font:600 16px/1.4 system-ui,sans-serif;margin:18px 0 6px}
.eyebrow,.meta,nav,.language,.small,table{font:13px/1.55 system-ui,sans-serif}.eyebrow,.language{color:#346760;letter-spacing:.04em}
.notice{border-left:3px solid #be9855;padding:8px 16px;background:#efe8d8}.decide{background:#fff8e6;border:1px solid #e5cf94;border-radius:12px;padding:8px 28px 20px}
nav{display:flex;flex-wrap:wrap;gap:6px 18px}a{color:#346760;text-decoration:none}a:hover{text-decoration:underline}
section.card,section.topic{background:white;border:1px solid #dddcd5;border-radius:12px;margin:0 0 22px;padding:22px 26px;scroll-margin-top:16px}
.meta{color:#5c6e71;border-bottom:1px solid #e6e8e4;padding-bottom:12px;margin-bottom:16px}
.translations{display:grid;grid-template-columns:1fr 1fr;gap:34px}.translation{min-width:0}.translation+.translation{border-left:1px solid #e6e8e4;padding-left:28px}
.katex-display{overflow-x:auto;overflow-y:hidden;padding:8px 0;margin:6px 0 16px}p{margin:0 0 14px}
table{border-collapse:collapse;width:100%;margin:8px 0 12px}td,th{border-bottom:1px solid #e6e8e4;padding:6px 8px;text-align:left;vertical-align:top}th{color:#5c6e71;font-weight:600}
.chips{display:flex;flex-wrap:wrap;gap:6px 8px;margin:6px 0 10px}.chip{border:1px solid #d8dccf;border-radius:8px;padding:3px 9px;background:#fbfbf8;font:13px/1.5 system-ui,sans-serif}
.chip.new{border-color:#86b3a9;background:#eef7f4}.task{border-top:1px solid #eee;padding-top:10px;margin-top:10px}.task .label{font:600 13px/1.5 system-ui,sans-serif;color:#5c6e71}
details{margin:6px 0 0}summary{cursor:pointer;font:13px/1.5 system-ui,sans-serif;color:#346760}
@media(max-width:760px){header,main,nav{padding:16px}h1{font-size:30px}.translations{grid-template-columns:1fr;gap:20px}.translation+.translation{padding:18px 0 0;border-left:0;border-top:1px solid #ddd}section.card,section.topic{padding:18px 16px}}
"""


def escape(text):
    return html.escape(text, quote=True)


def text_with_math(text, mode, rendered, prefix):
    """Plain text with $...$ formulas replaced by their rendering; plain packages stay text."""
    if mode != "latex":
        return escape(text)
    parts = re.split(r"\$([^$]+)\$", text)
    output = []
    for index, part in enumerate(parts):
        output.append(rendered[f"{prefix}:{index // 2}"] if index % 2 else escape(part))
    return "".join(output)


def function_value_cases(tasks, rule):
    """Where the rule counts a function value that a reader may classify differently (Lino, point 3)."""
    cases = []
    for task in tasks:
        mode = MODES[task["batch"]]
        for formula in rule.task_formulas(task, mode):
            for application in rule.applications(formula, mode):
                role = application["role"]
                if role == "plain-notation" and not set(rule.PLAIN_NOTATION_NAMES[application["letter"]]) & set(task["required_symbol_ids"]):
                    kind = "Name einer Klartext-Notation, hier als Funktionswert gezählt"
                elif role == "function-value" and application["decorated"]:
                    kind = "Vektorfeld oder vektorwertige Funktion"
                else:
                    continue
                case = {"task": task["id"], "topic": task["topic_class_id"], "text": application["text"], "kind": kind,
                        "mode": mode}
                if case not in cases:
                    cases.append(case)
    return cases


def overview(sources, symbols, v3, tasks, formats, rule):
    """sample-53.html: open points, rendered sample of six forms, every topic class."""
    merge = sources["merge"]
    settings = merge["overview"]
    class_rows = {row["id"]: row for row in sources["classes"]["klassen"]}
    topics = topic_ids(sources["classes"])
    old_members = {key: {row["id"] for row in sources["v2_47"]["symbole"] if key in row["class_ids"]} for key in topics}
    by_id = {row["id"]: row for row in symbols}
    records = {row["id"]: row for row in v3}
    old_ids = {row["id"] for row in sources["v2_47"]["symbole"]}
    greek = [row for row in v3 if row["explanation_kind"] == "greek_letter"]
    zero_cards = [row for row in greek if not row["explanation_content"]["de"]["greek_letter"]["canonical_notations"]]

    # Sample cards: exactly two per form, including a Greek card with and one without notations.
    sample_ids = settings["sample_cards"]
    unknown = [key for key in sample_ids if key not in records]
    require(not unknown, "OVERVIEW", f"{MERGE_SOURCE} overview.sample_cards names IDs outside the merged catalog: {unknown}")
    kinds = [records[key]["explanation_kind"] for key in sample_ids]
    require(sorted(kinds) == sorted(KINDS * 2), "OVERVIEW", f"the sample must hold two cards of each form, got {kinds}")
    greek_sample = [records[key]["explanation_content"]["de"]["greek_letter"]["canonical_notations"]
                    for key in sample_ids if records[key]["explanation_kind"] == "greek_letter"]
    require(any(greek_sample) and not all(greek_sample), "OVERVIEW",
            "the sample must hold a Greek card with and one without canonical notations")
    cards, css, katex_version, _ = render_cards(card_items(records, sample_ids), with_css=True)

    # Retained edge cases (Lino, point 2): each declared notation must be on its card.
    edge_rows = []
    for case in settings["retained_edge_cases"]["cards"]:
        row = records.get(case["card"])
        require(row is not None and row["explanation_kind"] == "greek_letter", "OVERVIEW", f"{case['card']} is not a Greek letter card")
        notations = {locale: [item for item in row["explanation_content"][locale]["greek_letter"]["canonical_notations"]
                              if item["notation_latex"] == case["notation_latex"]] for locale in LOCALES}
        require(all(len(items) == 1 for items in notations.values()), "OVERVIEW",
                f"{case['card']} does not carry the declared notation {case['notation_latex']}")
        edge_rows.append((case["card"], case["notation_latex"], notations["de"][0]["meaning"], notations["en"][0]["meaning"]))
    value_cases = function_value_cases(tasks, rule)

    # Every formula of the page, rendered once.
    formulas = []
    for key in sorted({key for key in by_id}):
        formulas.append({"id": f"symbol:{key}", "latex": by_id[key]["latex"], "display": False})
    for index, (card, latex, _, _) in enumerate(edge_rows):
        formulas.append({"id": f"edge:{index}", "latex": latex, "display": False})
    for index, case in enumerate(value_cases):
        if case["mode"] == "latex":
            formulas.append({"id": f"value:{index}", "latex": case["text"], "display": False})
    shown_tasks = {}
    for key in topics:
        shown_tasks[key] = [task for task in tasks if task["topic_class_id"] == key][:settings["tasks_per_class"]]
        for task in shown_tasks[key]:
            if MODES[task["batch"]] != "latex":
                continue
            for field in ("task_de", "solution_outline_de"):
                for index, latex in enumerate(re.findall(r"\$([^$]+)\$", task[field])):
                    formulas.append({"id": f"task:{task['id']}:{field}:{index}", "latex": latex, "display": False})
    rendered, _ = render_formulas(formulas)

    stage_label = {row["id"]: row["label"]["de"] for row in sources["classes"]["klassen"] if row["axis"] == "stufe"}
    n_new = len(symbols) - len(old_ids)
    added_memberships = sum(len(row["class_ids"]) for row in symbols) - sum(len(row["class_ids"]) for row in sources["v2_47"]["symbole"]) \
        - sum(len(row["class_ids"]) for row in symbols if row["id"] not in old_ids)
    parts = [
        '<!doctype html><html lang="de"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">',
        '<title>Gesamtsicht 53 · Zusammengeführter Symbolkatalog</title><style>', css, PAGE_CSS, '</style><body><header>',
        f'<div class="eyebrow">AI MATH TUTOR · AUFTRAG 53 · {escape(settings["date"])}</div>',
        '<h1>Ein Katalog aus vier Paketen</h1>',
        f'<p>{len(symbols)} Symbole: {len(old_ids)} bisherige und {n_new} neue, verteilt auf {len(topics)} Themenklassen. '
        f'{added_memberships} zusätzliche Themenzuordnungen bestehender Symbole. Jedes Symbol hat genau eine Erklärung in einer von '
        f'sechs Formen, auf Deutsch und Englisch, mit getrennter Sprechweise.</p>',
        '<p class="notice">Zur Sichtung durch Lino, ohne 51 Einzelabnahmen. Oben stehen die offenen redaktionellen Punkte, '
        'dann eine kleine gerenderte Stichprobe über alle sechs Formen, dann jede Themenklasse mit typischen Aufgaben und dem, '
        'was hinzugekommen ist. Jede Änderung ist eine Änderung der Paketquelle mit anschließendem Neubau '
        f'(<code>{escape(REPAIR)}</code>).</p></header>',
        '<nav><a href="#entscheiden">Zu entscheiden</a><a href="#entschieden">In Auftrag 53 entschieden</a>'
        '<a href="#stichprobe">Stichprobe</a><a href="#klassen">51 Themenklassen</a></nav><main>',
        '<section id="entscheiden" class="decide"><h2>Zu entscheiden</h2>',
        f'<h3>1. Buchstabenkarten ohne kanonische Verwendung ({len(zero_cards)})</h3>',
        '<p>Die Karte zeigt statt „Kanonische Notationen für:“ und einer leeren Liste diese Aussage.</p>',
        '<table><tr><th>Karte</th><th>Buchstabe</th><th>Aussage (de)</th><th>Statement (en)</th></tr>',
    ]
    for row in zero_cards:
        block = {locale: row["explanation_content"][locale]["greek_letter"] for locale in LOCALES}
        name = (f'<a href="#card-{escape(row["id"])}">{escape(row["id"])}</a>' if row["id"] in sample_ids
                else escape(row["id"]))
        parts.append(f'<tr><td>{name}</td>'
                     f'<td>{escape(block["de"]["lowercase_glyph"])} {escape(block["de"]["uppercase_glyph"])}</td>'
                     f'<td>{escape(block["de"]["no_canonical_use"])}</td><td>{escape(block["en"]["no_canonical_use"])}</td></tr>')
    parts += ['</table>', f'<h3>2. Bewusst behaltene Grenzfälle ({len(edge_rows)})</h3>',
              '<p>Spezifische, verbreitete Verwendungen, die 52e behalten hat. Wer eine davon anders sieht, streicht genau diesen Eintrag.</p>',
              '<table><tr><th>Karte</th><th>Notation</th><th>Bedeutung</th></tr>']
    for index, (card, _, meaning_de, _) in enumerate(edge_rows):
        parts.append(f'<tr><td>{escape(card)}</td><td>{rendered[f"edge:{index}"]}</td><td>{escape(meaning_de)}</td></tr>')
    parts += ['</table>', f'<h3>3. Als Funktionswert gewertet ({len(value_cases)} Stellen)</h3>',
              '<p>Die gemeinsame Regel zählt diese Stellen als Funktionswert; die Aufgaben führen deshalb <code>funktionswert</code>.</p>',
              '<table><tr><th>Aufgabe</th><th>Klasse</th><th>Geschrieben</th><th>Art</th></tr>']
    for index, case in enumerate(value_cases):
        written = rendered[f"value:{index}"] if case["mode"] == "latex" else f'<code>{escape(case["text"])}</code>'
        parts.append(f'<tr><td>{escape(case["task"])}</td><td>{escape(class_rows[case["topic"]]["label"]["de"])}</td>'
                     f'<td>{written}</td><td>{escape(case["kind"])}</td></tr>')
    parts += ['</table></section>', '<section id="entschieden"><h2>In Auftrag 53 entschieden</h2><ul>']
    for row in merge["duplicates"]:
        parts.append(f'<li><strong>Dublette:</strong> <code>{escape(row["retired_id"])}</code> ({escape(row["retired_batch_id"])}) '
                     f'geht in <code>{escape(row["kept_id"])}</code> ({escape(row["kept_batch_id"])}) auf, mit dem vollständigen '
                     f'Datensatz von {escape(row["kept_batch_id"])} ({escape(row["decided_on"])}).</li>')
    for gap in merge["task_gaps"]:
        writes = "schreibt" if len(gap["evidence"]) == 1 else "schreiben"
        parts.append(f'<li><strong>Aufgabenlücke:</strong> <code>{escape(gap["symbol_id"])}</code> kommt in '
                     f'{escape(class_rows[gap["topic_class_id"]]["label"]["de"])}, weil '
                     f'{", ".join(escape(key) for key in gap["evidence"])} die Schreibweise {writes} ({escape(gap["decided_on"])}).</li>')
    parts.append('<li><strong>Regel:</strong> Die gemeinsame Regel aus 52e gilt unverändert; eine zusätzliche Schicht erkennt die '
                 'drei neuen Schreibweisen aus reinen Tastaturzeichen (Punkt, G=(V,E), allgemeine Geradenform).</li></ul></section>')

    parts.append('<section id="stichprobe"><h2>Stichprobe: sechs Formen, zwei Sprachen</h2>')
    for key in sample_ids:
        row = records[key]
        topics_of = [class_rows[c]["label"]["de"] for c in row["class_ids"] if c in class_rows and class_rows[c].get("parent_id")]
        shown = ", ".join(topics_of[:6]) + (f" und {len(topics_of) - 6} weitere" if len(topics_of) > 6 else "")
        origin = "neu" if key not in old_ids else "bisher"
        parts.append(f'<section class="card" id="card-{escape(key)}"><div class="meta">{escape(KIND_LABELS[row["explanation_kind"]])} · '
                     f'<code>{escape(key)}</code> ({origin}) · Stufe: {escape(stage_label[stage_of(row)])} · '
                     f'Themen: {escape(shown or "keine, nur Notation")}</div><div class="translations">')
        for locale, language in (("de", "Deutsch"), ("en", "English")):
            mode, primary, alternatives, test = formats.speech_summary(row["speech"][locale])
            parts.append(f'<div class="translation" lang="{locale}"><div class="language">{language}</div>'
                         f'<h3>{escape(row["label"][locale])}</h3>{cards[(key, locale)]}'
                         f'<details><summary>Sprechweise ({escape(mode)})</summary><p class="small">{escape(primary)}'
                         f' · Alternativen: {escape(alternatives)} · Beispiel: {escape(test)}</p></details></div>')
        parts.append('</div></section>')
    parts.append('</section><section id="klassen"><h2>51 Themenklassen</h2>')
    for parent in [row for row in sources["classes"]["klassen"] if row["axis"] == "fach" and row.get("art") == "fach" and not row.get("parent_id")]:
        parts.append(f'<h3>{escape(parent["label"]["de"])}</h3>')
        for key in [k for k in topics if class_rows[k]["parent_id"] == parent["id"]]:
            members = [row for row in symbols if key in row["class_ids"]]
            new_here = [row for row in members if row["id"] not in old_ids]
            added_here = [row for row in members if row["id"] in old_ids and row["id"] not in old_members[key]]
            class_tasks = [task for task in tasks if task["topic_class_id"] == key]
            parts.append(f'<section class="topic" id="topic-{escape(key)}"><h4>{escape(class_rows[key]["label"]["de"])}</h4>'
                         f'<div class="meta"><code>{escape(key)}</code> · Symbole {len(old_members[key])} → {len(members)} · '
                         f'{len(new_here)} neu, {len(added_here)} bestehende neu zugeordnet · {len(class_tasks)} Aufgabenproben</div>')
            if new_here:
                parts.append('<div class="small">Neu im Katalog</div><div class="chips">' + "".join(
                    f'<span class="chip new" title="{escape(row["id"])}">{rendered["symbol:" + row["id"]]} {escape(row["label"]["de"])}</span>'
                    for row in new_here) + '</div>')
            if added_here:
                parts.append('<div class="small">Bestehende Symbole, jetzt auch hier</div><div class="chips">' + "".join(
                    f'<span class="chip" title="{escape(row["id"])}">{rendered["symbol:" + row["id"]]}</span>' for row in added_here) + '</div>')
            for task in shown_tasks[key]:
                mode = MODES[task["batch"]]
                parts.append(f'<div class="task"><div class="label">{escape(task["id"])} · {escape(stage_label[task["stage_class_id"]])}</div>'
                             f'<p>{text_with_math(task["task_de"], mode, rendered, "task:" + task["id"] + ":task_de")}</p>'
                             f'<p class="small">Lösung: {text_with_math(task["solution_outline_de"], mode, rendered, "task:" + task["id"] + ":solution_outline_de")}</p></div>')
            rest = class_tasks[settings["tasks_per_class"]:]
            if rest:
                parts.append(f'<p class="small">Weitere {len(rest)} Aufgaben: ' + ", ".join(escape(task["id"]) for task in rest) + '</p>')
            parts.append('</section>')
    parts.append('</section></main></body></html>\n')
    return "".join(parts).encode(), katex_version


# ---------------------------------------------------------------- products

def build(with_overview=True):
    """Everything the merge produces, in memory. Returns (products, context for the checks)."""
    sources = load_sources()
    check_retired_references(sources)
    formats = load_formats()
    rule, _ = rule_53.load_package_rule(ROOT)
    symbols = merged_symbols(sources)
    tasks = merged_tasks(sources)
    explanations = merged_explanations(sources, symbols)
    header = sources["v2_47"]
    v2 = symbol_document(header, V2_SCHEMA, symbols)
    v3_records = [v3_record(row, explanations[row["id"]][1], formats, rule) for row in symbols]
    v3 = symbol_document(header, V3_SCHEMA, v3_records)
    order = build_v2.make_order(sources["design"], symbols)
    products = {"symbole-v2.json": encode(v2), "explanation-order-v2.json": encode(order), "symbole-v3.json": encode(v3)}
    if with_overview:
        products["sample-53.html"], _ = overview(sources, symbols, v3_records, tasks, formats, rule)
    context = {"sources": sources, "formats": formats, "rule": rule, "symbols": symbols, "tasks": tasks,
               "explanations": explanations, "v3_records": v3_records, "order": order}
    return products, context


def main():
    try:
        products, context = build()
    except (BuildError, rule_53.RuleError, OSError, KeyError, ValueError) as error:
        print(f"FAIL {error}", file=sys.stderr)
        return 1
    for name in PRODUCTS:
        (ROOT / name).write_bytes(products[name])
        print(f"Wrote {name}")
    symbols = context["symbols"]
    print(f"Built: {len(symbols)} symbols in V2 and V3, {len(context['order']['symbols'])} in the writing order, "
          f"{len(context['explanations'])} explanations.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
