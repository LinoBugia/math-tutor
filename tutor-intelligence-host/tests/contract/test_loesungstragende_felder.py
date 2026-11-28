"""**Die Markierung der loesungstragenden Felder** (Auftrag 31 §5).

## Wogegen sie steht

Die Client-Suite prueft seit Auftrag 32c, dass ihre Spurenliste noch beschreibt,
wonach im Bundle zu suchen ist. Sie erkennt ein loesungstragendes Feld am
**Wortstamm** (`solution`/`loesung`, `math-tutor-poc/scripts/spuren.ts`). Hiesse
ein Feld eines Tages `reference_body`, traefe ihre Deckungspruefung es nicht.
Die Luecke steht in `ABNAHME-32c-2026-09-08.md` §6 — und schliessen kann sie nur
der Host, weil nur er weiss, welches seiner Felder Loesungsinhalt traegt.

Die Markierung ist die Antwort: `Field(json_schema_extra=LOESUNGSTRAGEND)` am
Feld, dazu ein Literal `LOESUNGSTRAGENDE_FELDER` je Vertragsmodul des
Agent-Realms.

## Warum es **zwei** Formen sind und keine reicht

| Form | kann | kann nicht |
|---|---|---|
| `json_schema_extra` am Feld | jeder lesen, der Python importiert | Node lesen |
| Literal `LOESUNGSTRAGENDE_FELDER` | als **Text** gelesen werden | mitwachsen |

Der Client laeuft in Node und liest die Vertragsmodule des Hosts als Text, mit
entfernten Kommentaren und Docstrings. Ein `frozenset(markierte_felder(
Loesungsantwort))` waere fuer ihn eine Zeile ohne Namen darin. Ein Literal ist
lesbar — und veraltet, sobald jemand es vergisst.

**Deshalb halten die Tests hier beide gegeneinander.** Das Literal ist die
Auskunft nach aussen, die Markierung am Feld die Wahrheit, und die Gleichheit
zwischen beiden ist der Grund, warum die Auskunft nicht altern kann.

## Die vier Richtungen, in denen dieses Modul rot wird

1. **Vollstaendigkeit.** Ein Feld eines Agent-Antwortvertrags, dessen Name den
   Loesungsstamm traegt und das **nicht** markiert ist. Ohne diese Richtung
   waere die Markierung eine Liste, die veralten kann.
2. **Gegenrichtung** (Auftrag 31a §6). Ein **markiertes** Feld, dessen Name den
   Loesungsstamm **nicht** traegt und das nicht in `MARKIERUNG_OHNE_STAMM`
   steht. Bis 31a fehlte sie: Eine Markierung an `Loesungsantwort.ambiguity`
   fiel nur auf, weil `test_die_prosa_der_datei_faellt_nicht_ins_ergebnis`
   zufaellig ein Literal trug — ein Test mit einem ganz anderen Zweck. Wer diese
   Zeile nachzog, hatte eine Markierung, die nichts mehr bedeutete
   (Host-Review 31, G3).
3. **Gleichheit.** Literal und Markierung sagen Verschiedenes.
4. **Deckung.** Die Zuordnung `ANTWORTMODELLE` im Agent-Router nennt nicht jede
   Route dieses Routers — dann pruefte alles darueber genau die Modelle, die
   jemand einmal von Hand eingetragen hat.

## Was die Markierung **nicht** kann — benannt, nicht verschwiegen

Sie sagt nicht, ob ein Feld Loesungsinhalt traegt; sie sagt, dass jemand es so
erklaert hat. Ein neues Feld `reference_body` **ohne** Stamm und **ohne**
Markierung faellt durch jede mechanische Regel — durch die des Clients wie durch
die hier. Was der Host dagegen setzen kann, ist die Vollstaendigkeitsrichtung im
Wortfeld (Richtung 1) und die Minimalregel der Vertraege selbst: Jedes Feld
dieser zwei Modelle traegt seine Begruendung im Docstring, und ein Feld ohne
Begruendung kommt dort nicht hinein.

Die andere Haelfte deckt `tests/oracle/test_invariante_s_routen.py` ab: **keine**
Nicht-Agent-Route darf ein Feld mit Loesungsbezug tragen. Hier geht es um die
zwei Routen, die es duerfen.
"""

