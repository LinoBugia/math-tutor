#!/usr/bin/env python3
"""Validate and render the five-form explanation prototype."""

import argparse
import hashlib
import html
import json
import re
import statistics
import subprocess
import sys
import tempfile
from html.parser import HTMLParser
from pathlib import Path


ROOT = Path(__file__).resolve().parent
PROTOTYPE_PATH = ROOT / "explanation-format-prototype.json"
SAMPLE_PATH = ROOT / "sample-48a.html"
LOCALES = ("de", "en")
EXPECTED_KINDS = {
    "plus": "operator",
    "element-von": "relation",
    "bestimmtes-integral": "structure",
    "index": "modifier",
    "zeta": "named_symbol",
}
KIND_FIELDS = {
    "operator": ("inputs", "operation", "output"),
    "relation": ("left_role", "right_role", "claim", "truth_condition"),
    "modifier": ("position", "base", "effect"),
}
NOTE_FIELDS = {"ambiguity", "variants", "confusion", "later_use"}
PLACEHOLDER = re.compile(r"\{([a-z][a-z0-9_]*)\}")
REQUIRED_HANDOFF_HASHES = {
    "klassen.json": "5f6488571cec7e110d506ab2b2b634c428aaef6f2668b84361634832ce79050c",
    "symbole.json": "90553bc6327fb3e2b2d7f98bfbef285feac9c8bfb628bd381d18719c308ed93a",
    "klassen-v2.json": "7e77d25f8fc31ab9b9e6cb694b93d24315cb00ece7d7e8691ead768e69a71392",
    "symbole-v2.json": "1dd5ffff9a9ca2d6154b05a8a365ce68ae2bbd299ad7b82c24fa90f2c75b7cdf",
    "symbole-v3.json": "bd6bd1c4b3c76d3dd2151fa7a9c4ac1fd5280e9f6f4b4202c003e5bf58a139d6",
    "migration-klassen.json": "85ffa2d835ac36c67ba5cbeb849856f4021bd8a31160638f2580b9bfabdf87b1",
    "ERKLAERUNGSFORM.md": "cd1b50773ebc835a822fb6aa6a2d5213c254552255ade96116814acbf3f60648",
}


class ContractError(Exception):
    """A violated prototype contract."""


def fail(code, message):
    raise ContractError(f"{code}: {message}")


def require(condition, code, message):
    if not condition:
        fail(code, message)


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, "JSON", f"duplicate key: {key}")
        result[key] = value
    return result


def read_json(path):
    try:
        return json.loads(Path(path).read_text(), object_pairs_hook=unique_object)
    except json.JSONDecodeError as error:
        fail("JSON", f"{Path(path).name}: {error.msg} at line {error.lineno}")


def exact_keys(value, expected, code, location):
    require(isinstance(value, dict), code, f"{location} must be an object")
    missing = sorted(set(expected) - set(value))
    unknown = sorted(set(value) - set(expected))
    if missing:
        fail(code, f"{location} missing required field: {missing[0]}")
    if unknown:
        fail(code, f"{location} unexpected field: {unknown[0]}")


def text_value(value, code, location, maximum=320, allow_empty=False):
    require(isinstance(value, str), code, f"{location} must be text")
    if allow_empty:
        require(value == value.strip(), code, f"{location} must be trimmed")
    else:
        require(bool(value.strip()) and value == value.strip(), code, f"{location} must be non-empty and trimmed")
    require("\n" not in value and "\r" not in value, code, f"{location} must be one line")
    require(len(value) <= maximum, code, f"{location} exceeds {maximum} characters")
    if not location.endswith((".latex", ".example_latex")):
        require(not re.search(r"[\n\r*$`\\\[\]]|</?[a-zA-Z]", value), "TEXT",
                f"{location} must be plain text")


def text_list(value, code, location, maximum=240):
    require(isinstance(value, list), code, f"{location} must be a list")
    for index, item in enumerate(value):
        text_value(item, code, f"{location}[{index}]", maximum)
    require(len(set(value)) == len(value), code, f"{location} contains duplicates")


def expand_pattern(pattern, values):
    result = pattern
    for role, value in values.items():
        result = result.replace("{" + role + "}", value)
    return result


def validate_template(template, roles, code, location):
    text_value(template, code, location, 240)
    placeholders = PLACEHOLDER.findall(template)
    require(not re.search(r"[{}]", PLACEHOLDER.sub("", template)), code,
            f"{location} contains malformed placeholders")
    require(set(placeholders) == set(roles), code, f"{location} placeholders must equal declared roles")
    require(len(placeholders) == len(set(placeholders)), code, f"{location} repeats a role placeholder")


def validate_pattern_test(test, roles, template, code, location):
    exact_keys(test, {"latex", "values", "spoken"}, code, location)
    text_value(test["latex"], code, f"{location}.latex", 200)
    exact_keys(test["values"], set(roles), code, f"{location}.values")
    for role, value in test["values"].items():
        text_value(value, code, f"{location}.values.{role}", 240)
    text_value(test["spoken"], code, f"{location}.spoken", 240)
    require(not PLACEHOLDER.search(test["spoken"]), code, f"{location}.spoken must be a concrete example")
    require(expand_pattern(template, test["values"]) == test["spoken"], code,
            f"{location}.spoken does not instantiate the primary pattern")


