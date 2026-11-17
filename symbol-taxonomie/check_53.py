#!/usr/bin/env python3
"""Check the merged symbol catalog of order 53 and fail loudly on any violation.

Read-only. Run with -B from symbol-taxonomie/. The checks run in this order, so
that a broken source first meets its own guard and the fixed pins come last:

  RULE          the package rule, imported once; its constants on the old
                catalog, the layer of orders 53 and 53a on the new notations
  RULE.EQUAL    the imported rule reproduces the four package verdicts
  SETS          packages, classes, tasks, IDs and explanation owners (contract 52)
  DUPLICATE     the declared duplicate is one schema and left no trace
  GAPS          the declared task gaps are written in their tasks, and the
                rule demands each of them (order 53a)
  V2            old records unchanged outside class_ids, additions exact, schema
  CONFLICT      unique LaTeX, no second ID under the same label
  COVERAGE      every task of every package against the merged classes, the
                external dependencies, the writing rule and its layer
  EXPLANATIONS  one explanation per symbol in one of six forms, speech, cards
  V3            composed Markdown, conditional card structure, schema
  RENDER        strict KaTeX and the client renderer for every card and formula
  ORDER         the unchanged order-47 rule over the merged catalog
  OVERVIEW      sample-53.html: offline, open points, zero cards
  BUILD         the files on disk equal a fresh build
  COUNTS        the input quantities of the 52e acceptance
  PINS          the 52e delivery manifest, the pre-53 tree and the order-53
                delivery

--json prints all computed evidence instead of the PASS lines.
"""

import argparse
import collections
import hashlib
import json
import re
import sys

from pathlib import Path

sys.dont_write_bytecode = True

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from jsonschema import Draft202012Validator  # noqa: E402
from referencing import Registry, Resource  # noqa: E402

import build_53  # noqa: E402
import build_v2  # noqa: E402
import rule_53  # noqa: E402

from build_53 import LOCALES, MODES, PACKAGES, KINDS  # noqa: E402

# The only pre-53 files order 53 may change: the three merge products.
CHANGED_PRE_53 = ("symbole-v2.json", "explanation-order-v2.json", "symbole-v3.json")
PRE_53_MANIFEST = "verification-53/tree-before-53.sha256"
# Files order 53 adds next to the pre-53 tree; verification-53/ holds its evidence.
NEW_FILES = {
    "merge-53.json", "rule_53.py", "build_53.py", "render_53.mjs", "check_53.py", "probes_53.py", "matrix_53.py",
    "schema/symbole-v2.schema.json", "schema/symbole-v3.schema.json", "sample-53.html", "BERICHT-53.md",
    "probes_53a.py", "matrix_53a.py", "BERICHT-53a.md",
}
NEW_DIRECTORIES = ("verification-53/", "verification-53a/")
# The end-state manifest of order 53 stays as evidence. Order 53a changed exactly these of its 15 files.
DELIVERY_53_MANIFEST = "verification-53/delivery-53.sha256"
DELIVERY_53_SHA256 = "2ae103987074ed9e6dc479859a651137e779374e601a3f2c3bd7901e287599ad"
CHANGED_SINCE_53 = ("build_53.py", "check_53.py", "rule_53.py")
# Contract 52, section 4: the Greek letter entries are held by alphabet block.
GREEK_BLOCKS = {
    "52a": ("alpha", "beta", "gamma-klein", "gamma-gross", "delta-klein", "delta-gross", "epsilon", "zeta"),
    "52b": ("eta", "theta", "theta-variante", "theta-gross", "iota", "kappa", "kappa-variante", "kappa-gross",
            "lambda-klein", "lambda-gross", "my"),
    "52c": ("ny", "xi-klein", "xi-gross", "omicron", "pi-kreiszahl", "pi-variante", "pi-gross", "rho", "rho-variante",
            "sigma-klein", "sigma-variante", "sigma-gross"),
    "52d": ("tau", "ypsilon-klein", "ypsilon-gross", "phi", "phi-variante", "phi-gross", "chi", "psi", "psi-gross",
            "omega-klein", "omega-gross"),
}
# Two old IDs that already shared a label before order 53 (the power x^2 and the square figure).
KNOWN_SHARED_LABELS = {frozenset({"quadrat", "quadrat-figur"})}
# A filled slot for rendering an insert; braces keep it valid in math and text mode (as in 52c).
PLACEHOLDER = "{x}"
# The fields in which a V3 record differs from its V2 record.
V3_FIELDS = {"explanation", "explanation_format", "explanation_kind", "format_reason", "explanation_content", "speech"}


class CheckError(Exception):
    """A violated assurance of order 53."""


def ensure(condition, code, message):
    if not condition:
        raise CheckError(f"{code}: {message}")


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def generates(template, formula):
    """The slot values with which an insert template writes the formula (spaces do not count), or None."""
    parts = re.sub(r"\s+", "", template).split("#?")
    pattern = "".join(re.escape(part) + ("(.+)" if index < len(parts) - 1 else "") for index, part in enumerate(parts))
    match = re.fullmatch(pattern, re.sub(r"\s+", "", formula))
    return match.groups() if match else None


def locale_text(value):
    return re.sub(r"\s+", " ", value).strip().casefold()


# ---------------------------------------------------------------- RULE

def check_rule(context):
    rule = context["rule"]
    _, digests = rule_53.load_package_rule(ROOT)
    old_catalog = {row["id"]: row for row in context["sources"]["v2_47"]["symbole"]}
    merged_catalog = {row["id"]: row for row in context["symbols"]}
    try:
        base, composed, recognised = rule_53.check_rule_constants(rule, old_catalog, merged_catalog)
    except rule.RuleError as error:
        raise CheckError(str(error))
    except rule_53.RuleError as error:
        raise CheckError(str(error))
    digest = next(iter(set(digests.values())))
    return {"copies": sorted(digests), "sha256": digest, "base_recognised": base, "composed": composed,
            "recognised": recognised, "layer": list(rule_53.LAYER_NOTATIONS),
            "written_layer": list(rule_53.WRITTEN_LAYER)}


def package_catalog(context, batch):
    catalog = {row["id"]: row for row in context["sources"]["v2_47"]["symbole"]}
    for row in context["sources"]["packages"][batch]["new-symbols.json"]["symbols"]:
        catalog[row["id"]] = row
    return catalog