from __future__ import annotations

import re
from typing import Any

import pytest
from pydantic import BaseModel, Field

from app.oracle import read_solution as read_solution_contracts
from app.oracle import save_solution as save_solution_contracts
from app.oracle.models import (
    LOESUNGSTRAGEND,
    LOESUNGSTRAGEND_SCHLUESSEL,
    MARKIERUNG_OHNE_STAMM,
    OracleModel,
    ist_loesungstragend,
    markierte_felder,
)
from app.oracle.router_agent import ANTWORTMODELLE, alle_pfade
from app.oracle.router_agent import router as agent_router
from tests.baum import BAUM

#: Der Wortstamm, an dem die Client-Suite ein loesungstragendes Feld erkennt.
#:
#: **Wortgleich uebernommen** aus `math-tutor-poc/scripts/spuren.ts`
#: (`LOESUNGSSTAMM`). Die Regel dort ist die, deren Luecke diese Markierung
#: schliesst; sie hier anders zu schreiben hiesse, eine andere Luecke zu
#: schliessen als die gemeldete.
LOESUNGSSTAMM = re.compile(r"solution|loesung", re.IGNORECASE)

#: Die Vertragsmodule des Agent-Realms und ihr Literal.
#:
#: **Genau die Dateien, die die Client-Suite als `AGENT_VERTRAGSMODULE`
#: liest.** Zoege eine dritte hinzu, muesste sie dort und hier stehen — und
#: `test_jede_route_hat_ihr_modell` faellt, wenn ein Antwortmodell aus einem
#: Modul kaeme, das hier fehlt.
#:
#: **The third came with order W1-02**: `app/oracle/save_solution.py`, the
#: contract of the oracle sub-agent's way back. Its solution-bearing field is
#: the one of a **request** (`SaveSolutionRequest.solution_md`) — hence the body
#: models below.
#:
#: The answer of `GET /get-solution/{subexerciseId}` is read from
#: `app/oracle/read_solution.py`, where it moved out of module B.
#:
#: **Two since the cut of modules B and C**: module C's contract
#: (`app/oracle/rueckfrage/contracts.py`) went with the module.
VERTRAGSMODULE: dict[str, Any] = {
    "app/oracle/read_solution.py": read_solution_contracts,
    "app/oracle/save_solution.py": save_solution_contracts,
}

#: Das Literal, so wie ein Textleser es findet.
#:
#: Der Ausdruck ist absichtlich einfach — er soll auch dann noch treffen, wenn
#: ihn jemand in TypeScript nachbaut: Name, optionale Annotation, `frozenset({…})`.
LITERAL = re.compile(
    r"^LOESUNGSTRAGENDE_FELDER\s*(?::[^=]*)?=\s*frozenset\(\{([^}]*)\}\)",
    re.MULTILINE,
)

#: Untergrenze der markierten Felder ueber alle Agent-Vertraege.
#:
#: Eine seit dem Schnitt der Module B und C: `solution_md` (the answer of
#: `get-solution` and the body of `save-solution`); `solution_update` went with
#: module C. Sie ist die Schranke gegen die leere Menge — ohne sie waere jede
#: Gleichheit unten `set() == set()` und damit gruen, ohne etwas zu pruefen.
MINDESTENS_MARKIERTE = 1

#: Obergrenze der begruendeten Ausnahmen von der Gegenrichtung.
#:
#: Dieselbe Bauform und derselbe Grund wie bei `AGENT_REALM_AUSNAHMEN`
#: (`tests/integration/test_realm_grenze.py` haelt dort eine Obergrenze): Eine
#: Ausnahmeliste, die waechst, ist die naechste Verkleidung desselben Fehlers.
#: Zwei, weil es heute **null** sind und eine Zahl, die den Bestand nicht
#: ueberschreitet, nichts erlaubt.
HOECHSTENS_AUSNAHMEN = 2