def validate_speech(identifier, locale, speech):
    location = f"{identifier}.{locale}"
    require(isinstance(speech, dict), "SPEECH", f"{location} must be an object")
    mode = speech.get("mode")
    require(isinstance(mode, str) and mode in {"name", "pattern", "contextual", "silent"}, "SPEECH",
            f"{location} has unknown mode: {mode}")
    code = f"SPEECH.{mode}"
    if mode == "name":
        exact_keys(speech, {"mode", "primary", "alternatives", "test"}, code, location)
        text_value(speech["primary"], code, f"{location}.primary", 240)
        validate_template(speech["primary"], {}, code, f"{location}.primary")
        text_list(speech["alternatives"], code, f"{location}.alternatives")
        for index, alternative in enumerate(speech["alternatives"]):
            validate_template(alternative, {}, code, f"{location}.alternatives[{index}]")
        exact_keys(speech["test"], {"latex", "spoken"}, code, f"{location}.test")
        text_value(speech["test"]["latex"], code, f"{location}.test.latex", 200)
        text_value(speech["test"]["spoken"], code, f"{location}.test.spoken", 240)
        require(speech["test"]["spoken"] == speech["primary"], code,
                f"{location}.test.spoken must equal the primary name")
        return
    if mode == "pattern":
        exact_keys(speech, {"mode", "primary", "alternatives", "roles", "test"}, code, location)
        require(isinstance(speech["roles"], dict) and bool(speech["roles"]), code,
                f"{location} roles must not be empty")
        for role, description in speech["roles"].items():
            require(PLACEHOLDER.fullmatch("{" + role + "}") is not None, code,
                    f"{location} has invalid role name: {role}")
            text_value(description, code, f"{location}.roles.{role}", 240)
        validate_template(speech["primary"], speech["roles"], code, f"{location}.primary")
        text_list(speech["alternatives"], code, f"{location}.alternatives")
        for index, alternative in enumerate(speech["alternatives"]):
            validate_template(alternative, speech["roles"], code, f"{location}.alternatives[{index}]")
        validate_pattern_test(speech["test"], speech["roles"], speech["primary"], code, f"{location}.test")
        return
    if mode == "contextual":
        exact_keys(speech, {"mode", "readings", "tests"}, code, location)
        require(isinstance(speech["readings"], list) and 2 <= len(speech["readings"]) <= 6, code,
                f"{location}.readings must contain 2..6 contexts")
        for index, reading in enumerate(speech["readings"]):
            item_location = f"{location}.readings[{index}]"
            exact_keys(reading, {"when", "primary", "alternatives", "roles"}, code, item_location)
            text_value(reading["when"], code, f"{item_location}.when", 240)
            require(isinstance(reading["roles"], dict), code, f"{item_location}.roles must be an object")
            for role, description in reading["roles"].items():
                require(PLACEHOLDER.fullmatch("{" + role + "}") is not None, code,
                        f"{item_location} has invalid role name: {role}")
                text_value(description, code, f"{item_location}.roles.{role}", 240)
            validate_template(reading["primary"], reading["roles"], code, f"{item_location}.primary")
            text_list(reading["alternatives"], code, f"{item_location}.alternatives")
            for alt_index, alternative in enumerate(reading["alternatives"]):
                validate_template(alternative, reading["roles"], code,
                                  f"{item_location}.alternatives[{alt_index}]")
        require(isinstance(speech["tests"], list), code, f"{location}.tests must be a list")
        covered = []
        for index, test in enumerate(speech["tests"]):
            test_location = f"{location}.tests[{index}]"
            exact_keys(test, {"latex", "reading_index", "values", "spoken"}, code, test_location)
            reading_index = test["reading_index"]
            require(type(reading_index) is int and 0 <= reading_index < len(speech["readings"]), code,
                    f"{test_location}.reading_index is invalid")
            reading = speech["readings"][reading_index]
            validate_pattern_test({key: test[key] for key in ("latex", "values", "spoken")},
                                  reading["roles"], reading["primary"], code, test_location)
            covered.append(reading_index)
        require(set(covered) == set(range(len(speech["readings"]))), code,
                f"{location}.tests must cover every contextual reading")
        return
    exact_keys(speech, {"mode", "primary", "alternatives", "test"}, code, location)
    require(speech["primary"] is None, code, f"{location} silent speech must have null primary")
    require(speech["alternatives"] == [], code, f"{location} silent speech must have no alternatives")
    exact_keys(speech["test"], {"latex", "spoken"}, code, f"{location}.test")
    text_value(speech["test"]["latex"], code, f"{location}.test.latex", 200)
    require(speech["test"]["spoken"] == "", code,
            f"{location} silent speech must have an empty spoken test")


def validate_notes(notes, identifier, locale):
    location = f"{identifier}.{locale}.notes"
    require(isinstance(notes, dict) and bool(notes), "NOTES", f"{location} must be a non-empty object")
    unknown = sorted(set(notes) - NOTE_FIELDS)
    require(not unknown, "NOTES", f"{location} unexpected field: {unknown[0] if unknown else ''}")
    for name, value in notes.items():
        text_value(value, "NOTES", f"{location}.{name}")


