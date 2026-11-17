"""Build and validate structured explanations without touching order 47 files."""

import collections
import difflib
import hashlib
import itertools
import json
import re
import statistics
import subprocess
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parent
FIELDS = {"explanation", "explanation_format", "explanation_parts"}
RECORD = re.compile(rb"^    \{\n.*?^    \}", re.M | re.S)
EXPLANATION = re.compile(rb'      "explanation": \{\n.*?^      \}', re.M | re.S)
ADDITIONS = re.compile(
    rb',\n      "explanation_format": "[^"\n]+"(?:,\n      "explanation_parts": \{\n.*?^      \})?',
    re.M | re.S,
)


class CheckError(Exception):
    """A violated explanation contract."""


def require(condition, code, message):
    if not condition:
        raise CheckError(f"{code}: {message}")


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, "JSON", f"Duplicate key: {key}")
        result[key] = value
    return result


def read(path):
    return json.loads(Path(path).read_bytes(), object_pairs_hook=unique_object)


def rules():
    result = read(ROOT / "explanation_rules.json")
    require(result["locales"] == ["de", "en"], "RULES", "Order 48 requires de and en")
    require(result["structured_count"] == 25, "RULES", "Order 48 requires exactly 25 symbols")
    require(0.5 <= result["similarity_threshold"] <= 0.95, "RULES", "Invalid similarity threshold")
    for name, (low, high) in result["lengths"].items():
        require(type(low) is int and type(high) is int and 0 < low <= high <= 3000,
                "RULES", f"Invalid length range: {name}")
    return result


def topic_text(symbol, locale, classes, config):
    """Resolve only leaf subject classes, in the preserved assignment order."""
    labels = []
    for key in symbol["class_ids"]:
        require(key in classes, "TOPICS", f"Unknown class: {key}")
        row = classes[key]
        if row.get("art") == "fach" and row.get("parent_id") is not None:
            label = row["label"].get(locale)
            require(isinstance(label, str) and bool(label.strip()), "TOPICS", f"Missing {locale} label: {key}")
            labels.append(label)
    if labels:
        return "; ".join(labels)
    require(any(classes[key].get("art") == "notation" for key in symbol["class_ids"]),
            "TOPICS", f"Neither topics nor notation: {symbol['id']}")
    return config["headings"][locale]["no_topics"]


def compose(symbol, locale, classes, config):
    """Generate all Markdown, including the topic line, from current data."""
    parts = symbol["explanation_parts"][locale]
    headings = config["headings"][locale]
    sections = [f"**{parts['summary']}**", f"*{headings['spoken']}:* {parts['spoken']}",
                f"$$\n{parts['example_latex']}\n$$", parts["detail"]]
    for key in ("extension", "confusion"):
        if key in parts:
            sections.append(f"**{headings[key]}:** {parts[key]}")
    sections.append(f"*{headings['topics']}:* {topic_text(symbol, locale, classes, config)}")
    return "\n\n".join(sections)


def indented(value):
    return json.dumps(value, ensure_ascii=False, indent=2).replace("\n", "\n      ")


def build_bytes(content=None):
    """Replace explanation spans only; leave all other bytes as supplied by V2."""
    if content is None:
        content = read(ROOT / "explanation_content.json")
    config = rules()
    classes = {c["id"]: c for c in read(ROOT / "klassen-v2.json")["klassen"]}
    source = (ROOT / "symbole-v2.json").read_bytes()
    ids = {s["id"] for s in json.loads(source)["symbole"]}
    require(set(content) <= ids, "BUILD", "Content contains unknown symbol IDs")
    require(len(content) == config["structured_count"], "BUILD", "Expected exactly 25 content records")

    def replace_record(match):
        block = match[0]
        symbol = json.loads(block)
        identifier = symbol["id"]
        if identifier in content:
            symbol["explanation_parts"] = content[identifier]
            markdown = {loc: compose(symbol, loc, classes, config) for loc in config["locales"]}
            replacement = ('      "explanation": ' + indented(markdown)
                           + ',\n      "explanation_format": "structured-v1"'
                           + ',\n      "explanation_parts": ' + indented(content[identifier])).encode()
            return EXPLANATION.sub(lambda _: replacement, block)
        return EXPLANATION.sub(lambda m: m[0] + b',\n      "explanation_format": "legacy"', block)

    return RECORD.sub(replace_record, source)


def normalized(text):
    text = unicodedata.normalize("NFKD", text.casefold().replace("ß", "ss"))
    return " ".join(re.findall(r"[a-z0-9]+", "".join(c for c in text if not unicodedata.combining(c))))


def label_terms(label, config):
    text = normalized(label)
    # German compounds otherwise hide their core word from a token comparison.
    text = re.sub(r"zeichen\b", "", text)
    terms = [text] + [word for word in text.split() if len(word) >= 4]
    return {term.strip() for term in terms if term.strip() and term not in config["label_stopwords"]}