#: Floor of the body models of the agent routes: since order W1-02
#: `SaveSolutionRequest`, and since the cut of modules B and C only it
#: (`Reconsultanfrage` went with module C). Below it the reading of the router
#: failed, and the request side would be checked over nothing.
MINDESTENS_KOERPERMODELLE = 1


def koerpermodelle() -> list[type[BaseModel]]:
    """The models the agent routes bind their JSON body to — **since order W1-02**.

    Until then every solution-bearing field of the agent realm was a field of an
    **answer**, and `ANTWORTMODELLE` named every model there was to check. Since
    `POST /save-solution` the solution also comes **in**: the oracle hands it to
    the host in `SaveSolutionRequest.solution_md`. The client must never name
    that field either, so it is marked like the others, and every rule of this
    file reads the request models as well.

    Read from the router itself, like `alle_pfade()`: a route added there brings
    its body model here without a line in this file. The reading is the one of
    `tests/routen.py` (`body_field`).
    """
    gefunden: list[type[BaseModel]] = []
    for route in agent_router.routes:
        feld = getattr(route, "body_field", None)
        if feld is not None:
            gefunden.append(feld.field_info.annotation)
    return gefunden


def agent_vertragsmodelle() -> list[type[BaseModel]]:
    """Every model of the agent realm's wire: the answers and the request bodies."""
    return list(dict.fromkeys([*ANTWORTMODELLE.values(), *koerpermodelle()]))


def literal_aus_text(relativ: str) -> frozenset[str]:
    """Liest `LOESUNGSTRAGENDE_FELDER` aus dem **Quelltext**, ohne zu importieren.

    Das ist der Nachweis fuer die Bedingung „von aussen lesbar": Was hier mit
    einem regulaeren Ausdruck aus der Datei faellt, faellt genauso aus ihr, wenn
    Node sie liest.

    Docstrings und Kommentare werden vorher entfernt — dieselbe Vorbereitung wie
    in `ohnePythonProsa()` der Client-Suite. Ohne sie fiele der Beispieltext aus
    dem Kommentar ueber der Konstanten mit ins Ergebnis.
    """
    quelle = (BAUM / relativ).read_text(encoding="utf-8")
    ohne_prosa = re.sub(r'"""[\s\S]*?"""', "", quelle)
    ohne_prosa = re.sub(r"(^|[^\"'])#.*$", r"\1", ohne_prosa, flags=re.MULTILINE)

    treffer = LITERAL.search(ohne_prosa)
    assert treffer is not None, (
        f"{relativ} traegt kein lesbares `LOESUNGSTRAGENDE_FELDER`-Literal. "
        f"Dann ist die Markierung nur noch fuer Leser da, die Python importieren "
        f"koennen — und der Client kann das nicht."
    )
    return frozenset(re.findall(r'["\']([a-z_][a-z0-9_]*)["\']', treffer.group(1)))


def modelle_je_modul() -> dict[str, list[type[BaseModel]]]:
    """Antwortmodelle des Agent-Realms, nach ihrem Vertragsmodul geordnet.

    Die Modelle kommen aus `ANTWORTMODELLE` des Agent-Routers und damit aus
    derselben Zuordnung, die auch `app/oracle/router_client.py` fuehrt — nicht
    aus einer Liste hier. Die Zuordnung Modell → Datei laeuft ueber
    `__module__`; ein Modell aus einer Datei, die `VERTRAGSMODULE` nicht kennt,
    faellt unten auf.
    """
    geordnet: dict[str, list[type[BaseModel]]] = {name: [] for name in VERTRAGSMODULE}
    for modell in agent_vertragsmodelle():
        for name, modul in VERTRAGSMODULE.items():
            if modell.__module__ == modul.__name__:
                geordnet[name].append(modell)
    return geordnet