def validate_content(identifier, locale, kind, content):
    location = f"{identifier}.{locale}"
    require(isinstance(content, dict), f"CONTRACT.{kind}", f"{location} must be an object")
    expected = {"summary", "example_latex", kind}
    if "notes" in content:
        expected.add("notes")
    exact_keys(content, expected, f"CONTRACT.{kind}", location)
    text_value(content["summary"], "COMMON", f"{location}.summary", 180)
    text_value(content["example_latex"], "COMMON", f"{location}.example_latex", 200)
    block = content[kind]
    if kind in KIND_FIELDS:
        exact_keys(block, set(KIND_FIELDS[kind]), f"CONTRACT.{kind}", f"{location}.{kind}")
        for name in KIND_FIELDS[kind]:
            text_value(block[name], f"CONTRACT.{kind}", f"{location}.{kind}.{name}")
    elif kind == "structure":
        exact_keys(block, {"layout", "parts", "composition"}, "CONTRACT.structure", f"{location}.structure")
        text_value(block["layout"], "CONTRACT.structure", f"{location}.structure.layout")
        text_value(block["composition"], "CONTRACT.structure", f"{location}.structure.composition")
        require(isinstance(block["parts"], list) and 2 <= len(block["parts"]) <= 8,
                "CONTRACT.structure", f"{location}.structure.parts must contain 2..8 parts")
        slots = []
        for index, part in enumerate(block["parts"]):
            part_location = f"{location}.structure.parts[{index}]"
            exact_keys(part, {"slot", "marker", "role"}, "CONTRACT.structure", part_location)
            text_value(part["slot"], "CONTRACT.structure", f"{part_location}.slot", 80)
            require(re.fullmatch(r"[a-z][a-z0-9_]*", part["slot"]) is not None,
                    "CONTRACT.structure", f"{part_location}.slot must be an English data identifier")
            text_value(part["marker"], "CONTRACT.structure", f"{part_location}.marker", 80)
            text_value(part["role"], "CONTRACT.structure", f"{part_location}.role")
            slots.append(part["slot"])
        require(len(slots) == len(set(slots)), "CONTRACT.structure", f"{location}.structure slots must be unique")
        if identifier == "bestimmtes-integral":
            require(set(slots) == {"lower_limit", "upper_limit", "integrand", "differential"},
                    "ANATOMY", f"{location} must explain all four integral slots")
    else:
        exact_keys(block, {"identity", "meaning_rule", "contexts"}, "CONTRACT.named_symbol",
                   f"{location}.named_symbol")
        text_value(block["identity"], "CONTRACT.named_symbol", f"{location}.named_symbol.identity")
        text_value(block["meaning_rule"], "CONTRACT.named_symbol", f"{location}.named_symbol.meaning_rule")
        require(isinstance(block["contexts"], list) and 1 <= len(block["contexts"]) <= 5,
                "CONTRACT.named_symbol", f"{location}.named_symbol.contexts must contain 1..5 contexts")
        for index, context in enumerate(block["contexts"]):
            context_location = f"{location}.named_symbol.contexts[{index}]"
            exact_keys(context, {"context", "meaning"}, "CONTRACT.named_symbol", context_location)
            text_value(context["context"], "CONTRACT.named_symbol", f"{context_location}.context")
            text_value(context["meaning"], "CONTRACT.named_symbol", f"{context_location}.meaning")
    if "notes" in content:
        validate_notes(content["notes"], identifier, locale)


def file_digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def verify_manifest(path):
    count = 0
    for line in path.read_text().splitlines():
        if not line.strip():
            continue
        digest, relative = line.split("  ", 1)
        target = ROOT / relative
        require(target.is_file(), "PROTECTED", f"missing protected file: {relative}")
        require(file_digest(target) == digest, "PROTECTED", f"protected file changed: {relative}")
        count += 1
    return count


def verify_old_deliveries():
    for relative, digest in REQUIRED_HANDOFF_HASHES.items():
        target = ROOT / relative
        require(target.is_file() and file_digest(target) == digest, "HANDOFF",
                f"handoff checksum differs: {relative}")
    original_count = verify_manifest(ROOT / "verification-48/original.sha256")
    delivery_count = verify_manifest(ROOT / "verification-48/delivery.sha256")
    require((original_count, delivery_count) == (82, 41), "PROTECTED", "legacy manifests have unexpected coverage")
    return original_count + delivery_count


def load_sources():
    symbols = read_json(ROOT / "symbole-v3.json")["symbole"]
    classes = read_json(ROOT / "klassen-v2.json")["klassen"]
    return {row["id"]: row for row in symbols}, {row["id"]: row for row in classes}


def derive_classification(symbol, classes):
    class_rows = []
    for class_id in symbol["class_ids"]:
        require(class_id in classes, "CLASSIFICATION", f"{symbol['id']} references unknown class: {class_id}")
        class_rows.append(classes[class_id])
    stages = [row for row in class_rows if row.get("axis") == "stufe"]
    require(len(stages) == 1, "CLASSIFICATION", f"{symbol['id']} must derive exactly one stage")
    topics = [row for row in class_rows if row.get("art") == "fach" and row.get("parent_id") is not None]
    notation = [row for row in class_rows if row.get("art") == "notation"]
    require(bool(topics) or bool(notation), "CLASSIFICATION", f"{symbol['id']} derives neither topic nor notation")
    return {"stage": stages[0], "topics": topics, "notation": notation}