def check_rule_equality(context):
    """The imported rule reproduces each package's own verdict on its unmerged sources."""
    rule = context["rule"]
    expected = context["sources"]["merge"]["input"]["package_rule_stats"]
    result = {}
    for batch in PACKAGES:
        tasks = context["sources"]["packages"][batch]["task-probes.json"]["tasks"]
        findings, open_items, stats = rule.check_notations(tasks, package_catalog(context, batch), MODES[batch])
        got = {"function_values": stats["function_values"], "probabilities": stats["probabilities"],
               "brackets": stats["brackets"], "factorials": stats["factorials"], "primes": stats["primes"],
               "findings": len(findings), "open": len(open_items)}
        ensure(got == expected[batch], "RULE.EQUAL",
               f"{batch}: the imported rule gives {got}, the package verdict was {expected[batch]}")
        result[batch] = got
    return result


# ---------------------------------------------------------------- SETS

def contract_owners(context):
    """Contract 52, section 4, recomputed from the order-47 writing order."""
    topic_package = {}
    for batch in PACKAGES:
        for task in context["sources"]["packages"][batch]["task-probes.json"]["tasks"]:
            topic_package[task["topic_class_id"]] = batch
    greek = {identifier: batch for batch, ids in GREEK_BLOCKS.items() for identifier in ids}
    owners, rest = {}, []
    for row in context["sources"]["order_47"]["symbols"]:
        identifier = row["symbol_id"]
        if identifier in greek:
            owners[identifier] = greek[identifier]
        elif row["priority_topic"]:
            owners[identifier] = topic_package[row["priority_topic"]]
        else:
            rest.append(identifier)
    for index, identifier in enumerate(sorted(rest)):
        owners[identifier] = PACKAGES[index % len(PACKAGES)]
    return owners


def check_sets(context):
    sources = context["sources"]
    packages = sources["packages"]
    topics = build_53.topic_ids(sources["classes"])
    ensure(len(topics) >= 51, "SETS", f"expected the 51 topic classes of order 47, got {len(topics)}")
    classes_of = {batch: {task["topic_class_id"] for task in packages[batch]["task-probes.json"]["tasks"]} for batch in PACKAGES}
    union = [key for batch in PACKAGES for key in classes_of[batch]]
    ensure(len(union) == len(set(union)), "SETS", "a topic class belongs to two packages")
    ensure(set(union) == set(topics), "SETS",
           f"package classes differ from the topic classes: missing {sorted(set(topics) - set(union))}, "
           f"unknown {sorted(set(union) - set(topics))}")
    task_ids = [task["id"] for batch in PACKAGES for task in packages[batch]["task-probes.json"]["tasks"]]
    ensure(task_ids and len(task_ids) == len(set(task_ids)), "SETS", "task IDs are empty or not unique")
    old_ids = [row["id"] for row in sources["v2_47"]["symbole"]]
    new_ids = [row["id"] for batch in PACKAGES for row in packages[batch]["new-symbols.json"]["symbols"]]
    ensure(len(new_ids) == len(set(new_ids)), "SETS", "a new ID occurs in two packages")
    ensure(not set(new_ids) & set(old_ids), "SETS", f"new IDs collide with old IDs: {sorted(set(new_ids) & set(old_ids))}")
    for batch in PACKAGES:
        symbols = [row["id"] for row in packages[batch]["new-symbols.json"]["symbols"]]
        justified = [row["symbol_id"] for row in packages[batch]["new-symbols.json"]["justifications"]]
        ensure(sorted(symbols) == sorted(justified), "SETS", f"{batch}: every new symbol needs exactly one justification")
    owners = contract_owners(context)
    ensure(set(owners) == set(old_ids), "SETS", "the contract owners do not cover exactly the old IDs")
    explained_by = {}
    for batch in PACKAGES:
        for entry in packages[batch]["explanations.json"]["explanations"]:
            explained_by.setdefault(entry["symbol_id"], []).append(batch)
    for identifier in old_ids:
        ensure(explained_by.get(identifier) == [owners[identifier]], "SETS",
               f"{identifier} must be explained once by its owner {owners[identifier]}, got {explained_by.get(identifier)}")
    for batch in PACKAGES:
        for identifier in [row["id"] for row in packages[batch]["new-symbols.json"]["symbols"]]:
            ensure(explained_by.get(identifier) == [batch], "SETS",
                   f"new {identifier} must be explained once by {batch}, got {explained_by.get(identifier)}")
    unknown = sorted(set(explained_by) - set(old_ids) - set(new_ids))
    ensure(not unknown, "SETS", f"explanations for unknown IDs: {unknown}")
    return {
        "topic_classes_per_package": {batch: len(classes_of[batch]) for batch in PACKAGES},
        "topic_classes": len(topics), "tasks": len(task_ids),
        "tasks_per_package": {batch: len(packages[batch]["task-probes.json"]["tasks"]) for batch in PACKAGES},
        "new_symbols_per_package": {batch: len(packages[batch]["new-symbols.json"]["symbols"]) for batch in PACKAGES},
        "explanations_per_package": {batch: len(packages[batch]["explanations.json"]["explanations"]) for batch in PACKAGES},
        "old_explanation_owners": dict(sorted(collections.Counter(owners.values()).items())),
        "memberships_per_package": {batch: len(packages[batch]["additional-memberships.json"]["memberships"]) for batch in PACKAGES},
        "external_dependencies": sum(len(task.get("external_new_symbol_dependencies", []))
                                     for batch in PACKAGES for task in packages[batch]["task-probes.json"]["tasks"]),
    }


# ---------------------------------------------------------------- DUPLICATE and GAPS

