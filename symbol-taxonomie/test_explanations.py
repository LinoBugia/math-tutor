"""Reproducible contract probes against disposable candidates, never the delivery."""

import copy
import hashlib
import json
import re
import subprocess
import sys
import tempfile
import unittest
from html.parser import HTMLParser
from pathlib import Path

from explanations import ROOT, build_bytes, compose, read, render_check, rules, validate, verify_originals

EVIDENCE = ROOT / "verification-48"


class ExplanationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw = (ROOT / "symbole-v3.json").read_bytes()
        cls.document = read(ROOT / "symbole-v3.json")
        cls.config = rules()
        cls.classes = {c["id"]: c for c in read(ROOT / "klassen-v2.json")["klassen"]}
        cls.probes = []

    @classmethod
    def tearDownClass(cls):
        assert (ROOT / "symbole-v3.json").read_bytes() == cls.raw
        count = verify_originals()
        (EVIDENCE / "negative-probes.json").write_text(json.dumps(cls.probes, ensure_ascii=False, indent=2) + "\n")
        print(f"UNCHANGED: V3 sha256={hashlib.sha256(cls.raw).hexdigest()}; {count} protected files; all candidates removed.")

    def candidate(self):
        document = copy.deepcopy(self.document)
        return document, {s["id"]: s for s in document["symbole"]}

    def refresh(self, symbol):
        symbol["explanation"] = {loc: compose(symbol, loc, self.classes, self.config) for loc in ("de", "en")}

    def rejects(self, name, document, expected, raw=None):
        with tempfile.TemporaryDirectory(prefix="probe-", dir=EVIDENCE) as scratch:
            candidate = Path(scratch) / "candidate.json"
            candidate.write_bytes(raw if raw is not None else (json.dumps(document, ensure_ascii=False, indent=2) + "\n").encode())
            result = subprocess.run([sys.executable, "-B", "pruefe-erklaerungen.py", "--candidate", str(candidate)],
                                    cwd=ROOT, text=True, capture_output=True)
        message = result.stdout.strip()
        self.probes.append({"name": name, "exit": result.returncode, "message": message})
        print(f"PROBE {name}: exit={result.returncode}; {message}")
        self.assertEqual(result.returncode, 1, result.stderr + result.stdout)
        self.assertIn("FAIL " + expected, message)
        self.assertEqual((ROOT / "symbole-v3.json").read_bytes(), self.raw)

    def test_baseline_and_deterministic_build(self):
        metrics = validate()
        self.assertEqual((metrics["structured"], metrics["legacy"], metrics["rendered"]), (25, 295, 50))
        self.assertEqual(build_bytes(), build_bytes())
        self.assertEqual(build_bytes(), self.raw)

    def test_circular_explanation_both_languages(self):
        for loc, text in (("de", "Ein Bruch ist ein Bruch, der zwei Zahlen miteinander verbindet."),
                          ("en", "A fraction is a fraction that connects two different numbers.")):
            with self.subTest(locale=loc):
                doc, rows = self.candidate()
                rows["bruch"]["explanation_parts"][loc]["summary"] = text
                self.refresh(rows["bruch"])
                self.rejects(f"circular-{loc}", doc, "CIRCULAR")

    def test_label_as_spoken_both_languages(self):
        for loc in ("de", "en"):
            with self.subTest(locale=loc):
                doc, rows = self.candidate()
                rows["plus"]["explanation_parts"][loc]["spoken"] = rows["plus"]["label"][loc]
                self.refresh(rows["plus"])
                self.rejects(f"spoken-label-{loc}", doc, "SPOKEN")

    def test_empty_spoken_both_languages(self):
        for loc in ("de", "en"):
            doc, rows = self.candidate()
            rows["index"]["explanation_parts"][loc]["spoken"] = ""
            self.refresh(rows["index"])
            self.rejects(f"spoken-empty-{loc}", doc, "PARTS")

    def test_broken_formula_both_languages(self):
        for loc in ("de", "en"):
            doc, rows = self.candidate()
            rows["bruch"]["explanation_parts"][loc]["example_latex"] = r"\frac{"
            self.refresh(rows["bruch"])
            self.rejects(f"broken-formula-{loc}", doc, "KATEX")

    def test_valid_formula_without_symbol_both_languages(self):
        for loc in ("de", "en"):
            doc, rows = self.candidate()
            rows["bruch"]["explanation_parts"][loc]["example_latex"] = "1+1=2"
            self.refresh(rows["bruch"])
            self.rejects(f"missing-symbol-{loc}", doc, "EXAMPLE.SYMBOL")

    def test_structural_near_misses(self):
        cases = [("element-von", r"x\int\mathbb{N}"), ("teilmenge", r"\{1\}\subseteq\{1,2\}"),
                 ("index", "x^i"), ("partielle-ableitung", r"\frac{f}{x}"),
                 ("bestimmtes-integral", r"\int f(x)\,\mathrm{d}x"), ("grad", r"90\circ"),
                 ("klammer-eckig", r"\text{[0,1]}")]
        for identifier, example in cases:
            with self.subTest(identifier=identifier):
                doc, rows = self.candidate()
                rows[identifier]["explanation_parts"]["en"]["example_latex"] = example
                self.refresh(rows[identifier])
                self.rejects(f"structure-{identifier}", doc, "EXAMPLE.SYMBOL")

    def test_hidden_symbol_is_rejected(self):
        doc, rows = self.candidate()
        rows["teilmenge"]["explanation_parts"]["de"]["example_latex"] = r"1+1=2\phantom{\subset}"
        self.refresh(rows["teilmenge"])
        self.rejects("hidden-symbol", doc, "KATEX")

    def test_near_duplicate_related_symbols_both_languages(self):
        for loc, name in (("de", "Parallel-Zeichen"), ("en", "Parallel sign")):
            doc, rows = self.candidate()
            source = copy.deepcopy(rows["senkrecht"]["explanation_parts"][loc])
            target = rows["parallel"]["explanation_parts"][loc]
            # Preserve genuine distinct readings and formulae; clone the meaning.
            for field in ("summary", "detail", "extension", "confusion"):
                target[field] = source[field]
            target["detail"] += f" ({name}.)"
            self.refresh(rows["parallel"])
            self.rejects(f"similarity-{loc}", doc, "SIMILARITY")
            self.assertIn("senkrecht / parallel", self.probes[-1]["message"])

    def test_topics_follow_assignment_and_class_label_both_languages(self):
        _, rows = self.candidate()
        for loc in ("de", "en"):
            symbol = copy.deepcopy(rows["plus"])
            previous = compose(symbol, loc, self.classes, self.config)
            symbol["class_ids"] = ["mengenlehre", "stufe-unterstufe"]
            following = compose(symbol, loc, self.classes, self.config)
            self.assertNotEqual(previous, following)
            self.assertIn(self.classes["mengenlehre"]["label"][loc], following)
            self.assertNotIn(self.classes["zahlen-und-rechenoperationen"]["label"][loc], following)
            modified_classes = copy.deepcopy(self.classes)
            modified_classes["mengenlehre"]["label"][loc] = "Renamed topic for test"
            self.assertIn("Renamed topic for test", compose(symbol, loc, modified_classes, self.config))
            self.assertEqual(symbol["explanation_parts"], rows["plus"]["explanation_parts"])
            print(f"TOPIC-FOLLOW {loc}: assignment and class label change update the generated line without authored edits.")

    def test_authored_topics_are_rejected(self):
        for loc in ("de", "en"):
            doc, rows = self.candidate()
            rows["plus"]["explanation_parts"][loc]["topics"] = "Manually typed topic"
            self.rejects(f"typed-topic-field-{loc}", doc, "PARTS")
            doc, rows = self.candidate()
            rows["plus"]["explanation"][loc] += " Manually typed topic"
            self.rejects(f"typed-topic-markdown-{loc}", doc, "ASSEMBLY")

    def test_missing_required_parts_and_language(self):
        for loc in ("de", "en"):
            doc, rows = self.candidate()
            del rows["bruch"]["explanation_parts"][loc]["detail"]
            self.rejects(f"missing-detail-{loc}", doc, "PARTS")
        doc, rows = self.candidate()
        del rows["bruch"]["explanation_parts"]["en"]
        self.rejects("missing-english", doc, "LOCALES")

    def test_length_limits(self):
        for loc in ("de", "en"):
            for size, text in (("short", "Tiny."), ("long", "x" * 601)):
                doc, rows = self.candidate()
                rows["bruch"]["explanation_parts"][loc]["detail"] = text
                self.refresh(rows["bruch"])
                self.rejects(f"length-{size}-{loc}", doc, "LENGTH")

    def test_protected_and_legacy_fields(self):
        for field, value in (("class_ids", ["mengenlehre", "stufe-unterstufe"]),
                             ("quelle", ["Invented source"]), ("latex", "-")):
            doc, rows = self.candidate()
            rows["plus"][field] = value
            self.rejects(f"protected-{field}", doc, "PROTECTED")
        doc, rows = self.candidate()
        rows["mal-kreuz"]["explanation"]["de"] += " Changed."
        self.rejects("legacy-text", doc, "LEGACY")
        self.rejects("protected-whitespace", None, "PROTECTED.BYTES", self.raw.replace(b'"id": "plus"', b'"id" : "plus"', 1))
        old_text = rows["mal-kreuz"]["explanation"]["en"]
        needle = json.dumps(old_text, ensure_ascii=False).encode()
        self.assertIn(needle, self.raw)
        self.rejects("legacy-whitespace", None, "LEGACY.BYTES", self.raw.replace(b'"en": ' + needle, b'"en" : ' + needle, 1))

    def test_markup_and_duplicate_json_are_rejected(self):
        doc, rows = self.candidate()
        rows["bruch"]["explanation_parts"]["en"]["detail"] += " <script>bad</script>"
        self.refresh(rows["bruch"])
        self.rejects("raw-html", doc, "MARKDOWN")
        self.rejects("duplicate-json-key", None, "JSON", self.raw.replace(b'"id": "plus"', b'"id": "plus", "id": "plus"', 1))

    def test_notation_topic_fallback_and_missing_class(self):
        _, rows = self.candidate()
        for identifier in ("zeta", "klammer-eckig"):
            for loc in ("de", "en"):
                self.assertIn(self.config["headings"][loc]["no_topics"], compose(rows[identifier], loc, self.classes, self.config))
        rows["plus"]["class_ids"] = ["missing-class"]
        with self.assertRaisesRegex(Exception, "TOPICS: Unknown class"):
            compose(rows["plus"], "en", self.classes, self.config)

    def test_real_renderer_keeps_expected_structure(self):
        _, rows = self.candidate()
        symbol = rows["bestimmtes-integral"]
        result = render_check([{"id": symbol["id"], "locale": "en", "latex": symbol["latex"],
                                "example": symbol["explanation_parts"]["en"]["example_latex"],
                                "markdown": symbol["explanation"]["en"]}])["items"][0]
        self.assertTrue(result["ok"])
        self.assertIn("<strong>" + symbol["explanation_parts"]["en"]["summary"], result["html"])
        self.assertIn("Spoken", result["html"])
        self.assertIn("Do not confuse with", result["html"])
        self.assertIn("Appears in", result["html"])
        self.assertNotIn("<script", result["html"])

    def test_sample_contains_all_translations_and_needs_no_network(self):
        class Inventory(HTMLParser):
            def __init__(self):
                super().__init__()
                self.sections = []
                self.languages = []
                self.formula_count = 0
                self.links = []

            def handle_starttag(self, tag, attrs):
                attributes = dict(attrs)
                if tag == "section":
                    self.sections.append(attributes["id"])
                if "lang" in attributes and tag != "html":
                    self.languages.append(attributes["lang"])
                if attributes.get("class") == "katex-display":
                    self.formula_count += 1
                if "href" in attributes:
                    self.links.append(attributes["href"])
                if tag in {"script", "iframe", "img", "link"}:
                    raise AssertionError(f"Unexpected resource element: {tag}")

        raw = (ROOT / "sample-48.html").read_text()
        parser = Inventory()
        parser.feed(raw)
        expected = {s["id"] for s in self.document["symbole"] if s["explanation_format"] == "structured-v1"}
        self.assertEqual(set(parser.sections), expected)
        self.assertEqual(len(parser.sections), 25)
        self.assertEqual(parser.languages.count("de"), 25)
        self.assertEqual(parser.languages.count("en"), 25)
        self.assertEqual(parser.formula_count, 50)
        self.assertEqual(set(parser.links), {"#" + identifier for identifier in expected})
        self.assertTrue(all(url.startswith("data:font/") for url in re.findall(r"url\(([^)]+)\)", raw)))
        self.assertNotIn("katex-error", raw)
        print("SAMPLE: 25 sections, 50 translations, 50 display formulae; embedded fonts, no external resources.")


if __name__ == "__main__":
    unittest.main(verbosity=2)
