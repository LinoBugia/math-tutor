"""**Modul A.** Eine Datei, ein Vision-Lauf, Zeilen in `exercises`/`subexercises`.

```text
[Datei]  ──(EIN Providerlauf)──▶  exercises + subexercises
```

Vier Eigenschaften machen dieses Modul aus.

**Es kennt nur eine Datei.** Kein Canvasbild, keine strukturierte Szene, kein
`canvas_markdown`, keine Auswahl. Der Eingang ist `Quelldatei`, und die Grenzen
prueft `datei.py`, **bevor** ein Lauf hinausgeht.

**Ein Lauf, kein Ketten-Aufruf.** Kein zweiter Parse-Schritt, kein zweites
Modell (Redesign §4).

**Es loest nicht.** Sein Ausgabeschema hat kein Feld fuer eine Loesung; ein
Modell, das hier eine unterbringen wollte, koennte es nicht.

**Es kennt Modul B nicht.** Der Uebergabepunkt ist die `subexercise_id` in der
Datenbank, sonst nichts.

## Warum der Klassenblock zwei Abfragen kostet

`Symbolstammdaten.klassenblock(sprache)` liefert `(id, label, sprache)` und
ausdruecklich **keine** Achse (Bericht 34 §9.1). Die Ausgabepruefung braucht sie
aber: „genau eine Stufe" ist ohne die Achse nicht pruefbar. Deshalb wird
zusaetzlich `klassen()` gelesen und daraus die Menge der Stufenkennungen
gebildet — **dieselbe Tabelle**, gefiltert auf die Kennungen, die auch im Block
stehen. Eine zweite, von Hand gefuehrte Stufenliste im Code waere die doppelte
Wahrheit, die §5.1 ausschliesst.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from app.core.ids import IdFactory
from app.oracle.aufgabe.contracts import AufgabeAnsicht, TeilaufgabeAnsicht
from app.oracle.aufgabe.datei import Dateigrenzen, Quelldatei, pruefe_datei
from app.oracle.aufgabe.modellausgabe import (
    SCHEMA_NAME,
    AufgabenModelOutput,
    Pruefergebnis,
    aufgaben_output_schema,
    pruefe_ausgabe,
)
from app.oracle.provider import OracleProviderResult
from app.oracle.provider_runner import ProviderGateway
from app.oracle.user_content import build_aufgaben_blocks
from app.storage.inhalte import Inhalte
from app.storage.promptspeicher import PromptResolver
from app.storage.symbolstammdaten import Symbolstammdaten

#: Praefixe der dienstseitig vergebenen Kennungen.
AUFGABE_PREFIX = "ex"
TEILAUFGABE_PREFIX = "sub"


@dataclass(frozen=True)
class Aufgabenlauf:
    """Was ein A-Lauf hinterlaesst — fuer Bericht, CLI und Endpunkt."""

    ansicht: AufgabeAnsicht
    prompt_id: str
    prompt_version: int
    provider: str
    model: str
    #: Die **gelieferte** Sprache des Klassenblocks, nicht die angefragte.
    klassensprache: str
    #: Was die Ausgabepruefung verworfen hat. Steht auch in `runs.notes`.
    notizen: tuple[str, ...]


class AufgabenModul:
    """Datei → Datenbank. Kein Loesen, kein Sitzungswissen."""

    def __init__(
        self,
        *,
        gateway: ProviderGateway,
        prompts: PromptResolver,
        stammdaten: Symbolstammdaten,
        inhalte: Inhalte,
        grenzen: Dateigrenzen,
        ids: IdFactory,
        sprache: str,
    ) -> None:
        self._gateway = gateway
        self._prompts = prompts
        self._stammdaten = stammdaten
        self._inhalte = inhalte
        self._grenzen = grenzen
        self._ids = ids
        self._sprache = sprache

    async def erfasse(
        self,
        datei: Quelldatei,
        *,
        jetzt: datetime,
        user_id: str | None = None,
        notizen: list[str] | None = None,
    ) -> Aufgabenlauf:
        """Genau ein Providerlauf, danach genau ein Schreibvorgang.

        Die Reihenfolge ist die der Kosten und der Sicherheit:

        1. Datei pruefen — **vor** dem Lauf, sonst ist die Grenze eine Zusage
           ueber Geld, das schon ausgegeben ist.
        2. Prompt und Klassenblock lesen. Beide kommen aus der Datenbank; ein
           fehlender Prompt bricht laut ab, ohne dass ein Lauf stattfindet.
        3. Ein Lauf. Die Ausgabepruefung laeuft **innerhalb** des
           Providerzugangs, damit eine unbrauchbare Klassenwahl als
           Wiederholgrund zaehlt und nicht als Endzustand.
        4. Schreiben. Erst die Aufgabe, dann die Teilaufgaben in der Reihenfolge
           des Modells, `ordinal` ab 1.
        """
        pruefe_datei(datei, self._grenzen)

        prompt = self._prompts.fuer_modul("a")
        block = self._stammdaten.klassenblock(self._sprache)

        bekannte = frozenset(eintrag.id for eintrag in block)
        stufenklassen = frozenset(
            klasse.id
            for klasse in self._stammdaten.klassen()
            if klasse.art == "stufe" and klasse.id in bekannte
        )
        fachliste = [
            (eintrag.id, eintrag.label)
            for eintrag in block
            if eintrag.id not in stufenklassen
        ]
        stufenliste = [
            (eintrag.id, eintrag.label) for eintrag in block if eintrag.id in stufenklassen
        ]
        # Die **gelieferte** Sprache und nicht die angefragte (Bericht 34 §9.1).
        # Ein Block ohne Eintrag kann es nicht geben — `klassenblock()` wirft
        # dann bereits —, aber die Vorgabe steht ausdruecklich da, statt einen
        # Indexfehler zu riskieren.
        geliefert = block[0].sprache if block else self._sprache

        # Die Liste des Aufrufers, wenn er eine mitgibt: Die Einzellauf-CLI
        # vermerkt darin ihr `--ohne-deckel`, und der Hinweis gehoert in
        # **dieselbe** `runs`-Zeile wie der Lauf, den er betrifft (§8.1). Eine
        # eigene Liste hier haette ihn stillschweigend fallen lassen.
        vermerke = notizen if notizen is not None else []
        vermerke.append(f"klassenblock: angefragt={self._sprache} geliefert={geliefert}")

        def montiere(ergebnis: OracleProviderResult) -> tuple[Pruefergebnis, str, str]:
            ausgabe = AufgabenModelOutput.model_validate(ergebnis.payload)
            geprueft = pruefe_ausgabe(
                ausgabe, bekannte_klassen=bekannte, stufenklassen=stufenklassen
            )
            vermerke.extend(geprueft.notizen)
            return geprueft, ergebnis.provider, ergebnis.model

        laufkennungen: list[str] = []
        geprueft, provider, model = await self._gateway.run(
            system_prompt=prompt.text,
            user_blocks=build_aufgaben_blocks(
                media_type=datei.media_type,
                data_base64=datei.base64,
                fachklassen=fachliste,
                stufenklassen=stufenliste,
                sprache=geliefert,
            ),
            output_schema=aufgaben_output_schema(),
            schema_name=SCHEMA_NAME,
            montiere=montiere,
            notizen=vermerke,
            laufkennungen=laufkennungen,
        )

        ansicht = self._schreibe(geprueft, datei=datei, jetzt=jetzt, user_id=user_id)
        # Only now does the sheet exist, so only now can its runs name it
        # (migration step 5). Every attempt of this run is linked, not just the
        # successful one: a failed first attempt was paid for and belongs to what
        # this sheet cost. A run that ends in an error never gets here — it
        # produced no sheet, and its rows keep `exercise_id = NULL`.
        self._gateway.link_exercise(laufkennungen, ansicht.exercise_id)
        return Aufgabenlauf(
            ansicht=ansicht,
            prompt_id=prompt.prompt_id,
            prompt_version=prompt.version,
            provider=provider,
            model=model,
            klassensprache=geliefert,
            notizen=tuple(vermerke),
        )

    def _schreibe(
        self,
        geprueft: Pruefergebnis,
        *,
        datei: Quelldatei,
        jetzt: datetime,
        user_id: str | None,
    ) -> AufgabeAnsicht:
        """Legt die Aufgabe und ihre Teilaufgaben an (Bericht 27 §17.2).

        `user_id` wird von Anfang an mitgeschrieben, auch wenn sie leer bleibt:
        Der Unterschied zwischen spaeter migrieren und spaeter umbauen ist genau
        diese Spalte (Redesign §3).
        """
        aufgabe = self._inhalte.lege_aufgabe_an(
            aufgabe_id=self._ids.new_id(AUFGABE_PREFIX),
            source_file=datei.name,
            jetzt=jetzt,
            user_id=user_id,
        )
        ansichten: list[TeilaufgabeAnsicht] = []
        for ordnungszahl, teil in enumerate(geprueft.teilaufgaben, start=1):
            angelegt = self._inhalte.lege_teilaufgabe_an(
                teilaufgabe_id=self._ids.new_id(TEILAUFGABE_PREFIX),
                aufgabe_id=aufgabe.id,
                ordinal=ordnungszahl,
                label=teil.label,
                subexercise_md=teil.subexercise_md,
                ambiguity=teil.ambiguity,
                symbol_classes=teil.symbol_classes,
                jetzt=jetzt,
            )
            ansichten.append(
                TeilaufgabeAnsicht(
                    subexercise_id=angelegt.id,
                    ordinal=angelegt.ordinal,
                    label=angelegt.label,
                    subexercise_md=angelegt.subexercise_md,
                    ambiguity=angelegt.ambiguity,
                    symbol_classes=list(angelegt.symbol_classes),
                )
            )
        return AufgabeAnsicht(
            exercise_id=aufgabe.id,
            source_file=aufgabe.source_file,
            created_at=aufgabe.created_at,
            subexercises=ansichten,
        )
