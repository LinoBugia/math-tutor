"""Die gemeinsame Basis der Modellausgaben — und der Fehler, wenn eine unbrauchbar ist.

Seit Auftrag 30 steht hier **kein Ausgabeschema** mehr. Ein Fachmodul fuehrt
seines bei sich (`app/oracle/aufgabe/modellausgabe.py`; modules B and C, which
had theirs too, are archived) und benutzt von hier nur noch `ModelOutput`,
`structured_output_schema()` und `OracleOutputError`.

Das ist die schaerfste Form der Modulgrenze, die es hier gibt: Ein Modul, das
seine Ausgabeform bei sich hat, laesst sich austauschen, ohne eine gemeinsame
Datei anzufassen — genau das, was Redesign §3.1 von den Fachmodulen verlangt.
Was ein Modul nicht ausgeben *kann*, muss ausserdem niemand spaeter
wegvalidieren.

Das Modell fuellt in diesen Modellen **nur fachliche Felder**. Alles, was der
Dienst besitzt, fehlt darin absichtlich:

* Contract-Strings — sonst koennte ein Modell eine Vertragsversion behaupten;
* Dokument-, Aufgaben- und Loesungskennungen — sonst waeren sie faelschbar; sie
  werden dienstseitig vergeben;
* Provider, Modell-ID, Promptversion — sonst stuende in den Auswertungen, womit
  gearbeitet *worden sein soll*, statt womit gearbeitet wurde;
* Fassungsnummern — welche Fassung eine Revision von Modul C wird, entscheidet
  `Inhalte.schreibe_loesung()` in einer Transaktion, nicht das Modell.

**Warum die Modelle hier lockerer sind als die oeffentlichen.** Das JSON-Schema
fuer Structured Outputs traegt nur Typen, Enums, Pflichtfelder und Nullbarkeit —
keine Laengen- oder Mengengrenzen. Grund: Der unterstuetzte Schema-Umfang eines
Anbieters ist eine bewegliche Groesse, und ein abgelehntes Schema waere ein
harter Ausfall des ganzen Pfads. Die fachlichen Grenzen aus `limits.py` werden
statt dessen **nach** dem Parsen von den gepruefften Modellen erzwungen. Ein
schema-valider, aber fachlich unhaltbarer Output faellt dort — nicht hier.

## Warum `OracleOutputError` hier steht

Bis Auftrag 30 stand er in `app/oracle/assembly.py`, zusammen mit der Montage
des alten Pfads. Die Montage ist mit Modul C entfallen; der Fehler nicht — ihn
wirft Modul A (bis Modul B und C entfernt wurden: alle drei Fachmodule), und
`provider_runner.py` liest ihn als
**Wiederholgrund**. Eine Datei namens `assembly.py`, in der nur noch eine
Ausnahmeklasse steht, waere ein Name, der etwas anderes verspricht als sein
Inhalt. Er gehoert zur Modellausgabe: Er sagt, dass eine solche unbrauchbar war.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict
from pydantic.alias_generators import to_camel


class ModelOutput(BaseModel):
    """Basis der modellgenerierten Strukturen.

    `extra="forbid"` auch hier: Ein Modell, das ein zusätzliches Feld erfindet,
    hat das Schema nicht eingehalten — und genau das soll auffallen.
    """

    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
        extra="forbid",
    )


class OracleOutputError(Exception):
    """Die Modellausgabe ist nicht verwendbar.

    `reason` ist ein kurzer, maschinenlesbarer Code — geeignet fuer Logzaehler
    und Auswertungen, ohne Aufgabeninhalt, Loesung oder Promptteile zu
    transportieren.

    `provider_runner.py` behandelt ihn als **Wiederholgrund**: Der Versuch ist
    verbraucht, die Schleife laeuft weiter. Ein zweiter Lauf kann eine brauchbare
    Ausgabe liefern, und der erste ist ohnehin bezahlt.
    """

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


# --- JSON-Schema für Structured Outputs -----------------------------------------


def structured_output_schema(model: type[BaseModel]) -> dict[str, Any]:
    """Erzeugt ein flaches, anbietertaugliches JSON-Schema aus einem Modell.

    Drei Umformungen gegenüber `model_json_schema()`:

    1. **`$defs` werden eingesetzt.** Ein `$ref` ist gültiges JSON Schema, aber
       der bei Structured Outputs unterstützte Umfang ist anbieterabhängig und
       nicht Teil unseres Vertrags. Ein flaches Schema funktioniert in beiden
       Fällen; die Modelle sind nicht rekursiv, deshalb terminiert das Einsetzen.
    2. **`additionalProperties: false` überall.** Structured Outputs verlangen
       geschlossene Objekte, und es entspricht `extra="forbid"` der Modelle.
    3. **`title` entfällt.** Reines Gewicht im Prompt; die Feldnamen tragen die
       Bedeutung.
    """
    roh = model.model_json_schema(by_alias=True, ref_template="#/$defs/{model}")
    definitionen: dict[str, Any] = roh.pop("$defs", {})
    schema = _normalisiere(_setze_refs_ein(roh, definitionen))
    if not isinstance(schema, dict):  # pragma: no cover - ein Modellschema ist ein Objekt
        raise TypeError("Ein Modellschema muss ein JSON-Objekt sein.")
    return schema


def _setze_refs_ein(knoten: Any, definitionen: dict[str, Any]) -> Any:
    """Ersetzt jeden `$ref` durch seine Definition.

    Eine `$ref`-Stelle kann Geschwisterfelder tragen (etwa `description`); die
    bleiben erhalten und überschreiben die Definition nicht.
    """
    if isinstance(knoten, list):
        return [_setze_refs_ein(eintrag, definitionen) for eintrag in knoten]
    if not isinstance(knoten, dict):
        return knoten

    if "$ref" in knoten:
        name = str(knoten["$ref"]).rsplit("/", 1)[-1]
        ziel = definitionen.get(name)
        if ziel is None:  # pragma: no cover - kann nur bei kaputtem Schema auftreten
            raise KeyError(f"Unbekannte Schemadefinition: {name}")
        eingesetzt = _setze_refs_ein(ziel, definitionen)
        rest = {
            schluessel: _setze_refs_ein(wert, definitionen)
            for schluessel, wert in knoten.items()
            if schluessel != "$ref"
        }
        return {**eingesetzt, **rest} if isinstance(eingesetzt, dict) else eingesetzt

    return {
        schluessel: _setze_refs_ein(wert, definitionen)
        for schluessel, wert in knoten.items()
    }


def _normalisiere(knoten: Any) -> Any:
    """Schließt Objekte und entfernt überflüssige Schemaschlüssel.

    `properties` wird ausdrücklich anders behandelt als jeder andere Schlüssel:
    Seine **Schlüssel sind Feldnamen**, keine Schemaschlüsselwörter. Würde hier
    generisch gefiltert, verschwände ein Feld namens `title` (bis Modul B entfernt
    wurde: das von `ModelSolutionStep`) aus dem Schema, während `required` es
    weiter verlangt — ein Schema, das kein Anbieter erfüllen kann.
    """
    if isinstance(knoten, list):
        return [_normalisiere(eintrag) for eintrag in knoten]
    if not isinstance(knoten, dict):
        return knoten

    ergebnis: dict[str, Any] = {}
    for schluessel, wert in knoten.items():
        if schluessel == "properties" and isinstance(wert, dict):
            ergebnis[schluessel] = {
                feldname: _normalisiere(feldschema) for feldname, feldschema in wert.items()
            }
        elif schluessel != "title":
            ergebnis[schluessel] = _normalisiere(wert)

    if ergebnis.get("type") == "object" and "properties" in ergebnis:
        ergebnis["additionalProperties"] = False
        ergebnis.setdefault("required", sorted(ergebnis["properties"]))
    return ergebnis
