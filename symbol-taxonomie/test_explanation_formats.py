"""Positive and destructive probes for the five-form draft contract."""

import copy
import hashlib
import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parent
SPEC = importlib.util.spec_from_file_location("explanation_formats", ROOT / "verify-explanation-formats.py")
FORMATS = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(FORMATS)


CONTEXTUAL_FIXTURE = {
    "mode": "contextual",
    "readings": [
        {
            "when": "The bars enclose one expression and denote its absolute value.",
            "primary": "absolute value of {value}",
            "alternatives": [],
            "roles": {"value": "enclosed expression"},
        },
        {
            "when": "The bar separates an event from a condition in a probability.",
            "primary": "{event} given {condition}",
            "alternatives": [],
            "roles": {"event": "event on the left", "condition": "condition on the right"},
        },
    ],
    "tests": [
        {
            "latex": r"\lvert x\rvert",
            "reading_index": 0,
            "values": {"value": "x"},
            "spoken": "absolute value of x",
        },
        {
            "latex": r"P(A\mid B)",
            "reading_index": 1,
            "values": {"event": "A", "condition": "B"},
            "spoken": "A given B",
        },
    ],
}

SILENT_FIXTURE = {
    "mode": "silent",
    "primary": None,
    "alternatives": [],
    "test": {"latex": r"a\,b", "spoken": ""},
}


class ExplanationFormatTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.prototype_bytes = FORMATS.PROTOTYPE_PATH.read_bytes()
        cls.sample_bytes = FORMATS.SAMPLE_PATH.read_bytes()
        cls.document = FORMATS.read_json(FORMATS.PROTOTYPE_PATH)
        cls.handoff_hashes = {
            name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest()
            for name in FORMATS.REQUIRED_HANDOFF_HASHES
        }
        cls.probes = []
        cls.delivery_before = {name: (ROOT / name).read_bytes() for name in (
            "EXPLANATION-FORMATS-V2-DRAFT.md", "explanation-format-prototype.json",
            "sample-48a.html", "verify-explanation-formats.py", "test_explanation_formats.py",
        )}

    @classmethod
    def tearDownClass(cls):
        assert FORMATS.PROTOTYPE_PATH.read_bytes() == cls.prototype_bytes
        assert FORMATS.SAMPLE_PATH.read_bytes() == cls.sample_bytes
        for name, digest in cls.handoff_hashes.items():
            assert hashlib.sha256((ROOT / name).read_bytes()).hexdigest() == digest
        assert FORMATS.verify_old_deliveries() == 123
        assert not list(ROOT.glob("probe-48a-*"))
        evidence = ROOT / "verification-48a"
        evidence.mkdir(exist_ok=True)
        (evidence / "negative-probes.json").write_text(json.dumps(cls.probes, ensure_ascii=False, indent=2) + "\n")
        for name, data in cls.delivery_before.items():
            assert (ROOT / name).read_bytes() == data, name
        manifest = "".join(f"{hashlib.sha256(data).hexdigest()}  {name}\n" for name, data in cls.delivery_before.items())
        (evidence / "probe-delivery.sha256").write_text(manifest)
        result = subprocess.run(["shasum", "-a", "256", "-c", "verification-48a/probe-delivery.sha256"],
                                cwd=ROOT, text=True, capture_output=True)
        assert result.returncode == 0, result.stdout + result.stderr
        print(
            "UNCHANGED: prototype sha256="
            + hashlib.sha256(cls.prototype_bytes).hexdigest()
            + "; sample sha256="
            + hashlib.sha256(cls.sample_bytes).hexdigest()
            + "; all temporary candidates removed."
        )

    def candidate(self):
        document = copy.deepcopy(self.document)
        return document, {sample["symbol_id"]: sample for sample in document["samples"]}

    def rejects(self, name, document, expected):
        with tempfile.TemporaryDirectory(prefix="probe-48a-", dir=ROOT) as scratch:
            candidate = Path(scratch) / "candidate.json"
            candidate.write_text(json.dumps(document, ensure_ascii=False, indent=2) + "\n")
            result = subprocess.run(
                [sys.executable, "-B", "verify-explanation-formats.py", "--candidate", str(candidate)],
                cwd=ROOT,
                text=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
            )
        message = result.stdout.strip()
        self.probes.append((name, result.returncode, message))
        print(f"PROBE {name}: exit={result.returncode}; {message}")
        self.assertEqual(result.returncode, 1, message)
        self.assertIn("FAIL " + expected, message)
        self.assertEqual(FORMATS.PROTOTYPE_PATH.read_bytes(), self.prototype_bytes)

    def test_valid_delivery_and_rendered_sample(self):
        protected = FORMATS.verify_old_deliveries()
        validated = FORMATS.validate_document(self.document)
        expected = FORMATS.build_sample(self.document, validated)
        FORMATS.verify_sample(expected)
        self.assertEqual(len(self.document["samples"]), 5)
        self.assertEqual(protected, 123)

    def test_exact_assignments_and_derived_axes(self):
        validated = FORMATS.validate_document(self.document)
        actual_kinds = {row["symbol_id"]: row["explanation_kind"] for row in self.document["samples"]}
        self.assertEqual(actual_kinds, FORMATS.EXPECTED_KINDS)
        actual_stages = {
            key: value["stage"]["id"] for key, value in validated["classifications"].items()
        }
        self.assertEqual(actual_stages, {
            "plus": "stufe-unterstufe", "element-von": "stufe-mittelstufe",
            "bestimmtes-integral": "stufe-oberstufe", "index": "stufe-mittelstufe",
            "zeta": "stufe-hoehere-mathematik",
        })
        self.assertEqual(
            [row["id"] for row in validated["classifications"]["bestimmtes-integral"]["topics"]],
            ["integralrechnung"],
        )
        self.assertEqual(validated["classifications"]["zeta"]["topics"], [])

    def test_each_kind_rejects_a_missing_required_part(self):
        # Independently enumerate the written contract, not the validator's fields.
        obligations = {
            "plus": ("operator", ("inputs", "operation", "output")),
            "element-von": ("relation", ("left_role", "right_role", "claim", "truth_condition")),
            "bestimmtes-integral": ("structure", ("layout", "parts", "composition")),
            "index": ("modifier", ("position", "base", "effect")),
            "zeta": ("named_symbol", ("identity", "meaning_rule", "contexts")),
        }
        count = 0
        for identifier, (kind, fields) in obligations.items():
            for locale in ("de", "en"):
                for field in fields:
                    with self.subTest(kind=kind, locale=locale, field=field):
                        document, rows = self.candidate()
                        del rows[identifier]["content"][locale][kind][field]
                        self.rejects(f"missing-{kind}-{field}-{locale}", document,
                                     f"CONTRACT.{kind}: {identifier}.{locale}.{kind} missing required field: {field}")
                        count += 1
        self.assertEqual(count, 32)

    def test_nested_parts_have_their_own_obligations(self):
        count = 0
        for identifier, kind, array, fields in (
            ("bestimmtes-integral", "structure", "parts", ("slot", "marker", "role")),
            ("zeta", "named_symbol", "contexts", ("context", "meaning")),
        ):
            for locale in ("de", "en"):
                for field in fields:
                    document, rows = self.candidate()
                    del rows[identifier]["content"][locale][kind][array][0][field]
                    self.rejects(f"missing-nested-{kind}-{field}-{locale}", document,
                                 f"CONTRACT.{kind}: {identifier}.{locale}.{kind}.{array}[0] missing required field: {field}")
                    count += 1
        self.assertEqual(count, 10)

    def test_axes_follow_assignments_and_labels_without_authored_edits(self):
        symbols, classes = FORMATS.load_sources()
        symbol = copy.deepcopy(symbols["plus"])
        symbol["class_ids"] = ["mengenlehre", "stufe-oberstufe"]
        classes["stufe-oberstufe"]["label"]["en"] = "Stage label probe"
        classes["mengenlehre"]["label"]["de"] = "Themenprobe"
        classification = FORMATS.derive_classification(symbol, classes)
        self.assertEqual(classification["stage"]["label"]["en"], "Stage label probe")
        self.assertEqual(classification["topics"][0]["label"]["de"], "Themenprobe")
        validated = FORMATS.validate_document(self.document)
        validated["classifications"]["plus"] = classification
        page = FORMATS.build_sample(self.document, validated).decode()
        self.assertIn("Stage label probe", page)
        self.assertIn("Themenprobe", page)
        for invalid_ids in (["mengenlehre"], ["mengenlehre", "stufe-unterstufe", "stufe-oberstufe"]):
            symbol["class_ids"] = invalid_ids
            with self.assertRaisesRegex(FORMATS.ContractError, "must derive exactly one stage"):
                FORMATS.derive_classification(symbol, classes)

    def test_integral_anatomy_cannot_drop_a_slot(self):
        document, rows = self.candidate()
        rows["bestimmtes-integral"]["content"]["de"]["structure"]["parts"].pop()
        self.rejects("integral-without-differential", document,
                     "ANATOMY: bestimmtes-integral.de must explain all four integral slots")

    def test_latex_is_checked_for_candidates_too(self):
        for locale in ("de", "en"):
            document, rows = self.candidate()
            rows["plus"]["content"][locale]["example_latex"] = r"\frac{"
            self.rejects(f"broken-latex-{locale}", document, f"KATEX: plus-new.{locale}:")
            document, rows = self.candidate()
            rows["index"]["content"][locale]["example_latex"] = "x^i"
            self.rejects(f"wrong-symbol-{locale}", document,
                         f"EXAMPLE.SYMBOL: index-new.{locale}: Valid formula does not contain")

    def test_plain_text_and_required_nonempty_parts(self):
        for value, expected in (("", "CONTRACT.modifier:"), ("<script>bad</script>", "TEXT:")):
            document, rows = self.candidate()
            rows["index"]["content"]["en"]["modifier"]["position"] = value
            self.rejects("invalid-position-" + ("empty" if not value else "markup"), document, expected)

    def test_typographical_silence_is_about_the_selected_symbol(self):
        symbols, _ = FORMATS.load_sources()
        self.assertEqual(SILENT_FIXTURE["test"]["latex"], symbols["abstand-duenn"]["latex"])
        self.assertNotIn("abstand-duenn", [row["symbol_id"] for row in self.document["samples"]])
        for field, value, expected in (
            ("primary", "space", "silent speech must have null primary"),
            ("alternatives", ["space"], "silent speech must have no alternatives"),
        ):
            fixture = copy.deepcopy(SILENT_FIXTURE)
            fixture[field] = value
            with self.assertRaisesRegex(FORMATS.ContractError, expected):
                FORMATS.validate_speech("abstand-duenn", "en", fixture)

    def test_speech_roles_alternatives_and_example_are_distinct(self):
        for mutation, expected in (
            (lambda speech: speech.update(primary="{left} plus {right} {broken"), "malformed placeholders"),
            (lambda speech: speech.update(alternatives=["three plus four"]), "placeholders must equal declared roles"),
            (lambda speech: speech["test"].update(spoken="three minus four"), "does not instantiate"),
        ):
            document, rows = self.candidate()
            mutation(rows["plus"]["speech"]["en"])
            self.rejects("speech-separation-" + expected, document, "SPEECH.pattern:")

    def test_no_global_minimum_length_and_no_invented_second_context(self):
        document, rows = self.candidate()
        rows["plus"]["content"]["en"]["operator"]["inputs"] = "Two numbers."
        rows["zeta"]["content"]["en"]["named_symbol"]["contexts"].pop()
        FORMATS.validate_document(document)

    def test_unknown_kind_is_rejected(self):
        document, rows = self.candidate()
        rows["plus"]["explanation_kind"] = "narrative"
        self.rejects("unknown-kind", document, "KIND: plus has unknown explanation_kind: narrative")

    def test_foreign_kind_field_is_rejected(self):
        for identifier, kind, foreign in (
            ("plus", "operator", "truth_condition"),
            ("element-von", "relation", "output"),
            ("bestimmtes-integral", "structure", "effect"),
            ("index", "modifier", "parts"),
            ("zeta", "named_symbol", "operation"),
        ):
            document, rows = self.candidate()
            rows[identifier]["content"]["de"][kind][foreign] = "Foreign obligation."
            self.rejects(f"foreign-kind-field-{kind}", document,
                         f"CONTRACT.{kind}: {identifier}.de.{kind} unexpected field: {foreign}")

    def test_authored_stage_and_topic_are_rejected(self):
        for field, value in (("stage", "stufe-unterstufe"), ("topic", "zahlen-und-rechenoperationen")):
            with self.subTest(field=field):
                document, rows = self.candidate()
                rows["plus"][field] = value
                self.rejects(f"authored-{field}", document, f"ENTRY: plus unexpected field: {field}")

    def test_pattern_without_roles_is_rejected(self):
        document, rows = self.candidate()
        rows["plus"]["speech"]["de"]["roles"] = {}
        self.rejects("pattern-without-roles", document, "SPEECH.pattern: plus.de roles must not be empty")

    def test_example_sentence_cannot_pose_as_pattern(self):
        document, rows = self.candidate()
        rows["plus"]["speech"]["de"]["primary"] = "drei plus vier"
        self.rejects(
            "example-as-pattern",
            document,
            "SPEECH.pattern: plus.de.primary placeholders must equal declared roles",
        )

    def test_silent_with_spoken_text_is_rejected(self):
        document, rows = self.candidate()
        speech = copy.deepcopy(SILENT_FIXTURE)
        speech["test"]["spoken"] = "plus"
        rows["plus"]["speech"]["de"] = speech
        self.rejects(
            "silent-with-spoken-text",
            document,
            "SPEECH.silent: plus.de silent speech must have an empty spoken test",
        )

    def test_all_four_speech_modes_have_valid_fixtures(self):
        rows = {sample["symbol_id"]: sample for sample in self.document["samples"]}
        FORMATS.validate_speech("zeta", "en", rows["zeta"]["speech"]["en"])
        FORMATS.validate_speech("plus", "en", rows["plus"]["speech"]["en"])
        FORMATS.validate_speech("vertical-bar-fixture", "en", CONTEXTUAL_FIXTURE)
        FORMATS.validate_speech("abstand-duenn", "de", SILENT_FIXTURE)

    def test_contextual_mode_requires_multiple_covered_readings(self):
        fixture = copy.deepcopy(CONTEXTUAL_FIXTURE)
        fixture["tests"].pop()
        with self.assertRaisesRegex(
            FORMATS.ContractError,
            r"SPEECH.contextual: vertical-bar-fixture.en.tests must cover every contextual reading",
        ) as caught:
            FORMATS.validate_speech("vertical-bar-fixture", "en", fixture)
        print(f"PROBE contextual-uncovered: {caught.exception}")

    def test_name_mode_rejects_roles(self):
        document, rows = self.candidate()
        rows["zeta"]["speech"]["en"]["roles"] = {"value": "argument"}
        self.rejects("name-with-roles", document, "SPEECH.name: zeta.en unexpected field: roles")

    def test_common_core_and_exact_count_are_enforced(self):
        document, rows = self.candidate()
        del rows["plus"]["content"]["en"]["summary"]
        self.rejects("missing-common-summary", document, "CONTRACT.operator: plus.en missing required field: summary")
        document, _ = self.candidate()
        document["samples"].pop()
        self.rejects("only-four-visible", document, "COUNT: expected exactly 5 visible samples, got 4")

    def test_handoff_files_remain_byte_identical(self):
        self.assertEqual(FORMATS.verify_old_deliveries(), 123)
        for name, digest in FORMATS.REQUIRED_HANDOFF_HASHES.items():
            self.assertEqual(hashlib.sha256((ROOT / name).read_bytes()).hexdigest(), digest)


if __name__ == "__main__":
    unittest.main(verbosity=2)