class TestDieGrundmengeTraegt:
    """Ohne diese Klasse waere jede Gleichheit unten `set() == set()`."""

    def test_es_gibt_ueberhaupt_markierte_felder(self) -> None:
        markiert = {
            feld for modell in agent_vertragsmodelle() for feld in markierte_felder(modell)
        }

        assert len(markiert) >= MINDESTENS_MARKIERTE, markiert
        assert len(VERTRAGSMODULE) == 2

    def test_die_koerpermodelle_werden_wirklich_gelesen(self) -> None:
        """Without this floor the request side of every rule below holds over nothing."""
        gefunden = koerpermodelle()

        assert len(gefunden) >= MINDESTENS_KOERPERMODELLE, gefunden
        assert save_solution_contracts.SaveSolutionRequest in gefunden

    def test_jede_route_des_agent_realms_hat_ihr_antwortmodell(self) -> None:
        """Sonst pruefte alles darueber die Modelle von 2026 und nicht die von heute.

        Dieselbe Deckungspruefung, die `tests/oracle/test_invariante_s_routen.py`
        fuer den Client-Realm fuehrt — nur mit umgekehrtem Vorzeichen: Dort darf
        **kein** Modell Loesungsinhalt tragen, hier duerfen es genau diese.
        """
        fehlend = sorted(alle_pfade() - set(ANTWORTMODELLE))

        assert not fehlend, (
            f"Der Agent-Router hat Routen ohne Eintrag in ANTWORTMODELLE: "
            f"{fehlend}. Dann waechst diese Pruefung nicht mehr mit dem, was sie "
            f"prueft."
        )

    def test_jedes_antwortmodell_liegt_in_einem_bekannten_vertragsmodul(self) -> None:
        """Ein drittes Vertragsmodul muss hier **und** in der Client-Suite stehen.

        Since order W1-02 the body models of the agent routes as well.
        """
        zugeordnet = {modell for modelle in modelle_je_modul().values() for modell in modelle}

        assert zugeordnet == set(agent_vertragsmodelle()), (
            f"Nicht jedes Antwortmodell liegt in einem Modul aus VERTRAGSMODULE. "
            f"Zugeordnet: {sorted(m.__name__ for m in zugeordnet)}"
        )


class TestGegenrichtung:
    """**Ein markiertes Feld ohne Loesungsstamm macht den Host rot** (31a §6).

    Die Richtung, die bis Auftrag 31a fehlte. Ohne sie band die Markierung nur
    in eine Richtung: „Wo Loesung draufsteht, muss die Markierung dran" — aber
    nicht „wo die Markierung dran ist, ist Loesung drin". Eine Markierung, die
    alles bedeuten darf, bedeutet nichts, und der Client folgt genau ihr.
    """

    def test_jedes_markierte_feld_traegt_den_loesungsstamm(self) -> None:
        ohne_stamm = sorted(
            f"{modell.__name__}.{name}"
            for modell in agent_vertragsmodelle()
            for name in markierte_felder(modell)
            if not LOESUNGSSTAMM.search(name)
        )
        unbegruendet = [ort for ort in ohne_stamm if ort not in MARKIERUNG_OHNE_STAMM]

        assert not unbegruendet, (
            f"Diese Felder tragen die Markierung `loesungstragend`, aber ihr Name "
            f"traegt den Loesungsstamm nicht: {unbegruendet}. Entweder tragen sie "
            f"wirklich Loesungsinhalt — dann gehoert der Stamm in ihren Namen, "
            f"damit die Regel des Clients sie auch findet — oder die Markierung "
            f"gehoert weg. Ist beides falsch, traegt der Fall einen Eintrag mit "
            f"Grund in `app/oracle/models.MARKIERUNG_OHNE_STAMM`."
        )

    def test_die_regel_faellt_ueber_ein_erfundenes_feld(self) -> None:
        """Die Gegenprobe zur Regel selbst, an einem Modell, das es nicht gibt.

        Ohne sie bewiese die Zusicherung darueber nur, dass heute nichts falsch
        markiert ist — und nicht, dass sie es merken **wuerde**.
        """

        class ErfundeneAntwort(OracleModel):
            hinweis: str | None = Field(default=None, json_schema_extra=LOESUNGSTRAGEND)

        falsch = [
            name
            for name in markierte_felder(ErfundeneAntwort)
            if not LOESUNGSSTAMM.search(name)
        ]

        assert falsch == ["hinweis"]

    def test_jede_ausnahme_traegt_einen_grund(self) -> None:
        """Ein leerer Grund ist die Form, in der eine Ausnahme zur Gewohnheit wird."""
        ohne_grund = sorted(
            ort for ort, grund in MARKIERUNG_OHNE_STAMM.items() if not grund.strip()
        )

        assert not ohne_grund, ohne_grund

    def test_jede_ausnahme_zeigt_auf_ein_echtes_feld(self) -> None:
        """Kein Geistername. Sonst wird beim naechsten Umbenennen aus einer
        Ausnahme ohne Feld stillschweigend ein Feld ohne Ausnahme."""
        echte = {
            f"{modell.__name__}.{name}"
            for modell in agent_vertragsmodelle()
            for name in modell.model_fields
        }
        geister = sorted(set(MARKIERUNG_OHNE_STAMM) - echte)

        assert not geister, f"{geister} sind keine Felder der Agent-Antwortvertraege."

    def test_die_liste_bleibt_kurz(self) -> None:
        """Die Schranke gegen die Ausnahme, die zur Regel wird.

        Sie steht hier und nicht als Kommentar: Eine Ausnahmeliste ohne
        Obergrenze ist eine Erlaubnis, und dieselbe Schranke traegt
        `AGENT_REALM_AUSNAHMEN` seit Auftrag 29a.
        """
        assert len(MARKIERUNG_OHNE_STAMM) <= HOECHSTENS_AUSNAHMEN, MARKIERUNG_OHNE_STAMM