def check_duplicates(context, products):
    sources = context["sources"]
    v2_ids = [row["id"] for row in json.loads(products["symbole-v2.json"])["symbole"]]
    v3_ids = [row["id"] for row in json.loads(products["symbole-v3.json"])["symbole"]]
    order_ids = [row["symbol_id"] for row in json.loads(products["explanation-order-v2.json"])["symbols"]]
    merged = {row["id"]: row for row in context["symbols"]}
    result = []
    for row in sources["merge"]["duplicates"]:
        kept = build_53.new_record(sources, row["kept_batch_id"], row["kept_id"])
        retired = build_53.new_record(sources, row["retired_batch_id"], row["retired_id"])
        name = f"{row['retired_id']} -> {row['kept_id']}"
        for template_owner, template in ((kept["id"], kept.get("insert")), (retired["id"], retired.get("insert"))):
            ensure(template, "DUPLICATE", f"{name}: {template_owner} has no insert to compare")
            for record in (kept, retired):
                ensure(generates(template, record["latex"]) is not None, "DUPLICATE",
                       f"{name}: the insert of {template_owner} does not write the LaTeX of {record['id']}; not one schema")
        for form in row["schema_forms"]:
            ensure(generates(kept["insert"], form) is not None, "DUPLICATE",
                   f"{name}: the kept insert does not write the declared form {form}")
        ensure(locale_text(kept["label"]["en"]) == locale_text(retired["label"]["en"]), "DUPLICATE",
               f"{name}: the English labels differ, the meaning is not shown to be the same")
        for label, ids in (("V2", v2_ids), ("V3", v3_ids), ("writing order", order_ids)):
            ensure(row["retired_id"] not in ids, "DUPLICATE", f"{name}: the retired ID is still in {label}")
            ensure(row["kept_id"] in ids, "DUPLICATE", f"{name}: the kept ID is missing from {label}")
        result_record = merged[row["kept_id"]]
        ensure({k: v for k, v in result_record.items() if k != "class_ids"} == {k: v for k, v in kept.items() if k != "class_ids"},
               "DUPLICATE", f"{name}: the kept record changed outside class_ids")
        ensure(result_record["class_ids"][:len(kept["class_ids"])] == kept["class_ids"], "DUPLICATE",
               f"{name}: the class list of the kept record lost its order")
        ensure(build_53.stage_of(result_record) == build_53.stage_of(kept), "DUPLICATE", f"{name}: the stage changed")
        retired_topics = [key for key in retired["class_ids"] if not key.startswith("stufe-")]
        ensure(set(retired_topics) <= set(result_record["class_ids"]), "DUPLICATE",
               f"{name}: a topic class of the retired record is lost")
        readers = [task["id"] for task in context["tasks"] if row["retired_id"] in task["source_required_symbol_ids"]]
        ensure(readers, "DUPLICATE", f"{name}: no task lists the retired ID; the decision has no reader")
        for task in context["tasks"]:
            ensure(row["retired_id"] not in task["required_symbol_ids"], "DUPLICATE",
                   f"{name}: {task['id']} still reads the retired ID")
        result.append({"retired": row["retired_id"], "kept": row["kept_id"], "tasks_reading_kept_id": readers,
                       "classes": result_record["class_ids"], "stage": build_53.stage_of(result_record)})
    return result


def rule_findings(task, catalog, rule):
    """What the package rule and its layer report for one merged task, as comparable pairs."""
    mode = MODES[task["batch"]]
    findings, open_items, _ = rule.check_notations([task], catalog, mode)
    layer_findings, _ = rule_53.check_layer([task], catalog, mode, rule)
    return {(row["symbol_id"], row["message"]) for row in findings + open_items + layer_findings}


def check_gaps(context):
    sources = context["sources"]
    rule = context["rule"]
    tasks = {task["id"]: task for task in context["tasks"]}
    merged = {row["id"]: row for row in context["symbols"]}
    new_ids = {row["id"] for batch in PACKAGES for row in sources["packages"][batch]["new-symbols.json"]["symbols"]}
    result = []
    for gap in sources["merge"]["task_gaps"]:
        identifier, topic = gap["symbol_id"], gap["topic_class_id"]
        ensure(identifier in new_ids, "GAPS", f"{identifier} is not a new symbol of the packages")
        source_row = next(row for batch in PACKAGES for row in sources["packages"][batch]["new-symbols.json"]["symbols"]
                          if row["id"] == identifier)
        ensure(topic not in source_row["class_ids"], "GAPS", f"{identifier} already belongs to {topic}; the gap is not open")
        ensure(topic in merged[identifier]["class_ids"], "GAPS", f"{identifier} was not added to {topic}")
        ensure(gap["evidence"], "GAPS", f"{identifier}: a gap needs at least one task")
        demanded = {}
        for task_id, snippet in gap["evidence"].items():
            ensure(task_id in tasks, "GAPS", f"{identifier}: unknown task {task_id}")
            task = tasks[task_id]
            ensure(task["topic_class_id"] == topic, "GAPS", f"{task_id} belongs to {task['topic_class_id']}, not {topic}")
            ensure(identifier not in task["source_required_symbol_ids"], "GAPS", f"{task_id} already lists {identifier}")
            ensure(snippet in task["task_de"] + " " + task["solution_outline_de"], "GAPS",
                   f"{task_id} does not write the evidence {snippet!r}")
            ensure(identifier in task["required_symbol_ids"], "GAPS", f"{task_id} does not read {identifier} after the merge")
            # Order 53a: a gap is a property of the rule, not only data. Without the entry the task must be a finding.
            reopened = {**task, "required_symbol_ids": [key for key in task["required_symbol_ids"] if key != identifier]}
            demanded[task_id] = sorted(message for _, message in rule_findings(reopened, merged, rule) - rule_findings(task, merged, rule))
            ensure(demanded[task_id], "GAPS",
                   f"{task_id}: no rule demands {identifier}; with this gap removed from {build_53.MERGE_SOURCE} "
                   f"every check would stay green. Recognise the notation in rule_53.py or drop the gap.")
        result.append({"symbol_id": identifier, "topic_class_id": topic, "tasks": sorted(gap["evidence"]), "demanded_by_rule": demanded})
    return result


# ---------------------------------------------------------------- V2 and CONFLICT

def schema_registry():
    resources = []
    for name in ("symbole.schema.json", "symbole-v2.schema.json", "symbole-v3.schema.json"):
        contents = build_53.read_json(ROOT / "schema" / name)
        resources.append((contents["$id"], Resource.from_contents(contents)))
    return Registry().with_resources(resources)


def schema_check(document, name, schema_name):
    schema = build_53.read_json(ROOT / "schema" / schema_name)
    Draft202012Validator.check_schema(schema)
    errors = sorted(Draft202012Validator(schema, registry=schema_registry()).iter_errors(document),
                    key=lambda error: list(error.absolute_path))
    if errors:
        location = "/".join(map(str, errors[0].absolute_path))
        raise CheckError(f"SCHEMA: {name}/{location}: {errors[0].message[:300]}")


RECORD = re.compile(rb"^    \{\n.*?^    \}", re.M | re.S)


def masked_records(raw):
    return {json.loads(block)["id"]: build_v2.CLASS_ARRAY.sub(lambda match: match[1] + b"[]", block)
            for block in RECORD.findall(raw)}


