"""Ein kleiner JSON-Schema-Pruefer — der Importvertrag der Symbol-Stammdaten.

## Warum hier ein eigener Pruefer steht

Auftrag 27 §3.4 verlangt, dass der Importer **gegen die Schemata in
`symbol-taxonomie/schema/`** prueft: „Ein Importer, der gegen diese Schemata
prueft, faellt bei einer kaputten Lieferung auf, statt sie zu schreiben."
`jsonschema` ist nicht installiert, und §4 sagt, dass eine neue Abhaengigkeit
gemeldet und nicht mitgebracht wird. Der benutzte Ausschnitt von JSON Schema ist
klein und vollstaendig hier abgedeckt.

## Die Eigenschaft, auf die es ankommt

**Ein unbekanntes Schluesselwort ist ein Fehler, keine Auslassung.** Ein
Teilpruefer, der still ueberliest, was er nicht kennt, ist schlimmer als keiner:
Er behauptet eine Pruefung, die nicht stattfindet. Waechst das Schema morgen um
ein `multipleOf`, faellt der Import hier auf — und jemand entscheidet, ob das
Schluesselwort gebraucht wird, statt dass es unbemerkt wirkungslos bleibt.

Abgedeckt sind: `type`, `enum`, `const`, `required`, `properties`,
`additionalProperties`, `propertyNames`, `pattern`, `minLength`, `maxLength`,
`minimum`, `maximum`, `items`, `minItems`, `maxItems`, `uniqueItems`,
`minProperties`, `dependentRequired`, `$ref` auf `#/$defs/...` und die reinen
Beschreibungsfelder `$schema`, `$id`, `title`, `description`, `$defs`.

## Was Auftrag 34 hinzugefuegt hat

`minProperties` und `additionalProperties` **als Teilschema**. Beides kam mit
den Sprachobjekten: `{"de": "..."}` hat keine bekannten Eigenschaftsnamen, also
beschreibt `additionalProperties` den Wert **jeder** Sprache und
`propertyNames` ihren Schluessel. Bis dahin kannte dieser Pruefer
`additionalProperties` nur als `false`.

Es ist ausdruecklich **keine Sonderbehandlung fuer Sprachen**: `propertyNames`
und `additionalProperties` sind der allgemeine Weg, eine Abbildung mit offenem
Schluesselraum zu beschreiben. Eine weitere Sprache aendert an diesem Pruefer
nichts mehr.

## What order 49 added

> `app/storage/schemapruefung.py` kennt heute weder
> `if`/`then`/`else`/`oneOf`/`allOf`/`not` noch Verweise auf andere Dateien und
> lehnt Unbekanntes laut ab. Erweitere ihn um genau das Nötige, **ohne neue
> Dependency**. Eine Prüfung, die ein Schlüsselwort still überspringt, ist
> ausgeschlossen.
>
> — order 49 §1, quoted, not translated

"Genau das Nötige" is what the three schemas of the delivery use
(`klassen-v2.schema.json`, `symbole-v2.schema.json`, `symbole-v3.schema.json`,
and through their references `symbole.schema.json`) — read off those files, not
guessed:

| New | Where the delivery needs it |
|---|---|
| `allOf`, `oneOf`, `not`, `if`/`then`/`else` | typed blocks, speech modes, the Greek card |
| `anyOf` | `klassen-v2.schema.json`: a stage class carries neither `art` nor `parent_id` |
| `maxProperties` | the content of an explanation: three or four members |
| a schema that is `true` or `false` | `"relation": false` — "this member must not be there" |
| `$ref` into another file | `symbole.schema.json#/$defs/symbol/properties/id` |

Three things changed with them, because each was a place where a check could be
**skipped without a word**:

1. **The schema is walked before any datum is judged** (`_walk()`). Until order
   49 an unknown keyword was found only when a datum reached the schema node
   that carried it; one in a branch no datum took — the `then` of a condition
   that never held — passed unseen. Every schema node that could ever be applied
   is now looked at first, whatever the data.
2. **A schema node that is `false` is applied.** `"properties": {"relation":
   false}` used to be passed over, because only objects were followed.
3. **Keywords next to a `$ref` are applied.** The reference used to end the
   judgement of its node; a `maxLength` beside it was never asked.

**Another file is a document the caller handed in, never a path.** `pruefe()`
takes the other documents by name (`dokumente`); a reference to a name that was
not handed in is a `SchemaError`. Nothing here opens a file or a connection.

**`$` means the end of the text.** JSON Schema patterns are ECMA 262: `$`
matches at the very end. Python's `re` also lets it match before a final line
break, so `"abc\\n"` passed `^[a-z]+$` (report 53 §13 names it). A pattern that
ends in `$` is therefore compiled with `\\Z` in its place.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Final

#: Schluesselwoerter ohne Wirkung auf die Gueltigkeit. Nur Beschreibung.
BESCHREIBEND: Final = frozenset({"$schema", "$id", "title", "description", "$defs", "$comment"})

#: Was `type` bedeuten kann.
_TYPEN: Final[dict[str, tuple[type, ...] | None]] = {
    "object": (dict,),
    "array": (list,),
    "string": (str,),
    "number": (int, float),
    "integer": (int,),
    "boolean": (bool,),
    "null": None,
}

#: Keywords whose value is **one** schema, a list of schemas, or a map of schemas.
#: The walk and the judgement follow exactly these — a keyword that carries a
#: schema and stood in none of the three would be a schema nobody looks into.
_ONE_SCHEMA: Final = ("not", "if", "then", "else", "propertyNames")
_SCHEMA_OR_FLAG: Final = ("items", "additionalProperties")
_SCHEMA_LISTS: Final = ("allOf", "anyOf", "oneOf")
_SCHEMA_MAPS: Final = ("properties",)

#: The name the root document goes by in messages when the caller gives none.
ROOT_DOCUMENT: Final = "<schema>"

#: How many findings of a failed alternative a `oneOf`/`anyOf` finding quotes.
_QUOTED_FINDINGS: Final = 3


class SchemaError(RuntimeError):
    """Das Schema selbst ist unbrauchbar — etwa weil es etwas verlangt, das
    dieser Pruefer nicht kennt."""


class LieferungUngueltigError(RuntimeError):
    """Die Lieferung passt nicht auf ihr Schema.

    Traegt alle Befunde, nicht nur den ersten: Wer eine Stammdatendatei
    repariert, will die Liste und nicht zwanzig Durchlaeufe.
    """

    def __init__(self, quelle: str, befunde: list[str]) -> None:
        super().__init__(f"{quelle}: {len(befunde)} Befund(e) — " + "; ".join(befunde[:10]))
        self.quelle = quelle
        self.befunde = befunde


@dataclass(frozen=True)
class _Dokumente:
    """The root document and the others the caller handed in, by name.

    A local reference (`#/$defs/x`) is resolved in the document its schema node
    stands in — so every node is judged together with the name of its document.
    """

    wurzel: str
    alle: Mapping[str, Any]
    #: The schema nodes `_walk()` has looked at, by identity. The judgement
    #: refuses a node that is not among them: "every node that is applied was
    #: checked for keywords first" is then a property the code holds itself to,
    #: not one that rests on two traversals happening to agree.
    gesehen: set[int]

    def loese(self, ref: str, aktuell: str) -> tuple[Any, str]:
        """`(schema, name of its document)` for a `$ref` found in `aktuell`."""
        datei, trenner, zeiger = ref.partition("#")
        if not trenner:
            raise SchemaError(
                f"Reference {ref!r} names no place inside a document (no '#'). Only "
                f"references of the form 'file.json#/pointer' or '#/pointer' are resolved."
            )
        name = datei or aktuell
        if name not in self.alle:
            raise SchemaError(
                f"Reference {ref!r} points into {name!r}, a document that was not handed "
                f"in. Known are: {sorted(self.alle)}. Another file is a document the "
                f"caller names, never a path this checker opens."
            )
        ziel: Any = self.alle[name]
        if zeiger and not zeiger.startswith("/"):
            raise SchemaError(f"Reference {ref!r} carries no JSON pointer ('#/...').")
        for roh in zeiger.split("/")[1:]:
            teil = roh.replace("~1", "/").replace("~0", "~")
            if not isinstance(ziel, dict) or teil not in ziel:
                raise SchemaError(f"Verweis {ref!r} zeigt ins Leere.")
            ziel = ziel[teil]
        if not isinstance(ziel, dict | bool):
            raise SchemaError(f"Verweis {ref!r} zeigt nicht auf ein Schema.")
        return ziel, name


def pruefe(
    daten: Any,
    schema: dict[str, Any],
    *,
    quelle: str,
    dokumente: Mapping[str, dict[str, Any]] | None = None,
) -> None:
    """Prueft `daten` gegen `schema` und wirft mit allen Befunden.

    `dokumente` (since order 49): the other schema documents a `$ref` may point
    into, by the file name the reference uses — `{"symbole.schema.json": {...}}`.
    Without it only local references resolve.

    **The schema is judged first, the data second.** `SchemaError` therefore
    never depends on what the data happen to reach.
    """
    alle: dict[str, Any] = dict(dokumente or {})
    if ROOT_DOCUMENT in alle:
        raise SchemaError(f"{ROOT_DOCUMENT!r} is the name of the root document.")
    alle[ROOT_DOCUMENT] = schema
    kontext = _Dokumente(wurzel=ROOT_DOCUMENT, alle=alle, gesehen=set())

    _walk(schema, ROOT_DOCUMENT, kontext, "$")

    befunde: list[str] = []
    _pruefe(daten, schema, ROOT_DOCUMENT, kontext, "$", befunde)
    if befunde:
        raise LieferungUngueltigError(quelle, befunde)


# --- The schema, judged before any datum ------------------------------------------


def _walk(schema: Any, dokument: str, kontext: _Dokumente, ort: str) -> None:
    """Looks at every schema node that could ever be applied — **whatever the data**.

    Followed are the keywords that carry a schema and every `$ref`; `$defs` is
    not, because a definition nobody refers to is never applied (and the
    delivery uses one as a mere folder of definitions: `kindBlock`). A node is
    visited once; that is what ends a schema that refers to itself.
    """
    if isinstance(schema, bool):
        return
    if not isinstance(schema, dict):
        raise SchemaError(f"{ort}: a schema is an object or true/false, not {schema!r}.")
    if id(schema) in kontext.gesehen:
        return
    kontext.gesehen.add(id(schema))

    unbekannt = set(schema) - BESCHREIBEND - _BEKANNTE_SCHLUESSELWOERTER
    if unbekannt:
        raise SchemaError(
            f"{ort}: Schluesselwort(er) {sorted(unbekannt)} kennt dieser Pruefer nicht. "
            f"Ein still ueberlesenes Schluesselwort waere eine behauptete Pruefung, "
            f"die nicht stattfindet."
        )
    if ("then" in schema or "else" in schema) and "if" not in schema:
        # JSON Schema ignores them without `if`. Ignoring is what this file does not do.
        raise SchemaError(f"{ort}: 'then'/'else' without 'if' would never be applied.")
    if "type" in schema:
        namen = schema["type"] if isinstance(schema["type"], list) else [schema["type"]]
        fremd = [name for name in namen if name not in _TYPEN]
        if fremd:
            raise SchemaError(f"Unbekannter Typ {fremd[0]!r} im Schema.")
    if "pattern" in schema:
        _muster(str(schema["pattern"]))

    if "$ref" in schema:
        ziel, name = kontext.loese(str(schema["$ref"]), dokument)
        _walk(ziel, name, kontext, f"{ort}→{schema['$ref']}")
    for wort in (*_ONE_SCHEMA, *_SCHEMA_OR_FLAG):
        if wort in schema:
            _walk(schema[wort], dokument, kontext, f"{ort}/{wort}")
    for wort in _SCHEMA_LISTS:
        if wort in schema:
            teile = schema[wort]
            if not isinstance(teile, list) or not teile:
                raise SchemaError(f"{ort}: {wort!r} must be a non-empty list of schemas.")
            for nummer, teil in enumerate(teile):
                _walk(teil, dokument, kontext, f"{ort}/{wort}[{nummer}]")
    for wort in _SCHEMA_MAPS:
        if wort in schema:
            if not isinstance(schema[wort], dict):
                raise SchemaError(f"{ort}: {wort!r} must be an object of schemas.")
            for name, teil in schema[wort].items():
                _walk(teil, dokument, kontext, f"{ort}/{wort}/{name}")


# --- The data --------------------------------------------------------------------


def _passt(wert: Any, schema: Any, dokument: str, kontext: _Dokumente, ort: str) -> list[str]:
    """The findings of one schema on one value — collected apart, for the
    keywords that ask *whether* a schema holds (`anyOf`, `oneOf`, `not`, `if`).
    """
    befunde: list[str] = []
    _pruefe(wert, schema, dokument, kontext, ort, befunde)
    return befunde


def _pruefe(
    wert: Any, schema: Any, dokument: str, kontext: _Dokumente, ort: str, befunde: list[str]
) -> None:
    if schema is True:
        return
    if schema is False:
        befunde.append(f"{ort}: must not be there (the schema allows nothing here)")
        return
    if id(schema) not in kontext.gesehen:
        raise SchemaError(
            f"{ort}: a schema node is applied that the walk over the schema did not "
            f"look at. Its keywords were never checked; nothing is judged with it."
        )

    if "$ref" in schema:
        ziel, name = kontext.loese(str(schema["$ref"]), dokument)
        _pruefe(wert, ziel, name, kontext, ort, befunde)
        # No `return`: what stands next to the reference applies as well.

    if "type" in schema and not _passt_typ(wert, schema["type"]):
        befunde.append(f"{ort}: erwartet {schema['type']}, ist {type(wert).__name__}")
        return
    if "const" in schema and wert != schema["const"]:
        befunde.append(f"{ort}: erwartet den festen Wert {schema['const']!r}")
    if "enum" in schema and wert not in schema["enum"]:
        befunde.append(f"{ort}: {wert!r} steht nicht in {schema['enum']}")

    if isinstance(wert, str):
        _pruefe_text(wert, schema, ort, befunde)
    elif isinstance(wert, bool):
        pass  # `bool` ist in Python eine Zahl; als Zahl geprueft waere es Unsinn.
    elif isinstance(wert, int | float):
        _pruefe_zahl(float(wert), schema, ort, befunde)
    elif isinstance(wert, list):
        _pruefe_liste(wert, schema, dokument, kontext, ort, befunde)
    elif isinstance(wert, dict):
        _pruefe_objekt(wert, schema, dokument, kontext, ort, befunde)

    _pruefe_verknuepfungen(wert, schema, dokument, kontext, ort, befunde)


def _pruefe_verknuepfungen(
    wert: Any,
    schema: dict[str, Any],
    dokument: str,
    kontext: _Dokumente,
    ort: str,
    befunde: list[str],
) -> None:
    """`allOf`, `anyOf`, `oneOf`, `not` and `if`/`then`/`else` (order 49)."""
    for teil in schema.get("allOf", []):
        _pruefe(wert, teil, dokument, kontext, ort, befunde)

    if "anyOf" in schema:
        versuche = [_passt(wert, teil, dokument, kontext, ort) for teil in schema["anyOf"]]
        if all(versuche):
            befunde.append(
                f"{ort}: fits none of the {len(versuche)} alternatives (anyOf); "
                f"the closest fails with: {_naechster(versuche)}"
            )

    if "oneOf" in schema:
        versuche = [_passt(wert, teil, dokument, kontext, ort) for teil in schema["oneOf"]]
        treffer = [nummer for nummer, versuch in enumerate(versuche) if not versuch]
        if not treffer:
            befunde.append(
                f"{ort}: fits none of the {len(versuche)} alternatives (oneOf); "
                f"the closest fails with: {_naechster(versuche)}"
            )
        elif len(treffer) > 1:
            befunde.append(
                f"{ort}: fits {len(treffer)} alternatives at once (oneOf demands exactly "
                f"one): {treffer}"
            )

    if "not" in schema and not _passt(wert, schema["not"], dokument, kontext, ort):
        befunde.append(f"{ort}: fits a schema it must not fit (not)")

    if "if" in schema:
        zweig = "else" if _passt(wert, schema["if"], dokument, kontext, ort) else "then"
        if zweig in schema:
            _pruefe(wert, schema[zweig], dokument, kontext, ort, befunde)


def _naechster(versuche: list[list[str]]) -> str:
    """The findings of the alternative that came closest — the fewest findings."""
    naechster = min(versuche, key=len)
    return "; ".join(naechster[:_QUOTED_FINDINGS])


def _muster(muster: str) -> re.Pattern[str]:
    """The pattern, with `$` meaning the end of the text — see the module head.

    Only a `$` that **ends** the pattern is rewritten, and only when it is not
    escaped: that is the anchor every pattern of the delivery uses. A `$` inside
    a character class or in the middle of a pattern stays what Python makes of
    it.
    """
    quelle = muster
    if muster.endswith("$"):
        backslashes = len(muster) - 1 - len(muster[:-1].rstrip("\\"))
        if backslashes % 2 == 0:
            quelle = muster[:-1] + r"\Z"
    try:
        return re.compile(quelle)
    except re.error as fehler:
        raise SchemaError(f"Pattern {muster!r} does not compile: {fehler}") from fehler


def _pruefe_text(wert: str, schema: dict[str, Any], ort: str, befunde: list[str]) -> None:
    if "minLength" in schema and len(wert) < int(schema["minLength"]):
        befunde.append(f"{ort}: kuerzer als {schema['minLength']} Zeichen")
    if "maxLength" in schema and len(wert) > int(schema["maxLength"]):
        befunde.append(f"{ort}: laenger als {schema['maxLength']} Zeichen")
    if "pattern" in schema and _muster(str(schema["pattern"])).search(wert) is None:
        # Der Wert wird genannt, weil Stammdaten keine Nutzdaten sind: Es ist
        # unsere eigene kuratierte Lieferung, und ohne den Wert ist der Befund
        # nicht reparierbar.
        befunde.append(f"{ort}: {wert!r} passt nicht auf {schema['pattern']!r}")


def _pruefe_zahl(wert: float, schema: dict[str, Any], ort: str, befunde: list[str]) -> None:
    if "minimum" in schema and wert < float(schema["minimum"]):
        befunde.append(f"{ort}: kleiner als {schema['minimum']}")
    if "maximum" in schema and wert > float(schema["maximum"]):
        befunde.append(f"{ort}: groesser als {schema['maximum']}")


def _pruefe_liste(
    wert: list[Any],
    schema: dict[str, Any],
    dokument: str,
    kontext: _Dokumente,
    ort: str,
    befunde: list[str],
) -> None:
    if "minItems" in schema and len(wert) < int(schema["minItems"]):
        befunde.append(f"{ort}: {len(wert)} Eintraege, mindestens {schema['minItems']}")
    if "maxItems" in schema and len(wert) > int(schema["maxItems"]):
        befunde.append(f"{ort}: {len(wert)} Eintraege, hoechstens {schema['maxItems']}")
    if schema.get("uniqueItems") and len(wert) != len({repr(eintrag) for eintrag in wert}):
        befunde.append(f"{ort}: enthaelt Dubletten")
    if "items" in schema:
        for nummer, eintrag in enumerate(wert):
            _pruefe(eintrag, schema["items"], dokument, kontext, f"{ort}[{nummer}]", befunde)


def _pruefe_objekt(
    wert: dict[str, Any],
    schema: dict[str, Any],
    dokument: str,
    kontext: _Dokumente,
    ort: str,
    befunde: list[str],
) -> None:
    eigenschaften = schema.get("properties", {})
    for pflicht in schema.get("required", []):
        if pflicht not in wert:
            befunde.append(f"{ort}: Pflichtfeld {pflicht!r} fehlt")
    if "minProperties" in schema and len(wert) < int(schema["minProperties"]):
        befunde.append(
            f"{ort}: {len(wert)} Eigenschaft(en), mindestens {schema['minProperties']}"
        )
    if "maxProperties" in schema and len(wert) > int(schema["maxProperties"]):
        befunde.append(f"{ort}: {len(wert)} members, at most {schema['maxProperties']}")
    zusaetzlich = schema.get("additionalProperties")
    fremd = sorted(set(wert) - set(eigenschaften))
    if zusaetzlich is False:
        if fremd:
            befunde.append(f"{ort}: unbekannte Felder {fremd}")
    elif isinstance(zusaetzlich, dict):
        # Der offene Schluesselraum: `additionalProperties` beschreibt den Wert
        # jeder nicht einzeln aufgezaehlten Eigenschaft. Bei einem Sprachobjekt
        # ist das der Text jeder Sprache.
        for name in fremd:
            _pruefe(wert[name], zusaetzlich, dokument, kontext, f"{ort}.{name}", befunde)
    if "propertyNames" in schema:
        for name in wert:
            _pruefe(
                name, schema["propertyNames"], dokument, kontext, f"{ort}.<name {name!r}>", befunde
            )
    for name, teilschema in eigenschaften.items():
        # A schema that is `false` is applied like any other (order 49): it is
        # how the delivery says "this member must not be there".
        if name in wert:
            _pruefe(wert[name], teilschema, dokument, kontext, f"{ort}.{name}", befunde)
    for ausloeser, verlangt in schema.get("dependentRequired", {}).items():
        if ausloeser in wert:
            fehlend = [name for name in verlangt if name not in wert]
            if fehlend:
                befunde.append(f"{ort}: {ausloeser!r} verlangt zusaetzlich {fehlend}")


def _passt_typ(wert: Any, erwartet: Any) -> bool:
    namen = erwartet if isinstance(erwartet, list) else [erwartet]
    for name in namen:
        if name not in _TYPEN:
            raise SchemaError(f"Unbekannter Typ {name!r} im Schema.")
        if name == "null":
            if wert is None:
                return True
            continue
        klassen = _TYPEN[name]
        assert klassen is not None  # noqa: S101 - `null` ist oben abgehandelt
        if name in {"number", "integer"} and isinstance(wert, bool):
            # `True` ist in Python eine 1. In JSON ist es keine Zahl.
            continue
        if isinstance(wert, klassen):
            return True
    return False


#: Alles, was `_pruefe` und seine Helfer wirklich auswerten.
_BEKANNTE_SCHLUESSELWOERTER: Final = frozenset(
    {
        "$ref",
        "type",
        "enum",
        "const",
        "required",
        "properties",
        "additionalProperties",
        "propertyNames",
        "pattern",
        "minLength",
        "maxLength",
        "minimum",
        "maximum",
        "items",
        "minItems",
        "maxItems",
        "uniqueItems",
        "minProperties",
        "maxProperties",
        "dependentRequired",
        # Order 49: what the schemas of the merged catalog use on top.
        "allOf",
        "anyOf",
        "oneOf",
        "not",
        "if",
        "then",
        "else",
    }
)