def similarity(symbols, config):
    """Compare authored meaning only; exclude generated topics and fixed headings."""
    measurements = {}
    for locale in config["locales"]:
        names = set().union(*(label_terms(s["label"][locale], config) for s in symbols))

        def body(symbol):
            parts = symbol["explanation_parts"][locale]
            result = normalized(" ".join(parts.get(k, "") for k in ("summary", "detail", "extension", "confusion")))
            for name in sorted(names, key=len, reverse=True):
                result = re.sub(r"\b" + re.escape(name) + r"\b", " symbol ", result)
            return " ".join(result.split())

        texts = {s["id"]: body(s) for s in symbols}
        scores = []
        for first, second in itertools.combinations(texts, 2):
            score = difflib.SequenceMatcher(None, texts[first], texts[second], autojunk=False).ratio()
            scores.append({"first": first, "second": second, "score": round(score, 6)})
        ordered = sorted(scores, key=lambda x: x["score"], reverse=True)
        values = sorted(x["score"] for x in ordered)
        measurements[locale] = {"pairs": len(scores), "median": statistics.median(values),
                                "p95": values[int(0.95 * (len(values) - 1))], "maximum": ordered[0],
                                "findings": [x for x in ordered if x["score"] >= config["similarity_threshold"]]}
    return measurements


def render_check(items):
    result = subprocess.run(["node", str(ROOT / "render_explanations.mjs")], input=json.dumps(items),
                            text=True, capture_output=True, cwd=ROOT)
    require(result.returncode == 0, "RENDERER", result.stderr.strip() or result.stdout.strip())
    return json.loads(result.stdout)


def verify_originals():
    lines = (ROOT / "verification-48/original.sha256").read_text().splitlines()
    for line in lines:
        digest, name = line.split("  ", 1)
        path = ROOT / name
        require(path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest() == digest,
                "ORIGINAL", f"Protected file changed: {name}")
    return len(lines)