def check_v2(context, products):
    sources = context["sources"]
    document = json.loads(products["symbole-v2.json"])
    records = document["symbole"]
    v1 = build_53.read_json(ROOT / "symbole.json")
    old = sources["v2_47"]["symbole"]
    ensure([row["id"] for row in records[:len(old)]] == [row["id"] for row in v1["symbole"]], "V2",
           "the first records are not the V1 IDs in V1 order")
    memberships = collections.defaultdict(list)
    for batch in PACKAGES:
        for row in sources["packages"][batch]["additional-memberships.json"]["memberships"]:
            memberships[row["symbol_id"]].append(row["topic_class_id"])
    added = 0
    for before, after, original in zip(old, records, v1["symbole"]):
        identifier = after["id"]
        ensure({k: v for k, v in after.items() if k != "class_ids"} == {k: v for k, v in original.items() if k != "class_ids"},
               "V2", f"old record {identifier} changed outside class_ids")
        ensure(after["class_ids"][:len(before["class_ids"])] == before["class_ids"], "V2",
               f"{identifier} lost or reordered a class of order 47")
        extra = after["class_ids"][len(before["class_ids"]):]
        ensure(sorted(extra) == sorted(memberships.get(identifier, [])), "V2",
               f"{identifier}: added classes {extra} differ from the package memberships {memberships.get(identifier, [])}")
        ensure(build_53.stage_of(after) == build_53.stage_of(original), "V2", f"the stage of {identifier} changed")
        added += len(extra)
    masked_v1, masked_v2 = masked_records(build_53.encode(v1)), masked_records(products["symbole-v2.json"])
    for identifier, block in masked_v1.items():
        ensure(masked_v2.get(identifier) == block, "V2.BYTES", f"bytes of the old record {identifier} changed outside class_ids")
    class_rows = {row["id"]: row for row in sources["classes"]["klassen"]}
    superclasses = {key for key, row in class_rows.items()
                    if row["axis"] == "fach" and row.get("art") == "fach" and row.get("parent_id") is None}
    ensure(len(superclasses) == 10, "HIERARCHY", f"expected the 10 superclasses of order 47, got {len(superclasses)}")
    new_records = records[len(old):]
    retired = build_53.retired_ids(sources)
    expected_new = [row["id"] for batch in PACKAGES for row in sources["packages"][batch]["new-symbols.json"]["symbols"]
                    if row["id"] not in retired]
    ensure([row["id"] for row in new_records] == expected_new, "V2", "the new records are not the package symbols in package order")
    declared = collections.defaultdict(list)
    for gap in sources["merge"]["task_gaps"]:
        declared[gap["symbol_id"]].append(gap["topic_class_id"])
    for row in sources["merge"]["duplicates"]:
        kept = build_53.new_record(sources, row["kept_batch_id"], row["kept_id"])
        retired_row = build_53.new_record(sources, row["retired_batch_id"], row["retired_id"])
        declared[row["kept_id"]].extend(key for key in retired_row["class_ids"]
                                        if not key.startswith("stufe-") and key not in kept["class_ids"])
    for row in new_records:
        batch = next(b for b in PACKAGES if any(s["id"] == row["id"] for s in sources["packages"][b]["new-symbols.json"]["symbols"]))
        source = build_53.new_record(sources, batch, row["id"])
        ensure({k: v for k, v in row.items() if k != "class_ids"} == {k: v for k, v in source.items() if k != "class_ids"},
               "V2", f"new record {row['id']} differs from batches/{batch}/new-symbols.json outside class_ids")
        ensure(row["class_ids"][:len(source["class_ids"])] == source["class_ids"], "V2", f"{row['id']} lost a package class")
        extra = row["class_ids"][len(source["class_ids"]):]
        ensure(sorted(extra) == sorted(declared.get(row["id"], [])), "V2",
               f"{row['id']}: added classes {extra} differ from the declared {declared.get(row['id'], [])}")
        build_53.stage_of(row)
        topics = [key for key in row["class_ids"] if class_rows.get(key, {}).get("parent_id")]
        ensure(topics, "V2", f"new {row['id']} has no topic class")
        ensure(set(row["class_ids"]) <= set(class_rows), "V2", f"{row['id']} uses an unknown class")
        ensure(not set(row["class_ids"]) & superclasses, "V2", f"{row['id']} is assigned to a superclass")
    for row in records:
        ensure(set(row["class_ids"]) <= set(class_rows), "V2", f"{row['id']} uses an unknown class")
        ensure(not set(row["class_ids"]) & superclasses, "HIERARCHY", f"superclass directly assigned to {row['id']}")
    schema_check(document, "symbole-v2.json", "symbole-v2.schema.json")
    ensure(sources["classes"] == build_53.read_json(ROOT / "klassen-v2.json"), "V2", "klassen-v2.json differs from order 47")
    topics = build_53.topic_ids(sources["classes"])
    empty = [key for key in topics if not any(key in row["class_ids"] for row in records)]
    return {"records": len(records), "old": len(old), "new": len(new_records), "added_old_memberships": added,
            "gap_memberships": sum(len(v) for v in declared.values()), "empty_topics": empty,
            "notation_only": sum(1 for row in records if not any(class_rows[key].get("parent_id") for key in row["class_ids"]
                                                                  if class_rows[key]["axis"] == "fach"))}


def check_conflicts(context):
    records = context["symbols"]
    latex = collections.defaultdict(list)
    compact = collections.defaultdict(list)
    for row in records:
        latex[row["latex"]].append(row["id"])
        compact[re.sub(r"\s+", "", row["latex"])].append(row["id"])
    for table, what in ((latex, "LaTeX"), (compact, "LaTeX without spaces")):
        clashes = {key: ids for key, ids in table.items() if len(ids) > 1}
        ensure(not clashes, "CONFLICT", f"two IDs share the same {what}: {clashes}; resolve as a declared duplicate or stop")
    for locale in LOCALES:
        labels = collections.defaultdict(list)
        for row in records:
            labels[locale_text(row["label"][locale])].append(row["id"])
        for text, ids in labels.items():
            if len(ids) > 1:
                ensure(frozenset(ids) in KNOWN_SHARED_LABELS, "CONFLICT",
                       f"{', '.join(ids)} share label.{locale} {text!r}: an undeclared duplicate")
    return {"distinct_latex": len(latex), "known_shared_labels": [sorted(pair) for pair in KNOWN_SHARED_LABELS]}


# ---------------------------------------------------------------- COVERAGE

