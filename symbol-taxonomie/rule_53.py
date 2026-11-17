"""The writing rule of the symbol packages, applied to the merged catalog (order 53).

The rule of the four packages 52a-52d (writing_rule.py, order 52e) is imported
unchanged, from exactly one package copy, after proving that all four copies
are byte-identical. Nothing here writes a file.

The merge adds three catalog notations that consist of keyboard characters only
(point-coordinates P(x|y), graph-vertex-edge-pair G=(V,E), linear-function-form
f(x)=mx+b). The package rule was built to fail loudly on exactly that case
(order 52e: "Kommt eine siebte hinzu, bricht jeder Prüfer laut ab."). Decision
of 2026-09-26 (order 53, stop 3): recognise exactly these three in one declared,
additive layer; the package rule stays untouched and keeps checking the 320 old
catalog entries it was built for, the layer covers the rest of the catalog.

Order 53a (2026-10-02) adds two notations to the layer whose catalog LaTeX is
not keyboard-composed: defined-as (\\coloneqq, which a task types as :=) and
augmented-matrix (an array in brackets with a vertical rule in its column
specification). The one-time structure comparison of order 53 had found both
task gaps, but no guard knew the two notations: with either gap removed from
merge-53.json every check stayed green (acceptance of order 53, probes G1 and
G2). The layer recognises them in both directions like the first three.
"""

import hashlib
import importlib.util
import re
import sys

from pathlib import Path

sys.dont_write_bytecode = True

ROOT = Path(__file__).resolve().parent
PACKAGES = ("52a", "52b", "52c", "52d")
RULE_FILE = "writing_rule.py"

# The three keyboard-composed catalog notations the merge adds, and nothing else.
KEYBOARD_LAYER = ("point-coordinates", "graph-vertex-edge-pair", "linear-function-form")
# Two more catalog notations of the merge that tasks write (order 53a). Their own
# LaTeX is a command or an environment, so the keyboard-composed set does not hold them.
WRITTEN_LAYER = ("defined-as", "augmented-matrix")
LAYER_NOTATIONS = KEYBOARD_LAYER + WRITTEN_LAYER

# G=(V,E): a capital letter set equal to a pair whose second part is a capital
# letter; the vertex part may be an expression, as in G = (X ∪ Y, E).
VERTEX_EDGE_PAIR = re.compile(r"(?<![A-Za-z\\])[A-Z]\s*=\s*\(\s*[^(),]+?\s*,\s*[A-Z]\s*\)")
# f(x)=mx+b, y=mx+b: slope and intercept written as letters. Writing this general
# form needs linear-function-form. A concrete line such as f(x)=2x+1 is a
# function value under the package rule and needs no listing, but it does count
# as a use when a task lists linear-function-form (the reverse direction).
_NAME = r"(?:(?<![A-Za-z\\])[A-Za-z]\s*\(\s*(?P<var>[a-z])\s*\)|(?<![A-Za-z\\])y(?=\s*=))\s*=\s*"
_NUMBER = r"(?:\d+(?:\{,\}\d+|[.,]\d+)?|\\frac\{[^{}]*\}\{[^{}]*\})"
LINEAR_FORM = re.compile(_NAME + r"[a-z]\s*(?:\\cdot\s*)?(?P<var2>[a-z])\s*\+\s*[a-z](?![A-Za-z(_^{])")
LINEAR_USE = re.compile(_NAME + r"-?\s*(?:" + _NUMBER + r"|[a-z])?\s*(?:\\cdot\s*)?(?P<var2>[a-z])\s*[+-]\s*(?:"
                        + _NUMBER + r"|[a-z])(?![A-Za-z(_^{0-9])")
# The definition sign: := as typed, its Unicode sign, or the catalog command
# \coloneqq. The grammar sign ::= is not a definition sign.
DEFINITION_SIGN = re.compile(r"(?<!:):=|≔|\\coloneqq(?![A-Za-z])")
# A matrix with a vertical rule: an array inside round or square brackets whose
# column specification holds a rule between two columns, as in
# (\begin{array}{ccc|c} ... ); normalise has already removed \left and \right.
# An array without brackets, such as the table of values \begin{array}{c|ccc}
# of 52a-funktion-02, is a table (tabellenraster), not a matrix.
AUGMENTED_MATRIX = re.compile(r"[(\[]\s*\\begin\{array\}\{\s*[clr][clr\s]*\|[clr|\s]*[clr]\s*\}")


class RuleError(Exception):
    """A violated rule of order 53 for the merged catalog."""


def require(condition, code, message):
    if not condition:
        raise RuleError(f"{code}: {message}")


def package_copies(root=ROOT):
    return [root / "batches" / batch / RULE_FILE for batch in PACKAGES]