class TestVollstaendigkeit:
    """**Ein neues Feld mit Loesungsstamm ohne Markierung macht den Host rot.**

    Das ist die Richtung, die aus einer Liste eine Zusicherung macht.
    """

    def test_jedes_feld_mit_loesungsstamm_ist_markiert(self) -> None:
        unmarkiert = sorted(
            f"{modell.__name__}.{name}"
            for modell in agent_vertragsmodelle()
            for name, feld in modell.model_fields.items()
            if LOESUNGSSTAMM.search(name) and not ist_loesungstragend(feld)
        )

        assert not unmarkiert, (
            f"Diese Felder der Agent-Antwortvertraege tragen den Loesungsstamm, "
            f"aber keine Markierung: {unmarkiert}. Entweder tragen sie "
            f"Loesungsinhalt — dann gehoert "
            f"`json_schema_extra=LOESUNGSTRAGEND` daran und ihr Name in "
            f"`LOESUNGSTRAGENDE_FELDER` — oder sie heissen falsch."
        )

    def test_die_regel_faellt_ueber_ein_erfundenes_feld(self) -> None:
        """Die Gegenprobe zur Regel selbst, an einem Modell, das es nicht gibt.

        Ohne sie bewiese die Zusicherung darueber nur, dass heute nichts
        unmarkiert ist — und nicht, dass sie es merken **wuerde**. An einem
        erfundenen Modell und nicht an den echten: So laeuft sie dauerhaft mit,
        ohne dass jemand einen Vertrag anfassen muss.
        """

        class ErfundeneAntwort(OracleModel):
            subexercise_id: str
            solution_nachtrag: str | None = None

        unmarkiert = [
            name
            for name, feld in ErfundeneAntwort.model_fields.items()
            if LOESUNGSSTAMM.search(name) and not ist_loesungstragend(feld)
        ]

        assert unmarkiert == ["solution_nachtrag"]

    def test_dasselbe_feld_mit_markierung_faellt_nicht(self) -> None:
        """Und die Gegenrichtung — sonst meldete die Regel schlicht immer."""

        class ErfundeneAntwort(OracleModel):
            solution_nachtrag: str | None = Field(
                default=None, json_schema_extra=LOESUNGSTRAGEND
            )

        assert markierte_felder(ErfundeneAntwort) == {"solution_nachtrag"}

    def test_ein_falscher_schluessel_gilt_nicht_als_markierung(self) -> None:
        """Fast richtig ist nicht markiert.

        `json_schema_extra={"loesung": True}` sieht aus wie die Markierung und
        ist keine. Ohne diese Zusicherung waere die Erkennung nachsichtig genug,
        um beim naechsten Tippfehler still zu versagen.
        """

        class Fast(OracleModel):
            solution_x: str | None = Field(default=None, json_schema_extra={"loesung": True})

        assert not ist_loesungstragend(Fast.model_fields["solution_x"])
        assert LOESUNGSTRAGEND_SCHLUESSEL == "loesungstragend"