def check_coverage(context):
    rule = context["rule"]
    catalog = {row["id"]: row for row in context["symbols"]}
    sources = context["sources"]
    tasks = context["tasks"]
    dependencies = []
    for task in tasks:
        for row in task["resolved_dependencies"]:
            delivered = [s["id"] for s in sources["packages"][row["source_batch_id"]]["new-symbols.json"]["symbols"]]
            ensure(row["symbol_id"] in delivered, "DEPENDENCY",
                   f"{task['id']} depends on {row['symbol_id']}, which {row['source_batch_id']} does not deliver")
            ensure(row["topic_class_id"] == task["topic_class_id"], "DEPENDENCY",
                   f"{task['id']} asks for {row['symbol_id']} in {row['topic_class_id']}, not in its own class")
            final = build_53.retired_ids(sources).get(row["symbol_id"], row["symbol_id"])
            ensure(row["topic_class_id"] in catalog[final]["class_ids"], "DEPENDENCY",
                   f"{task['id']}: {final} does not belong to {row['topic_class_id']} after the merge")
            dependencies.append(f"{task['id']} -> {final} in {row['topic_class_id']}")
    per_class = collections.Counter()
    listed_keyboard = 0
    for task in tasks:
        for identifier in task["required_symbol_ids"]:
            ensure(identifier in catalog, "COVERAGE", f"{task['id']} requires {identifier}, which is not in the merged catalog")
            ensure(task["topic_class_id"] in catalog[identifier]["class_ids"], "COVERAGE",
                   f"{task['id']} requires {identifier}, which is not a member of {task['topic_class_id']}")
            listed_keyboard += identifier in rule.KEYBOARD_DIRECT_IDS
        per_class[task["topic_class_id"]] += 1
    ensure(min(per_class.values()) >= 5, "COVERAGE", f"a class has fewer than five tasks: {min(per_class.items(), key=lambda kv: kv[1])}")
    notation_stats, layer_stats = {}, collections.Counter()
    for batch in PACKAGES:
        batch_tasks = [task for task in tasks if task["batch"] == batch]
        findings, open_items, stats = rule.check_notations(batch_tasks, catalog, MODES[batch])
        if findings or open_items:
            first = (findings + open_items)[0]
            raise CheckError(f"NOTATION: {first['task']} {first['message']} "
                             f"({len(findings)} findings, {len(open_items)} open in {batch})")
        layer_findings, stats_layer = rule_53.check_layer(batch_tasks, catalog, MODES[batch], rule)
        if layer_findings:
            raise CheckError(f"NOTATION.LAYER: {layer_findings[0]['task']} {layer_findings[0]['message']} "
                             f"({len(layer_findings)} findings in {batch})")
        notation_stats[batch] = stats
        layer_stats.update(stats_layer)
    return {"tasks": len(tasks), "classes": len(per_class), "min_tasks_per_class": min(per_class.values()),
            "listed_keyboard_ids": listed_keyboard, "dependencies_closed": dependencies,
            "notation_stats": notation_stats, "layer_stats": dict(layer_stats)}


def stage_diagnostics(context):
    """Exact and cumulative stage recommendation (diagnostic only; the product rule is unchanged)."""
    order = ["stufe-unterstufe", "stufe-mittelstufe", "stufe-oberstufe", "stufe-grundstudium", "stufe-hoehere-mathematik"]
    catalog = {row["id"]: row for row in context["symbols"]}
    above, exact_full, cumulative_full = 0, 0, 0
    for task in context["tasks"]:
        rank = order.index(task["stage_class_id"])
        stages = [order.index(build_53.stage_of(catalog[identifier])) for identifier in task["required_symbol_ids"]]
        above += sum(stage > rank for stage in stages)
        exact_full += all(stage == rank for stage in stages)
        cumulative_full += all(stage <= rank for stage in stages)
    return {"references_above_task_stage": above, "tasks_fully_in_exact_stage": exact_full,
            "tasks_fully_in_cumulative_stage": cumulative_full, "tasks": len(context["tasks"])}


# ---------------------------------------------------------------- EXPLANATIONS, V3, RENDER

def check_explanations(context):
    formats, rule = context["formats"], context["rule"]
    explanations = context["explanations"]
    catalog = {row["id"]: row for row in context["symbols"]}
    kinds = collections.Counter()
    speech_modes = collections.Counter()
    greek = {}
    for identifier, (batch, entry) in explanations.items():
        try:
            formats.exact_keys(entry, {"symbol_id", "explanation_kind", "format_reason", "content", "speech"}, "ENTRY", identifier)
            kind = entry["explanation_kind"]
            ensure(kind in KINDS, "KIND", f"{identifier} has unknown explanation_kind: {kind}")
            for field in ("format_reason", "content", "speech"):
                formats.exact_keys(entry[field], set(LOCALES), "LOCALES", f"{identifier}.{field}")
            for locale in LOCALES:
                reason = entry["format_reason"][locale]
                formats.text_value(reason, "REASON", f"{identifier}.format_reason.{locale}", 360)
                ensure(1 <= formats.sentence_count(reason) <= 2, "REASON", f"{identifier}.format_reason.{locale} must have 1..2 sentences")
                content = entry["content"][locale]
                if kind == "greek_letter":
                    expected = {"summary", "example_latex", "greek_letter"} | ({"notes"} if "notes" in content else set())
                    formats.exact_keys(content, expected, "CONTRACT.greek_letter", f"{identifier}.{locale}")
                    formats.text_value(content["summary"], "COMMON", f"{identifier}.{locale}.summary", 180)
                    formats.text_value(content["example_latex"], "COMMON", f"{identifier}.{locale}.example_latex", 200)
                    notations = rule.check_card_block(identifier, locale, content["greek_letter"], formats.text_value, formats.sentence_count)
                    for index, item in enumerate(notations):
                        location = f"{identifier}.{locale}.greek_letter.canonical_notations[{index}]"
                        formats.exact_keys(item, {"notation_latex", "meaning"}, "CONTRACT.greek_letter", location)
                        formats.text_value(item["notation_latex"], "CONTRACT.greek_letter", f"{location}.latex", 200)
                        formats.text_value(item["meaning"], "CONTRACT.greek_letter", f"{location}.meaning")
                    if "notes" in content:
                        formats.validate_notes(content["notes"], identifier, locale)
                else:
                    formats.validate_content(identifier, locale, kind, content)
                formats.validate_speech(identifier, locale, entry["speech"][locale])
                speech_modes[entry["speech"][locale]["mode"]] += 1
            if kind == "structure":
                signatures = [[(part["slot"], part["marker"]) for part in entry["content"][locale]["structure"]["parts"]]
                              for locale in LOCALES]
                ensure(signatures[0] == signatures[1], "LOCALES", f"{identifier} structure slots or markers differ between de/en")
            if kind == "greek_letter":
                blocks = [entry["content"][locale]["greek_letter"] for locale in LOCALES]
                for field in ("alphabet_position", "lowercase_glyph", "uppercase_glyph"):
                    ensure(blocks[0][field] == blocks[1][field], "LOCALES", f"{identifier} {field} differs between de/en")
                # Same notations in the same order; only the decimal separator follows the locale (3{,}14 / 3.14).
                ensure([item["notation_latex"].replace("{,}", ".") for item in blocks[0]["canonical_notations"]]
                       == [item["notation_latex"].replace("{,}", ".") for item in blocks[1]["canonical_notations"]], "LOCALES",
                       f"{identifier} canonical notations differ between de/en beyond the decimal separator")
                command = catalog[identifier]["latex"]
                ensure(re.fullmatch(r"\\[A-Za-z]+", command) is not None, "GREEK", f"{identifier} is a letter card without a letter command")
                greek[identifier] = (command, blocks[0])
        except formats.ContractError as error:
            raise CheckError(str(error))
        except rule.RuleError as error:
            raise CheckError(str(error))
        kinds[kind] += 1
    glyphs = rule.rendered_glyphs([command for command, _ in greek.values()], ROOT.parent / "math-tutor-poc")
    for identifier, (command, block) in greek.items():
        try:
            rule.check_card_glyphs(identifier, command, block, glyphs[command])
        except rule.RuleError as error:
            raise CheckError(str(error))
    notations = sum(len(block["canonical_notations"]) for _, block in greek.values())
    zero = sorted(identifier for identifier, (_, block) in greek.items() if not block["canonical_notations"])
    return {"explanations": len(explanations), "kinds": dict(sorted(kinds.items())), "speech_modes": dict(sorted(speech_modes.items())),
            "greek_cards": len(greek), "greek_notations": notations, "greek_without_use": zero,
            "greek_distribution": dict(sorted(collections.Counter(len(block["canonical_notations"]) for _, block in greek.values()).items())),
            "per_package": dict(sorted(collections.Counter(batch for batch, _ in explanations.values()).items()))}