def load_package_rule(root=ROOT):
    """Import the package rule once, after proving the four copies are identical."""
    digests = {}
    for path in package_copies(root):
        require(path.is_file(), "RULE.COPY", f"missing package rule {path.relative_to(root)}")
        digests[path.relative_to(root).as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
    require(len(set(digests.values())) == 1, "RULE.COPY",
            f"the four package copies of {RULE_FILE} differ: {digests}")
    source = package_copies(root)[0]
    spec = importlib.util.spec_from_file_location("writing_rule_52e", source)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module, digests


def layer_hits(formula, mode, rule, uses=False):
    """The layer notations as written in one formula (LaTeX) or text (plain).

    uses=True also counts concrete lines as uses of the general line form; this
    is the reverse direction only (a listed ID must be written).
    """
    hits = {name: [] for name in LAYER_NOTATIONS}
    hits["point-coordinates"] = [application["text"] for application in rule.applications(formula, mode)
                                 if application["role"] == "point"]
    hits["graph-vertex-edge-pair"] = VERTEX_EDGE_PAIR.findall(formula)
    line = LINEAR_USE if uses else LINEAR_FORM
    hits["linear-function-form"] = [match.group(0) for match in line.finditer(formula)
                                    if match.group("var") in (None, match.group("var2"))]
    hits["defined-as"] = [match.group(0) for match in DEFINITION_SIGN.finditer(formula)]
    hits["augmented-matrix"] = [match.group(0) for match in AUGMENTED_MATRIX.finditer(formula)]
    return hits


def layer_carriers(catalog, rule):
    """For each layer notation, the catalog IDs whose LaTeX or insert writes it."""
    carriers = {name: set() for name in LAYER_NOTATIONS}
    for identifier, row in catalog.items():
        for template in rule.id_templates(row):
            for name, found in layer_hits(rule.normalise(template), "latex", rule).items():
                if found:
                    carriers[name].add(identifier)
    return carriers


def composed_notations(catalog, rule):
    """Catalog IDs whose LaTeX consists of keyboard characters only, without the eight direct signs."""
    return {identifier for identifier, row in catalog.items()
            if rule.KEYBOARD_CHARACTERS.fullmatch(row["latex"]) and identifier not in rule.KEYBOARD_DIRECT_IDS}


def check_rule_constants(rule, old_catalog, merged_catalog):
    """The package constants on the old catalog, the layer on everything the merge adds.

    Returns the number of notations the package rule recognises, the number of
    keyboard-composed catalog notations and the number of all recognised notations.
    """
    base = rule.check_rule_constants(old_catalog)
    require(set(old_catalog) <= set(merged_catalog), "RULE", "the merged catalog lost an old catalog ID")
    composed = composed_notations(merged_catalog, rule)
    keyboard = set(rule.RECOGNISED_NOTATIONS) | set(KEYBOARD_LAYER)
    require(composed == keyboard, "RULE",
            f"keyboard-composed notations without a recognition rule: {sorted(composed - keyboard)}; "
            f"rules without a catalog notation: {sorted(keyboard - composed)}")
    recognised = keyboard | set(WRITTEN_LAYER)
    require(len(recognised) == len(rule.RECOGNISED_NOTATIONS) + len(LAYER_NOTATIONS), "RULE",
            "a notation is recognised twice: the package rule and the two layer groups must be disjoint")
    unknown = sorted(set(LAYER_NOTATIONS) - set(merged_catalog))
    require(not unknown, "RULE", f"layer notations that are no catalog ID: {unknown}")
    require(not set(LAYER_NOTATIONS) & set(old_catalog), "RULE", "a layer notation must be new in the merge")
    carriers = layer_carriers(merged_catalog, rule)
    for name in LAYER_NOTATIONS:
        require(name in carriers[name], "RULE", f"the layer does not recognise {name} in its own LaTeX")
    return base, len(composed), len(recognised)


def check_layer(tasks, catalog, mode, rule):
    """The layer notations in both directions: written means listed, listed means written."""
    carriers = layer_carriers(catalog, rule)
    findings = []
    stats = {name: 0 for name in LAYER_NOTATIONS}
    for task in tasks:
        required = set(task["required_symbol_ids"])
        written = {name: [] for name in LAYER_NOTATIONS}
        used = {name: [] for name in LAYER_NOTATIONS}
        for formula in rule.task_formulas(task, mode):
            for name, found in layer_hits(formula, mode, rule).items():
                written[name].extend(found)
            for name, found in layer_hits(formula, mode, rule, uses=True).items():
                used[name].extend(found)
        for name in LAYER_NOTATIONS:
            stats[name] += len(written[name])
            if written[name] and not carriers[name] & required:
                findings.append({"task": task["id"], "symbol_id": name,
                                 "message": f"writes {written[name][0]} but lists no {name}"})
            if name in required and not used[name]:
                findings.append({"task": task["id"], "symbol_id": name,
                                 "message": f"lists {name}, but its notation is never written"})
    return findings, stats