class TestBeideFormenSagenDasselbe:
    """Das Literal ist die Auskunft nach aussen, die Markierung die Wahrheit."""

    @pytest.mark.parametrize("relativ", sorted(VERTRAGSMODULE))
    def test_das_literal_stimmt_mit_den_markierten_feldern_ueberein(
        self, relativ: str
    ) -> None:
        aus_dem_text = literal_aus_text(relativ)
        aus_den_modellen = {
            feld for modell in modelle_je_modul()[relativ] for feld in markierte_felder(modell)
        }

        assert aus_dem_text == aus_den_modellen, (
            f"{relativ}: das Literal `LOESUNGSTRAGENDE_FELDER` sagt "
            f"{sorted(aus_dem_text)}, die Markierungen an den Feldern sagen "
            f"{sorted(aus_den_modellen)}. Das Literal ist die einzige Form, die "
            f"der Client lesen kann — es darf nicht die aeltere von beiden sein."
        )

    @pytest.mark.parametrize("relativ", sorted(VERTRAGSMODULE))
    def test_das_literal_ist_auch_zur_laufzeit_dasselbe(self, relativ: str) -> None:
        """Der Text und das importierte Modul duerfen nicht auseinanderlaufen.

        Sie koennten es: Der Ausdruck oben liest die **erste** Zuweisung: Ein
        zweites `LOESUNGSTRAGENDE_FELDER = …` weiter unten in derselben Datei
        gaelte zur Laufzeit und stuende nicht im Ergebnis des Ausdrucks.
        """
        modul = VERTRAGSMODULE[relativ]

        assert literal_aus_text(relativ) == modul.LOESUNGSTRAGENDE_FELDER

    @pytest.mark.parametrize("relativ", sorted(VERTRAGSMODULE))
    def test_jeder_genannte_name_ist_ein_echtes_feld(self, relativ: str) -> None:
        """Kein Geistername im Literal — dieselbe Regel wie in der Client-Suite.

        Ein Name, der auf nichts zeigt, ist eine tote Zeile; beim naechsten
        Umbenennen wird aus ihr stillschweigend eine Markierung ohne Feld.
        """
        echte = {
            name for modell in modelle_je_modul()[relativ] for name in modell.model_fields
        }
        geister = sorted(literal_aus_text(relativ) - echte)

        assert not geister, f"{relativ}: {geister} sind keine Felder dieser Modelle."

    def test_der_textleser_liest_wirklich_etwas(self) -> None:
        """Faende der Ausdruck nichts, waeren die drei Gleichheiten darueber leer.

        Die Zusicherungen oben verlangen zwar `assert treffer is not None` in
        `literal_aus_text()` — aber genau die Zeile koennte jemand
        herausnehmen. Hier steht die Zahl.
        """
        gelesen = {name for relativ in VERTRAGSMODULE for name in literal_aus_text(relativ)}

        assert len(gelesen) >= MINDESTENS_MARKIERTE, gelesen
        assert "solution_md" in gelesen

    def test_die_prosa_der_datei_faellt_nicht_ins_ergebnis(self) -> None:
        """Die scharfe Stelle: Der Kommentar ueber der Konstanten nennt Feldnamen.

        Wuerde er mitgelesen, enthielte das Ergebnis Namen, die gar nicht in der
        Konstanten stehen — und die Gleichheit oben waere eine Aussage ueber
        Prosa. Dieselbe Lehre wie in `scripts/spuren.ts`: „Wer die Prosa
        mitliest, belegt jeden Geist."
        """
        aus_solver = literal_aus_text("app/oracle/read_solution.py")

        assert aus_solver == {"solution_md"}
        # `solutionMd` steht im Fliesstext dieser Datei — aber nicht in ihrer
        # Konstanten.
        assert "solutionMd" not in aus_solver
        assert "solutionMd" in (BAUM / "app/oracle/read_solution.py").read_text(
            encoding="utf-8"
        )