def check_v3(context, products):
    formats, rule = context["formats"], context["rule"]
    document = json.loads(products["symbole-v3.json"])
    v2 = json.loads(products["symbole-v2.json"])["symbole"]
    records = document["symbole"]
    ensure([row["id"] for row in records] == [row["id"] for row in v2], "V3", "V3 and V2 hold different IDs or orders")
    lengths = []
    for record, base in zip(records, v2):
        batch, entry = context["explanations"][record["id"]]
        ensure({k: v for k, v in record.items() if k not in V3_FIELDS} == {k: v for k, v in base.items() if k != "explanation"},
               "V3", f"{record['id']}: V3 differs from V2 outside the explanation fields")
        ensure(record["explanation_kind"] == entry["explanation_kind"] and record["explanation_content"] == entry["content"]
               and record["speech"] == entry["speech"] and record["format_reason"] == entry["format_reason"], "V3",
               f"{record['id']}: V3 does not carry the explanation of batches/{batch}")
        for locale in LOCALES:
            markdown = record["explanation"][locale]
            ensure(markdown == build_53.compose_markdown(entry, locale, formats, rule), "V3",
                   f"{record['id']}.{locale}: the Markdown is not the composition of its explanation")
            lengths.append(len(markdown))
            if record["explanation_kind"] == "greek_letter":
                block = record["explanation_content"][locale]["greek_letter"]
                heading = rule.GREEK_HEADINGS[locale]
                if block["canonical_notations"]:
                    ensure(heading in markdown and "no_canonical_use" not in block, "V3.GREEK",
                           f"{record['id']}.{locale}: a card with notations must show its heading")
                else:
                    ensure(heading not in markdown and block["no_canonical_use"] in markdown, "V3.GREEK",
                           f"{record['id']}.{locale}: a card without notations must show its statement instead of the heading")
    schema_check(document, "symbole-v3.json", "symbole-v3.schema.json")
    return {"records": len(records), "markdown_characters": {"min": min(lengths), "max": max(lengths),
                                                             "median": sorted(lengths)[len(lengths) // 2]}}


def check_render(context):
    records = {row["id"]: row for row in context["v3_records"]}
    items = build_53.card_items(records, list(records))
    rendered, _, katex_version, signature_free = build_53.render_cards(items)
    ensure(signature_free == set(build_53.SIGNATURE_FREE), "SIGNATURE",
           f"symbols without a structural signature {sorted(signature_free)} differ from the declared {sorted(build_53.SIGNATURE_FREE)}")
    formulas = []
    for row in context["symbols"]:
        formulas.append({"id": f"latex:{row['id']}", "latex": row["latex"]})
        if row.get("insert"):
            formulas.append({"id": f"insert:{row['id']}", "latex": row["insert"].replace("#?", PLACEHOLDER)})
    for row in context["v3_records"]:
        if row["explanation_kind"] == "greek_letter":
            seen = set()
            for locale in LOCALES:
                for index, item in enumerate(row["explanation_content"][locale]["greek_letter"]["canonical_notations"]):
                    if item["notation_latex"] not in seen:
                        seen.add(item["notation_latex"])
                        formulas.append({"id": f"notation:{row['id']}:{locale}:{index}", "latex": item["notation_latex"]})
    for task in context["tasks"]:
        if MODES[task["batch"]] == "latex":
            for field in ("task_de", "solution_outline_de"):
                for index, latex in enumerate(re.findall(r"\$([^$]+)\$", task[field])):
                    formulas.append({"id": f"task:{task['id']}:{field}:{index}", "latex": latex})
    try:
        build_53.render_formulas(formulas)
    except build_53.BuildError as error:
        raise CheckError(str(error))
    kinds = collections.Counter(item["id"].split(":", 1)[0] for item in formulas)
    return {"cards": len(rendered), "signature_free": sorted(signature_free), "katex": katex_version,
            "strict_formulas": dict(sorted(kinds.items()))}


# ---------------------------------------------------------------- ORDER and OVERVIEW

def check_order(context, products):
    order = json.loads(products["explanation-order-v2.json"])
    rows = order["symbols"]
    ids = [row["id"] for row in context["symbols"]]
    ensure(len(rows) == len(ids) and {row["symbol_id"] for row in rows} == set(ids), "ORDER",
           "the writing order must hold every merged symbol exactly once")
    ensure([row["rank"] for row in rows] == list(range(1, len(rows) + 1)), "ORDER", "ranks are not consecutive")
    scores = [row["evidence_count"] for row in rows]
    ensure(scores == sorted(scores, reverse=True), "ORDER", "the order is not sorted by evidence count")
    evidence = {row["id"]: row["belege"]["gesamt"] for row in context["sources"]["design"]["themenklassen"]}
    catalog = {row["id"]: row for row in context["symbols"]}
    for row in rows:
        eligible = [evidence[key] for key in catalog[row["symbol_id"]]["class_ids"] if key in evidence]
        ensure(row["evidence_count"] == max(eligible, default=0), "ORDER", f"wrong priority for {row['symbol_id']}")
    ensure(order == build_v2.make_order(context["sources"]["design"], context["symbols"]), "ORDER",
           "the writing order is not the order-47 rule applied to the merged catalog")
    before = {row["symbol_id"]: row for row in context["sources"]["order_47"]["symbols"]}
    moved = [row["symbol_id"] for row in rows if row["symbol_id"] in before
             and before[row["symbol_id"]]["priority_topic"] != row["priority_topic"]]
    return {"entries": len(rows), "old_symbols_with_new_priority_topic": moved,
            "old_symbols_with_new_rank": sum(1 for row in rows if row["symbol_id"] in before and before[row["symbol_id"]]["rank"] != row["rank"]),
            "notation_only": sum(1 for row in rows if row["priority_topic"] is None)}


def check_overview(context, products):
    page = products["sample-53.html"].decode()
    ensure(not re.search(r"<script|<iframe|<img|<link|@import|\ssrc=|href=\"(?!#)|url\((?!data:)", page), "OVERVIEW",
           "sample-53.html loads an external or active resource")
    namespaces = set(re.findall(r'xmlns="([^"]+)"', page))
    ensure(namespaces <= {"http://www.w3.org/2000/svg", "http://www.w3.org/1998/Math/MathML"}, "OVERVIEW",
           f"unexpected namespaces: {sorted(namespaces)}")
    zero = [row for row in context["v3_records"] if row["explanation_kind"] == "greek_letter"
            and not row["explanation_content"]["de"]["greek_letter"]["canonical_notations"]]
    for row in zero:
        for locale in LOCALES:
            statement = build_53.escape(row["explanation_content"][locale]["greek_letter"]["no_canonical_use"])
            ensure(statement in page, "OVERVIEW", f"the statement of {row['id']}.{locale} is not shown")
    for key in context["sources"]["merge"]["overview"]["sample_cards"]:
        start = page.find(f'<section class="card" id="card-{key}">')
        ensure(start >= 0, "OVERVIEW", f"sample card {key} is missing")
        card = page[start:page.find("</section>", start)]
        row = next(r for r in context["v3_records"] if r["id"] == key)
        if row["explanation_kind"] == "greek_letter":
            for locale in LOCALES:
                block = row["explanation_content"][locale]["greek_letter"]
                heading = context["rule"].GREEK_HEADINGS[locale]
                if block["canonical_notations"]:
                    ensure(heading in card, "OVERVIEW", f"sample card {key}.{locale} lost its heading")
                else:
                    ensure(heading not in card and build_53.escape(block["no_canonical_use"]) in card, "OVERVIEW",
                           f"sample card {key}.{locale} must show the statement instead of the heading")
    topics = build_53.topic_ids(context["sources"]["classes"])
    missing = [key for key in topics if f'id="topic-{key}"' not in page]
    ensure(not missing, "OVERVIEW", f"topic classes missing from the overview: {missing}")
    return {"bytes": len(products["sample-53.html"]), "zero_cards_shown": len(zero), "topics": len(topics),
            "sample_cards": len(context["sources"]["merge"]["overview"]["sample_cards"])}


# ---------------------------------------------------------------- BUILD, COUNTS, PINS

def check_build(products):
    for name in build_53.PRODUCTS:
        path = ROOT / name
        ensure(path.is_file() and path.read_bytes() == products[name], "BUILD",
               f"{name} differs from the build of the sources; a hand edit or an order-47/48 builder wrote it. "
               f"Repair: {build_53.REPAIR}")
    return len(build_53.PRODUCTS)


def check_counts(context, sets, explanations):
    expected = context["sources"]["merge"]["input"]["expected"]
    got = {key: sets[key] for key in ("topic_classes_per_package", "tasks_per_package", "new_symbols_per_package",
                                      "explanations_per_package", "old_explanation_owners", "memberships_per_package",
                                      "external_dependencies")}
    got.update({"greek_cards": explanations["greek_cards"], "greek_notations": explanations["greek_notations"],
                "greek_cards_without_use": len(explanations["greek_without_use"])})
    for key, value in expected.items():
        ensure(got.get(key) == value, "COUNTS", f"{key}: expected {value}, got {got.get(key)}")
    return got


def check_pins(context):
    merge = context["sources"]["merge"]["input"]
    manifest = ROOT / merge["delivery_manifest"]
    ensure(sha256(manifest) == merge["delivery_manifest_sha256"], "PINS", f"{merge['delivery_manifest']} itself changed")
    delivered = 0
    for line in manifest.read_text().splitlines():
        digest, name = line.split("  ", 1)
        ensure((ROOT / name).is_file() and sha256(ROOT / name) == digest, "PINS", f"package file changed since 52e: {name}")
        delivered += 1
    pre = ROOT / PRE_53_MANIFEST
    ensure(pre.is_file(), "PINS", f"{PRE_53_MANIFEST} is missing")
    listed, differing = set(), []
    for line in pre.read_text().splitlines():
        digest, name = line.split("  ", 1)
        listed.add(name)
        if not (ROOT / name).is_file() or sha256(ROOT / name) != digest:
            differing.append(name)
    ensure(sorted(differing) == sorted(CHANGED_PRE_53), "PINS",
           f"pre-53 files that changed: {sorted(differing)}; only {sorted(CHANGED_PRE_53)} may change")
    # Finder's .DS_Store is operating-system metadata, not content; every other new file must be declared.
    present = {path.relative_to(ROOT).as_posix() for path in ROOT.rglob("*") if path.is_file() and path.name != ".DS_Store"}
    unexpected = sorted(name for name in present - listed - NEW_FILES if not name.startswith(NEW_DIRECTORIES))
    ensure(not unexpected, "PINS", f"unexpected files in the tree: {unexpected[:5]}")
    delivery = ROOT / DELIVERY_53_MANIFEST
    ensure(delivery.is_file() and sha256(delivery) == DELIVERY_53_SHA256, "PINS",
           f"{DELIVERY_53_MANIFEST}, the end-state manifest of order 53, is missing or changed")
    entries = [line.split("  ", 1) for line in delivery.read_text().splitlines()]
    since_53 = sorted(name for digest, name in entries if not (ROOT / name).is_file() or sha256(ROOT / name) != digest)
    ensure(since_53 == sorted(CHANGED_SINCE_53), "PINS",
           f"files of the order-53 delivery that changed: {since_53}; only {sorted(CHANGED_SINCE_53)} may change (order 53a)")
    return {"delivery_52e": delivered, "pre_53_files": len(listed), "changed_pre_53_files": sorted(differing),
            "new_files": sorted(name for name in present - listed), "delivery_53_files": len(entries),
            "changed_since_53": since_53}


# ---------------------------------------------------------------- main

def run():
    products, context = build_53.build()
    result = {}
    result["rule"] = check_rule(context)
    result["rule_equality"] = check_rule_equality(context)
    result["sets"] = check_sets(context)
    result["duplicates"] = check_duplicates(context, products)
    result["gaps"] = check_gaps(context)
    result["v2"] = check_v2(context, products)
    result["conflicts"] = check_conflicts(context)
    result["coverage"] = check_coverage(context)
    result["stages"] = stage_diagnostics(context)
    result["explanations"] = check_explanations(context)
    result["v3"] = check_v3(context, products)
    result["render"] = check_render(context)
    result["order"] = check_order(context, products)
    result["overview"] = check_overview(context, products)
    result["build"] = check_build(products)
    result["counts"] = check_counts(context, result["sets"], result["explanations"])
    result["pins"] = check_pins(context)
    return result


def summary_lines(r):
    e, c, v2 = r["explanations"], r["coverage"], r["v2"]
    return [
        f"PASS RULE: writing_rule.py imported once, the four package copies are byte-identical ({r['rule']['sha256'][:12]}); "
        f"its constants hold on the 320 old IDs ({r['rule']['base_recognised']} recognised notations); the layer of orders 53 "
        f"and 53a recognises {', '.join(r['rule']['layer'])}; {r['rule']['recognised']} recognised notations: the "
        f"{r['rule']['composed']} keyboard-composed catalog notations and {', '.join(r['rule']['written_layer'])}.",
        "PASS RULE.EQUAL: the imported rule reproduces the four package verdicts: " + "; ".join(
            f"{batch} {v['function_values']} function values, {v['probabilities']} probabilities, {v['open']} open"
            for batch, v in r["rule_equality"].items()) + ".",
        f"PASS SETS: {r['sets']['topic_classes']} topic classes in four disjoint packages "
        f"{'/'.join(str(v) for v in r['sets']['topic_classes_per_package'].values())}; {r['sets']['tasks']} task IDs; "
        f"old explanation owners {'/'.join(str(v) for v in r['sets']['old_explanation_owners'].values())} as contract 52 section 4 computes them.",
        "PASS DUPLICATE: " + "; ".join(f"{d['retired']} -> {d['kept']} (one schema, one ID, stage {d['stage']}, read by "
                                       f"{', '.join(d['tasks_reading_kept_id'])})" for d in r["duplicates"]) + ".",
        f"PASS GAPS: {len(r['gaps'])} declared task gaps, each written in its tasks and demanded by the rule: " + "; ".join(
            f"{g['symbol_id']} -> {g['topic_class_id']} ({', '.join(g['tasks'])})" for g in r["gaps"]) + ".",
        f"PASS V2: {v2['records']} records = {v2['old']} old (V1 order, unchanged outside class_ids, order-47 classes kept, "
        f"{v2['added_old_memberships']} package memberships added) + {v2['new']} new (package records, {v2['gap_memberships']} gap memberships); "
        f"one stage each; {len(v2['empty_topics'])} empty topics; schema-valid.",
        f"PASS CONFLICT: {r['conflicts']['distinct_latex']} distinct LaTeX strings; no shared label except the old pair quadrat/quadrat-figur.",
        f"PASS COVERAGE: {c['tasks']} tasks in {c['classes']} classes (min {c['min_tasks_per_class']}); every required ID is a member "
        f"of its task class ({c['listed_keyboard_ids']} listed keyboard IDs); {len(c['dependencies_closed'])} external dependencies closed; "
        f"writing rule 0 findings, 0 open; layer {c['layer_stats']}.",
        f"PASS EXPLANATIONS: {e['explanations']} = one per symbol, forms {e['kinds']}; speech {e['speech_modes']}; "
        f"{e['greek_cards']} Greek cards with {e['greek_notations']} notations, without use: {', '.join(e['greek_without_use'])}.",
        f"PASS V3: {r['v3']['records']} records, composed Markdown {r['v3']['markdown_characters']} characters, "
        f"conditional card structure shown, schema-valid.",
        f"PASS RENDER: {r['render']['cards']} cards through render_explanations.mjs (KaTeX {r['render']['katex']}); "
        f"signature-free {r['render']['signature_free']}; strict formulas {r['render']['strict_formulas']}.",
        f"PASS ORDER: {r['order']['entries']} entries by the order-47 rule; {len(r['order']['old_symbols_with_new_priority_topic'])} "
        f"old symbols with a new priority topic, {r['order']['old_symbols_with_new_rank']} with a new rank; {r['order']['notation_only']} notation-only.",
        f"PASS OVERVIEW: sample-53.html offline, {r['overview']['topics']} topic classes, {r['overview']['sample_cards']} sample cards, "
        f"{r['overview']['zero_cards_shown']} zero cards with their statement.",
        f"PASS BUILD: {r['build']} products equal a fresh build of the sources.",
        f"PASS COUNTS: the input quantities of the 52e acceptance hold.",
        f"PASS PINS: {r['pins']['delivery_52e']}/130 package files as delivered by 52e; of {r['pins']['pre_53_files']} pre-53 files "
        f"exactly {', '.join(r['pins']['changed_pre_53_files'])} changed; no unexpected file; of {r['pins']['delivery_53_files']} "
        f"files of the order-53 delivery exactly {', '.join(r['pins']['changed_since_53'])} changed (order 53a).",
        f"INFO STAGES (diagnostic, no rule change): {r['stages']['references_above_task_stage']} required references above their task stage; "
        f"{r['stages']['tasks_fully_in_exact_stage']}/{r['stages']['tasks']} tasks fully inside the exact stage, "
        f"{r['stages']['tasks_fully_in_cumulative_stage']}/{r['stages']['tasks']} inside the cumulative stage.",
    ]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--json", action="store_true", help="print all computed evidence as JSON")
    args = parser.parse_args()
    try:
        result = run()
    except (CheckError, build_53.BuildError, rule_53.RuleError, OSError, KeyError, ValueError, TypeError) as error:
        print(f"FAIL {error}")
        return 1
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print("\n".join(summary_lines(result)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