def validate(path=None, check_content=True):
    config = rules()
    original_count = verify_originals()
    path = path or ROOT / "symbole-v3.json"
    raw = Path(path).read_bytes()
    document = read(path)
    old_raw = (ROOT / "symbole-v2.json").read_bytes()
    original = json.loads(old_raw)
    symbols = document["symbole"]
    old_symbols = original["symbole"]
    classes = {c["id"]: c for c in read(ROOT / "klassen-v2.json")["klassen"]}
    require([s["id"] for s in symbols] == [s["id"] for s in old_symbols], "PROTECTED", "Symbol inventory or order changed")
    require({k: v for k, v in document.items() if k != "symbole"}
            == {k: v for k, v in original.items() if k != "symbole"}, "PROTECTED", "Header metadata changed")
    structured = []
    lengths = collections.defaultdict(lambda: collections.defaultdict(list))
    for symbol, old in zip(symbols, old_symbols):
        key = symbol["id"]
        require({k: v for k, v in symbol.items() if k not in FIELDS}
                == {k: v for k, v in old.items() if k not in FIELDS}, "PROTECTED", f"Non-explanation fields changed: {key}")
        kind = symbol.get("explanation_format")
        require(kind in {config["legacy_format"], config["structured_format"]}, "FORMAT", f"Unknown format: {key}")
        if kind == config["legacy_format"]:
            require(set(symbol) == set(old) | {"explanation_format"} and symbol["explanation"] == old["explanation"],
                    "LEGACY", f"Legacy explanation changed: {key}")
            continue
        structured.append(symbol)
        require(set(symbol) == set(old) | {"explanation_format", "explanation_parts"}, "PARTS", f"Invalid fields: {key}")
        parts_by_locale = symbol["explanation_parts"]
        require(set(parts_by_locale) == set(config["locales"]) == set(symbol["explanation"]), "LOCALES", f"Missing or extra locale: {key}")
        for locale, parts in parts_by_locale.items():
            location = f"{key}.{locale}"
            required = {"summary", "spoken", "example_latex", "detail"}
            require(isinstance(parts, dict) and required <= set(parts), "PARTS", f"Missing required parts: {location}")
            require(set(parts) <= required | {"extension", "confusion"}, "PARTS", f"Unexpected authored field: {location}")
            for name, value in parts.items():
                require(isinstance(value, str) and bool(value.strip()) and value == value.strip(), "PARTS", f"Empty or untrimmed {location}.{name}")
            first = normalized(parts["summary"])
            for term in sorted(label_terms(symbol["label"][locale], config)):
                require(not re.search(r"\b" + re.escape(term) + r"\b", first), "CIRCULAR", f"{location}.summary uses its own label term '{term}'")
            require(normalized(parts["spoken"]) != normalized(symbol["label"][locale]), "SPOKEN", f"{location}.spoken equals label")
            for name, value in parts.items():
                low, high = config["lengths"][name]
                require(low <= len(value) <= high, "LENGTH", f"{location}.{name}: {len(value)} characters outside {low}..{high}")
                # Parts are plain text; the assembler alone owns Markdown syntax.
                if name != "example_latex":
                    require(not any(c in value for c in "\n\r*$`<>[]\\"), "MARKDOWN", f"Markup in plain-text part: {location}.{name}")
                lengths[locale][name].append(len(value))
            total = sum(map(len, parts.values()))
            low, high = config["lengths"]["authored_total"]
            require(low <= total <= high, "LENGTH", f"{location}: authored total {total} outside {low}..{high}")
            lengths[locale]["authored_total"].append(total)
            markdown = compose(symbol, locale, classes, config)
            require(markdown == compose(symbol, locale, classes, config), "DETERMINISM", location)
            require(symbol["explanation"][locale] == markdown, "ASSEMBLY", f"Generated Markdown differs: {location}")
            low, high = config["lengths"]["markdown_total"]
            require(low <= len(markdown) <= high, "LENGTH", f"{location}: Markdown length {len(markdown)} outside {low}..{high}")
            lengths[locale]["markdown_total"].append(len(markdown))
    require(len(structured) == 25, "COUNT", f"Expected 25 structured symbols, got {len(structured)}")
    order = read(ROOT / "explanation-order-v2.json")["symbols"]
    ranks = {x["symbol_id"]: x["rank"] for x in order}
    top45 = [s["id"] for s in structured if ranks[s["id"]] <= 45]
    topic_ids = {k for k, c in classes.items() if c.get("art") == "fach" and c.get("parent_id")}
    notation_only = [s["id"] for s in structured if not topic_ids.intersection(s["class_ids"])]
    require(len(top45) >= 8 and len(notation_only) >= 2, "SELECTION", "Missing top-45 or notation-only coverage")
    require(any("stufe-hoehere-mathematik" in s["class_ids"] for s in structured), "SELECTION", "Missing higher-mathematics symbol")
    require(any(s["id"] in {"plus", "gleich"} and all(s["explanation_parts"][loc].get("extension") for loc in config["locales"]) for s in structured), "SELECTION", "Missing upward ladder")
    selected = {s["id"]: s for s in structured}
    require({"element-von", "teilmenge"} <= set(selected), "SELECTION", "Missing both sides of the confusion pair")
    for identifier in ("element-von", "teilmenge"):
        require(all(selected[identifier]["explanation_parts"][loc].get("confusion") for loc in config["locales"]), "SELECTION", f"Missing confusion text: {identifier}")
    require(any(s["id"] in {"bestimmtes-integral", "summenzeichen", "partielle-ableitung"} for s in structured), "SELECTION", "Missing composite expression")
    # This separate raw-byte check catches escaping and formatting changes too.
    mask = lambda value: EXPLANATION.sub(b'      "explanation": {}', ADDITIONS.sub(b"", value))
    require(mask(raw) == mask(old_raw), "PROTECTED.BYTES", "Bytes outside explanation fields changed")
    old_blocks = {json.loads(m[0])["id"]: m[0] for m in RECORD.finditer(old_raw)}
    for match in RECORD.finditer(raw):
        symbol = json.loads(match[0])
        if symbol["explanation_format"] == config["legacy_format"]:
            require(ADDITIONS.sub(b"", match[0]) == old_blocks[symbol["id"]], "LEGACY.BYTES", f"Legacy record bytes changed: {symbol['id']}")
    measurements = similarity(structured, config)
    for locale, measurement in measurements.items():
        for finding in measurement["findings"]:
            raise CheckError(f"SIMILARITY: {locale}: {finding['first']} / {finding['second']} = {finding['score']:.6f} >= {config['similarity_threshold']}")
    items = [{"id": s["id"], "locale": loc, "latex": s["latex"], "example": s["explanation_parts"][loc]["example_latex"],
              "markdown": s["explanation"][loc]} for s in structured for loc in config["locales"]]
    rendering = render_check(items)
    for item in rendering["items"]:
        require(item["ok"], item.get("code", "KATEX"), f"{item['id']}.{item['locale']}: {item.get('error', '')}")
    if check_content:
        require(raw == build_bytes(), "BUILD", "V3 differs from deterministic content build")
    return {"symbols": len(symbols), "structured": len(structured), "legacy": len(symbols) - len(structured),
            "protected_files": original_count, "top45": top45, "notation_only": notation_only,
            "similarity": measurements, "lengths": {loc: {k: {"min": min(v), "median": statistics.median(v), "max": max(v)} for k, v in fields.items()} for loc, fields in lengths.items()},
            "confusion_count": {loc: sum("confusion" in s["explanation_parts"][loc] for s in structured) for loc in config["locales"]},
            "extension_count": {loc: sum("extension" in s["explanation_parts"][loc] for s in structured) for loc in config["locales"]},
            "katex_version": rendering["katex_version"], "rendered": len(rendering["items"])}
