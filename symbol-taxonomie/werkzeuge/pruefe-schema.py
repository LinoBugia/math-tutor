"""Schemapruefung mit jsonschema (Draft 2020-12). Unabhaengig vom Node-Teil.

Aufruf:  python3 werkzeuge/pruefe-schema.py [wurzel]

`wurzel` ist die Lieferung, die geprueft werden soll; ohne Angabe dieser Ordner.
Der Parameter ist der Grund, warum die Pruefung einer neuen Sprache (Auftrag 34
§8.2) in einer **Kopie** laufen kann, ohne den Bestand anzufassen — und ohne
dass dafuer eine Codezeile geaendert wird.
"""
import json
import pathlib
import sys

from jsonschema import Draft202012Validator

HIER = pathlib.Path(__file__).resolve().parent
WURZEL = pathlib.Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else HIER.parent
PAARE = [("klassen.json", "schema/klassen.schema.json"),
         ("symbole.json", "schema/symbole.schema.json")]

fehler_gesamt = 0
for daten_name, schema_name in PAARE:
    daten = json.loads((WURZEL / daten_name).read_text(encoding="utf-8"))
    schema = json.loads((WURZEL / schema_name).read_text(encoding="utf-8"))
    validator = Draft202012Validator(schema)
    fehler = sorted(validator.iter_errors(daten), key=lambda e: list(e.absolute_path))
    if fehler:
        fehler_gesamt += len(fehler)
        print(f"FEHLER {daten_name} gegen {schema_name}: {len(fehler)}")
        for f in fehler[:25]:
            pfad = "/".join(str(p) for p in f.absolute_path) or "(Wurzel)"
            print(f"  - {pfad}: {f.message[:180]}")
    else:
        anzahl = len(daten.get("klassen") or daten.get("symbole"))
        print(f"OK     {daten_name} gegen {schema_name} ({anzahl} Eintraege)")

sys.exit(1 if fehler_gesamt else 0)