def sentence_count(value):
    return len(re.findall(r"[.!?](?=\s|$)", value))


def flatten_strings(value):
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        result = []
        for item in value.values():
            result.extend(flatten_strings(item))
        return result
    if isinstance(value, list):
        result = []
        for item in value:
            result.extend(flatten_strings(item))
        return result
    return []


def validate_document(document):
    exact_keys(document, {"contract_version", "locales", "samples"}, "DOCUMENT", "prototype")
    require(document["contract_version"] == "explanation-formats-v2-draft", "DOCUMENT",
            "unexpected contract_version")
    require(document["locales"] == list(LOCALES), "DOCUMENT", "locales must be exactly de and en")
    require(isinstance(document["samples"], list) and len(document["samples"]) == 5, "COUNT",
            f"expected exactly 5 visible samples, got {len(document['samples']) if isinstance(document['samples'], list) else 'non-list'}")
    symbols, classes = load_sources()
    seen = []
    classifications = {}
    lengths = {locale: {} for locale in LOCALES}
    for sample in document["samples"]:
        identifier = sample.get("symbol_id") if isinstance(sample, dict) else "unknown"
        exact_keys(sample, {"symbol_id", "explanation_kind", "format_reason", "content", "speech"},
                   "ENTRY", identifier)
        text_value(identifier, "ENTRY", "symbol_id", 100)
        require(identifier in EXPECTED_KINDS, "COUNT", f"unexpected visible sample: {identifier}")
        require(identifier not in seen, "COUNT", f"duplicate visible sample: {identifier}")
        seen.append(identifier)
        kind = sample["explanation_kind"]
        require(isinstance(kind, str) and kind in set(EXPECTED_KINDS.values()), "KIND",
                f"{identifier} has unknown explanation_kind: {kind}")
        require(kind == EXPECTED_KINDS[identifier], "KIND",
                f"{identifier} must use {EXPECTED_KINDS[identifier]}, got {kind}")
        require(identifier in symbols, "SOURCE", f"missing source symbol: {identifier}")
        classification = derive_classification(symbols[identifier], classes)
        classifications[identifier] = classification
        exact_keys(sample["format_reason"], set(LOCALES), "REASON", f"{identifier}.format_reason")
        exact_keys(sample["content"], set(LOCALES), "LOCALES", f"{identifier}.content")
        exact_keys(sample["speech"], set(LOCALES), "LOCALES", f"{identifier}.speech")
        for locale in LOCALES:
            reason = sample["format_reason"][locale]
            text_value(reason, "REASON", f"{identifier}.format_reason.{locale}", 360)
            require(1 <= sentence_count(reason) <= 2, "REASON",
                    f"{identifier}.format_reason.{locale} must contain 1..2 sentences")
            validate_content(identifier, locale, kind, sample["content"][locale])
            validate_speech(identifier, locale, sample["speech"][locale])
            visible_strings = visible_copy(sample["content"][locale], kind)
            speech_strings = flatten_strings(sample["speech"][locale])
            lengths[locale][identifier] = {
                "visible_characters": sum(len(value) for value in visible_strings),
                "speech_characters": sum(len(value) for value in speech_strings),
                "summary_characters": len(sample["content"][locale]["summary"]),
                "old_visible_characters": sum(len(value) for key, value in
                    symbols[identifier]["explanation_parts"][locale].items() if key != "example_latex"),
            }
        if kind == "structure":
            signatures = [[(part["slot"], part["marker"]) for part in sample["content"][locale][kind]["parts"]]
                          for locale in LOCALES]
            require(signatures[0] == signatures[1], "LOCALES", f"{identifier} structure slots or markers differ between de/en")
    require(set(seen) == set(EXPECTED_KINDS), "COUNT", "visible sample set is incomplete")
    return {"classifications": classifications, "lengths": lengths, "symbols": symbols, "classes": classes}


def visible_copy(content, kind):
    """Count authored learner copy, excluding identifiers, headings and LaTeX."""
    values = [content["summary"]]
    block = content[kind]
    if kind == "structure":
        values += [block["layout"], block["composition"]]
        values += [part[field] for part in block["parts"] for field in ("marker", "role")]
    else:
        values += flatten_strings(block)
    values += list(content.get("notes", {}).values())
    return values


CONTENT_LABELS = {
    "de": {
        "operator": ("Eingaben", "Handlung", "Ergebnis"),
        "relation": ("Linke Rolle", "Rechte Rolle", "Behauptung", "Wahrheitsbedingung"),
        "modifier": ("Position", "Grundausdruck", "Wirkung"),
        "layout": "Anordnung",
        "parts": "Teile und Plätze",
        "composition": "Zusammenspiel",
        "identity": "Identität",
        "meaning_rule": "Bedeutungsregel",
        "contexts": "Kontexte",
        "notes": "Optionale Quereigenschaft",
        "no_topics": "Keine Themenklasse; Notation",
        "speech": "Sprachvertrag, getrennt vom sichtbaren Text",
        "reason": "Warum diese Form",
        "topic": "Thema", "stage": "Stufe",
        "ambiguity": "Mehrdeutigkeit", "variants": "Andere Verwendung",
        "confusion": "Nicht verwechseln", "later_use": "Später",
    },
    "en": {
        "operator": ("Inputs", "Action", "Output"),
        "relation": ("Left role", "Right role", "Claim", "Truth condition"),
        "modifier": ("Position", "Base expression", "Effect"),
        "layout": "Layout",
        "parts": "Parts and slots",
        "composition": "Composition",
        "identity": "Identity",
        "meaning_rule": "Meaning rule",
        "contexts": "Contexts",
        "notes": "Optional cross-cutting property",
        "no_topics": "No topic class; notation",
        "speech": "Speech contract, separate from visible copy",
        "reason": "Why this form",
        "topic": "Topic", "stage": "Stage",
        "ambiguity": "Ambiguity", "variants": "Other use",
        "confusion": "Do not confuse", "later_use": "Later",
    },
}

REVIEW_COMPARISON = {
    "plus": (
        "Welche Zahlen gehen hinein, und was bekomme ich heraus?",
        "Eingabe, Zusammenzählen und Ergebnis stehen in drei kurzen Zeilen.",
        "Der allgemeine Absatz und das positive Vorzeichen entfallen; die Vektor-Leiter ist verkürzt. Sprechen liegt separat.",
    ),
    "element-von": (
        "Was behauptet das Zeichen, und wann ist die Aussage wahr?",
        "Die Rollen sind getrennt; 3 und 2,5 zeigen einen wahren und einen falschen Fall.",
        "Die Bemerkung zur Anzahl der Elemente entfällt. Die Abgrenzung zu ⊂ bleibt, einschließlich Mengen als Elementen.",
    ),
    "bestimmtes-integral": (
        "Wo gehören Grenzen, Integrand und Differential hin?",
        "Vier beschriftete Plätze bilden die Anatomie; danach wird ihr Zusammenspiel erklärt.",
        "Die Herkunft des langen S entfällt. Die Warnung vor dx als gewöhnlichem Produkt bleibt. Sprechen liegt separat.",
    ),
    "index": (
        "Wo sitzt die Kennung, und was verändert sie an x?",
        "Position, Grundzeichen und Auswahlwirkung sind einzeln auffindbar.",
        "Der Exkurs über zufällig gleiche Werte entfällt; Multiplikation und Hochzahl bleiben als Abgrenzung.",
    ),
    "zeta": (
        "Ist die Bedeutung des Buchstabens schon festgelegt?",
        "Feste Identität und kontextabhängige Bedeutung sind getrennt; Funktion und Variable stehen als zwei Kontexte daneben.",
        "Der Beispielsatz ‚Zeta von s‘ wird nicht als Zeichenname übernommen. Der Sprachblock nennt den Buchstaben ‚Zeta‘.",
    ),
}


def compose_new_markdown(sample, locale):
    content = sample["content"][locale]
    kind = sample["explanation_kind"]
    labels = CONTENT_LABELS[locale]
    sections = [f"**{content['summary']}**", f"$$\n{content['example_latex']}\n$$"]
    block = content[kind]
    if kind in KIND_FIELDS:
        for field, label in zip(KIND_FIELDS[kind], labels[kind]):
            sections.append(f"**{label}:** {block[field]}")
    elif kind == "structure":
        sections.append(f"**{labels['layout']}:** {block['layout']}")
        parts = "\n".join(f"- **{part['marker']}:** {part['role']}" for part in block["parts"])
        sections.append(f"**{labels['parts']}:**\n\n{parts}")
        sections.append(f"**{labels['composition']}:** {block['composition']}")
    else:
        sections.append(f"**{labels['identity']}:** {block['identity']}")
        sections.append(f"**{labels['meaning_rule']}:** {block['meaning_rule']}")
        contexts = "\n".join(f"- **{item['context']}:** {item['meaning']}" for item in block["contexts"])
        sections.append(f"**{labels['contexts']}:**\n\n{contexts}")
    if "notes" in content:
        sections.extend(f"**{labels[name]}:** {value}" for name, value in content["notes"].items())
    return "\n\n".join(sections)


def render_items(items, include_css=False):
    command = ["node", str(ROOT / "render_explanations.mjs")]
    if include_css:
        command.append("--css")
    result = subprocess.run(command, cwd=ROOT, input=json.dumps(items), text=True,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    require(result.returncode == 0, "RENDERER", result.stderr.strip() or result.stdout.strip())
    rendered = json.loads(result.stdout)
    for item in rendered["items"]:
        require(item["ok"], item.get("code", "RENDERER"),
                f"{item['id']}.{item['locale']}: {item.get('error', '')}")
    return rendered


def speech_summary(speech):
    mode = speech["mode"]
    if mode in {"name", "pattern"}:
        primary = speech["primary"]
        alternatives = "; ".join(speech["alternatives"]) or "—"
        test = speech["test"]["spoken"]
        return mode, primary, alternatives, test
    if mode == "contextual":
        return mode, " / ".join(item["primary"] for item in speech["readings"]), "—", "; ".join(
            item["spoken"] for item in speech["tests"])
    return mode, "∅", "—", "∅"


def build_sample(document, validated):
    items = []
    source_symbols = validated["symbols"]
    for sample in document["samples"]:
        symbol = source_symbols[sample["symbol_id"]]
        for locale in LOCALES:
            items.append({
                "id": sample["symbol_id"] + "-old",
                "locale": locale,
                "latex": symbol["latex"],
                "example": symbol["explanation_parts"][locale]["example_latex"],
                "markdown": symbol["explanation"][locale],
            })
            items.append({
                "id": sample["symbol_id"] + "-new",
                "locale": locale,
                "latex": symbol["latex"],
                "example": sample["content"][locale]["example_latex"],
                "markdown": compose_new_markdown(sample, locale),
            })
    rendered = render_items(items, include_css=True)
    rendered_html = {(item["id"], item["locale"]): item["html"] for item in rendered["items"]}
    escape = html.escape
    cards = []
    navigation = []
    for number, sample in enumerate(document["samples"], 1):
        identifier = sample["symbol_id"]
        symbol = source_symbols[identifier]
        classification = validated["classifications"][identifier]
        stage = classification["stage"]["label"]
        topics = {
            locale: "; ".join(row["label"][locale] for row in classification["topics"])
            or CONTENT_LABELS[locale]["no_topics"] for locale in LOCALES
        }
        navigation.append(f'<a href="#{identifier}">{number:02d} · {escape(symbol["label"]["de"])}</a>')
        language_rows = []
        for locale, language in (("de", "Deutsch"), ("en", "English")):
            mode, primary, alternatives, test = speech_summary(sample["speech"][locale])
            language_rows.append(
                f'<div class="language-row" lang="{locale}" data-locale="{locale}">'
                f'<div class="language-heading"><span>{language}</span><span>{CONTENT_LABELS[locale]["topic"]}: {escape(topics[locale])}</span>'
                f'<span>{CONTENT_LABELS[locale]["stage"]}: {escape(stage[locale])}</span></div>'
                f'<div class="versions"><article class="version old-version"><div class="version-label">'
                f'{"Alte Einheitsform · structured-v1" if locale == "de" else "Old uniform form · structured-v1"}'
                f'</div>{rendered_html[identifier + "-old", locale]}</article>'
                f'<article class="version new-version"><div class="version-label">'
                f'{"Neuer Typvertrag" if locale == "de" else "New typed contract"} · {sample["explanation_kind"]}'
                f'</div>{rendered_html[identifier + "-new", locale]}'
                f'<details class="speech-contract"><summary>{CONTENT_LABELS[locale]["speech"]}</summary>'
                f'<dl><dt>mode</dt><dd>{escape(mode)}</dd><dt>primary</dt><dd>{escape(primary)}</dd>'
                f'<dt>alternatives</dt><dd>{escape(alternatives)}</dd><dt>test</dt><dd>{escape(test)}</dd></dl>'
                f'</details></article></div>'
                f'<p class="reason"><strong>{CONTENT_LABELS[locale]["reason"]}:</strong> '
                f'{escape(sample["format_reason"][locale])}</p></div>'
            )
        change = REVIEW_COMPARISON[identifier]
        cards.append(
            f'<section id="{identifier}" class="sample-card" data-symbol-id="{identifier}" '
            f'data-kind="{sample["explanation_kind"]}" data-stage-id="{classification["stage"]["id"]}">'
            f'<header class="card-header"><div><span class="card-number">{number:02d} / 05</span>'
            f'<h2>{escape(symbol["label"]["de"])} <span>{escape(symbol["label"]["en"])}</span></h2></div>'
            f'<span class="kind">{sample["explanation_kind"]}</span></header>'
            f'<div class="change-map"><span><b>Verständnisfrage:</b> {escape(change[0])}</span>'
            f'<span><b>Neu geordnet oder ergänzt:</b> {escape(change[1])}</span>'
            f'<span><b>Weggelassen oder ausgelagert:</b> {escape(change[2])}</span></div>'
            + "".join(language_rows) + "</section>"
        )
    css = """
*{box-sizing:border-box}html{scroll-behavior:smooth}body{margin:0;background:#f2efe7;color:#1e2c32;font:16px/1.62 Georgia,serif}
.page-header,nav,main{max-width:1320px;margin:auto;padding:28px}.page-header{padding-top:56px}.eyebrow,.version-label,.card-number,.kind,.language-heading,.change-map,nav,details{font-family:system-ui,sans-serif}
.eyebrow{font-size:12px;letter-spacing:.12em;color:#426963}.page-header h1{font-size:44px;line-height:1.08;font-weight:500;margin:12px 0;max-width:880px}.page-header p{max-width:880px}.notice{border-left:4px solid #c58a45;background:#fff8e9;padding:12px 16px}
nav{display:flex;flex-wrap:wrap;gap:10px 22px;padding-top:10px}a{color:#25615d;text-decoration:none}a:hover{text-decoration:underline}.sample-card{scroll-margin-top:18px;background:#fff;border:1px solid #d9d7cf;border-radius:14px;margin:0 0 34px;overflow:hidden}.card-header{display:flex;align-items:center;justify-content:space-between;padding:24px 28px 16px}.card-number{font-size:12px;color:#647478}.card-header h2{font:600 25px/1.25 system-ui,sans-serif;margin:7px 0 0}.card-header h2 span{font-weight:400;color:#65747a;margin-left:8px}.kind{border:1px solid #7aa19a;background:#edf7f4;border-radius:999px;padding:7px 12px;font-size:13px}.change-map{display:grid;grid-template-columns:repeat(3,1fr);gap:12px;background:#1f3c3a;color:#eff8f4;padding:14px 28px;font-size:12px}.change-map span{border-left:2px solid #82aaa2;padding-left:10px}
.language-row{padding:26px 28px}.language-row+.language-row{border-top:5px solid #f2efe7}.language-heading{display:flex;gap:16px;flex-wrap:wrap;color:#50666a;font-size:12px;text-transform:uppercase;letter-spacing:.04em;margin-bottom:12px}.language-heading span:first-child{color:#1f3c3a;font-weight:700}.versions{display:grid;grid-template-columns:1fr 1fr;gap:20px}.version{min-width:0;border:1px solid #deded8;border-radius:10px;padding:22px}.old-version{background:#fbfaf7}.new-version{background:#f5fbf9;border-color:#bfd8d2}.version-label{font-size:12px;font-weight:700;letter-spacing:.04em;color:#52676b;border-bottom:1px solid #dde2df;padding-bottom:11px;margin-bottom:17px}.catalog-markdown>p:first-child{font-size:18px;line-height:1.45}.catalog-markdown p{margin:0 0 14px}.catalog-markdown ul{padding-left:22px}.katex-display{overflow-x:auto;overflow-y:hidden;padding:9px 0;margin:5px 0 17px}.speech-contract{border-top:1px dashed #a9c4be;margin-top:18px;padding-top:12px;font-size:13px}.speech-contract summary{cursor:pointer;color:#2d625d}.speech-contract dl{display:grid;grid-template-columns:90px 1fr;gap:5px 10px;margin:10px 0 0}.speech-contract dt{font-weight:700}.speech-contract dd{margin:0;overflow-wrap:anywhere}.reason{font-size:14px;background:#f4f1e9;margin:16px 0 0;padding:12px 15px;border-radius:8px}
@media(max-width:850px){.page-header h1{font-size:34px}.versions,.change-map{grid-template-columns:1fr}.card-header{align-items:flex-start;gap:12px}.language-row,.card-header{padding-left:18px;padding-right:18px}}
@media print{body{background:#fff}.page-header,nav,main{padding:10px}nav{display:none}.sample-card{break-before:page;border-radius:0}.versions{gap:10px}.speech-contract{display:none}}
"""
    return (
        '<!doctype html><html lang="de"><head><meta charset="utf-8"><meta name="viewport" '
        'content="width=device-width, initial-scale=1"><title>Stichprobe 48a · fünf Erklärungsformen</title><style>'
        + rendered["css"] + css + '</style></head><body><header class="page-header">'
        '<div class="eyebrow">AI MATH TUTOR · AUFTRAG 48A · ENTSCHEIDUNGSVORLAGE</div>'
        '<h1>Fünf Zeichen. Fünf verschiedene Verständnisfragen.</h1>'
        '<p>Jede Karte stellt die unveränderte Einheitsform aus Auftrag 48 dem neuen typabhängigen Vertrag gegenüber. '
        'Deutsch und Englisch verwenden dieselbe fachliche Aussage, aber eigenständige Formulierungen.</p>'
        '<p class="notice"><strong>Entwurfsstatus:</strong> Diese Stichprobe ersetzt weder V3 noch '
        '<code>ERKLAERUNGSFORM.md</code>. Lino entscheidet Form annehmen, ändern oder verwerfen.</p></header>'
        '<nav aria-label="Die fünf Probesymbole">' + "".join(navigation) + '</nav><main>'
        + "".join(cards) + '</main></body></html>'
    ).encode()


class SampleInventory(HTMLParser):
    def __init__(self):
        super().__init__()
        self.symbols = []
        self.locales = []
        self.formulas = 0
        self.old_versions = 0
        self.new_versions = 0

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        classes = set(attributes.get("class", "").split())
        if tag in {"script", "iframe", "img", "link"}:
            fail("SAMPLE", f"unexpected resource element: {tag}")
        if "sample-card" in classes:
            self.symbols.append(attributes.get("data-symbol-id"))
        if "language-row" in classes:
            self.locales.append(attributes.get("data-locale"))
        if "katex-display" in classes:
            self.formulas += 1
        if "old-version" in classes:
            self.old_versions += 1
        if "new-version" in classes:
            self.new_versions += 1


def verify_sample(expected):
    require(SAMPLE_PATH.is_file(), "SAMPLE", "sample-48a.html is missing; run with --write-sample")
    actual = SAMPLE_PATH.read_bytes()
    require(actual == expected, "SAMPLE", "sample-48a.html differs from the deterministic build")
    raw = actual.decode()
    parser = SampleInventory()
    parser.feed(raw)
    require(parser.symbols == list(EXPECTED_KINDS), "SAMPLE", "visible sample inventory differs")
    require(parser.locales.count("de") == 5 and parser.locales.count("en") == 5, "SAMPLE",
            "each visible sample must contain de and en")
    require(parser.formulas == 20, "SAMPLE", f"expected 20 rendered formulae, got {parser.formulas}")
    require(parser.old_versions == 10 and parser.new_versions == 10, "SAMPLE",
            "old/new comparison columns are incomplete")
    require("http://" not in raw and "https://" not in raw and "katex-error" not in raw, "SAMPLE",
            "sample must be offline and free of render errors")


def summarize_metrics(document, validated, rendered_count, protected_count):
    visible = [row["visible_characters"] for locale in LOCALES for row in validated["lengths"][locale].values()]
    summaries = [row["summary_characters"] for locale in LOCALES for row in validated["lengths"][locale].values()]
    return {
        "visible_samples": len(document["samples"]),
        "kinds": {sample["symbol_id"]: sample["explanation_kind"] for sample in document["samples"]},
        "stages": {identifier: value["stage"]["id"] for identifier, value in validated["classifications"].items()},
        "topics": {identifier: [row["id"] for row in value["topics"]]
                   for identifier, value in validated["classifications"].items()},
        "speech_modes_in_visible_sample": sorted({sample["speech"][locale]["mode"]
                                                   for sample in document["samples"] for locale in LOCALES}),
        "lengths": {
            "visible_characters": {"min": min(visible), "median": statistics.median(visible), "max": max(visible)},
            "summary_characters": {"min": min(summaries), "median": statistics.median(summaries), "max": max(summaries)},
            "by_locale_and_symbol": validated["lengths"],
        },
        "rendered_formulae": rendered_count,
        "protected_legacy_files": protected_count,
    }


def run_legacy_matrix():
    """Run the mandated legacy command and restore its generated run logs."""
    verify_old_deliveries()
    evidence = ROOT / "verification-48a"
    evidence.mkdir(exist_ok=True)
    names = set()
    for manifest in ("verification-48/original.sha256", "verification-48/delivery.sha256"):
        names.update(line.split("  ", 1)[1] for line in (ROOT / manifest).read_text().splitlines() if line)
        names.add(manifest)
    before = {name: (ROOT / name).read_bytes() for name in names}
    manifest_text = "".join(f"{hashlib.sha256(data).hexdigest()}  {name}\n" for name, data in sorted(before.items()))
    (evidence / "legacy-before.sha256").write_text(manifest_text)
    with tempfile.TemporaryDirectory(prefix="legacy-backup-48a-", dir=ROOT) as scratch:
        for name, data in before.items():
            backup = Path(scratch) / name
            backup.parent.mkdir(parents=True, exist_ok=True)
            backup.write_bytes(data)
        try:
            for label, command in (
                ("v2", [sys.executable, "-B", "pruefe-v2.py"]),
                ("matrix48", [sys.executable, "-B", "verify_explanations.py"]),
            ):
                result = subprocess.run(command, cwd=ROOT, text=True,
                                        stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
                (evidence / f"final-{label}.txt").write_text(result.stdout + f"\nEXIT={result.returncode}\n")
                print(f"LEGACY {label}: exit={result.returncode}", flush=True)
                require(result.returncode == 0, "LEGACY", result.stdout.strip())
            for name in ("final-tests.txt", "final-v3.txt", "final-metrics.json"):
                (evidence / ("legacy-" + name)).write_bytes((ROOT / "verification-48" / name).read_bytes())
        finally:
            changed = []
            for name, data in before.items():
                if not (ROOT / name).is_file() or (ROOT / name).read_bytes() != data:
                    changed.append(name)
                    (ROOT / name).write_bytes(data)
            (evidence / "restored-legacy-logs.json").write_text(json.dumps(changed, indent=2) + "\n")
            check = subprocess.run(["shasum", "-a", "256", "-c", str(evidence / "legacy-before.sha256")],
                                   cwd=ROOT, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            (evidence / "legacy-restoration.txt").write_text(check.stdout + f"\nEXIT={check.returncode}\n")
            require(check.returncode == 0, "RESTORATION", check.stdout)
    print(f"PASS: legacy matrix; {len(before)} files restored and verified with shasum -c.")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--candidate", type=Path)
    parser.add_argument("--write-sample", action="store_true")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--legacy-matrix", action="store_true")
    args = parser.parse_args()
    try:
        if args.legacy_matrix:
            require(not (args.candidate or args.write_sample or args.json), "CLI", "--legacy-matrix must be used alone")
            run_legacy_matrix()
            return 0
        require(not (args.candidate and args.write_sample), "CLI", "candidate validation must not write the sample")
        protected_count = verify_old_deliveries()
        path = args.candidate or PROTOTYPE_PATH
        document = read_json(path)
        validated = validate_document(document)
        expected_sample = build_sample(document, validated)
        if args.candidate:
            metrics = summarize_metrics(document, validated, 20, protected_count)
        else:
            if args.write_sample:
                SAMPLE_PATH.write_bytes(expected_sample)
            verify_sample(expected_sample)
            metrics = summarize_metrics(document, validated, 20, protected_count)
        if args.json:
            print(json.dumps(metrics, ensure_ascii=False, indent=2))
        else:
            print("PASS: 5 visible samples, 5 distinct contracts, de/en complete; stages and topics derived from class_ids.")
            print(f"PASS: speech union supports name/pattern/contextual/silent; {metrics['rendered_formulae']} formulae rendered offline.")
            print(f"PASS: {protected_count} legacy delivery checks plus 7 handoff checks unchanged.")
    except (ContractError, OSError) as error:
        print(f"FAIL {error}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
