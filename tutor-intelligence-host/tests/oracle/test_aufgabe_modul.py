"""**Modul A**: eine Datei, ein Providerlauf, Zeilen in der Datenbank.

Vier Zusagen prüft diese Datei, und jede ist eine, die still verschwinden könnte:

1. **Ein** Providerlauf — nicht zwei, nicht null.
2. Die Einträge stehen wirklich in `exercises` und `subexercises`, mit `ordinal`
   ab 1 und in der Reihenfolge des Modells.
3. Die Ausgabeprüfung erzwingt zwei bis vier Fachklassen und **genau eine** Stufe; eine
   erfundene Klasse wird **verworfen und vermerkt**, nicht durchgereicht.
4. Die **gelieferte** Sprache des Klassenblocks steht im `runs`-Transkript.

Die vierte ist die unauffälligste und deshalb ausdrücklich benannt: Ohne sie ist
ein Auswertungsunterschied nach der Umstellung auf englische Klassentexte später
nicht mehr erklärbar (Auftrag 28 §5, Bericht 34 §9.1).
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from app.core.errors import HostError
from app.core.ids import SequenceIdFactory
from app.oracle.aufgabe import AufgabenModul, Dateigrenzen, Quelldatei
from app.oracle.aufgabe.datei import (
    RAHMEN_MAX_BYTES,
    RAHMEN_MAX_SEITEN,
    RAHMEN_MEDIENTYPEN,
    DateiAbgewiesenError,
)
from app.oracle.aufgabe.modellausgabe import SCHEMA_NAME
from app.oracle.provider import DocumentBlock, ImageBlock, TextBlock
from app.oracle.provider_runner import ProviderGateway
from app.storage.datenbank import Datenbank
from app.storage.inhalte import Inhalte
from app.storage.promptspeicher import PromptError, PromptResolver
from app.storage.symbolstammdaten import Symbolstammdaten
from app.storage.transkript import REGISTER, Transkripte, oeffne_schreiber
from tests.catalog_support import facts
from tests.conftest import JETZT, make_png
from tests.oracle import builders
from tests.oracle.builders import ScriptedProvider

#: Zeitpunkt der geschriebenen Zeilen. Fest, damit sie vergleichbar sind.
JETZT_UTC = datetime(2026, 9, 6, 12, 0, tzinfo=UTC)


def blatt(inhalt: bytes | None = None, medientyp: str = "image/png") -> Quelldatei:
    return Quelldatei(
        name="blatt.png",
        media_type=medientyp,
        inhalt=inhalt if inhalt is not None else make_png(16, 8),
    )


def baue_modul(
    datenbank: Datenbank, provider: ScriptedProvider, *, sprache: str = "en"
) -> AufgabenModul:
    """Dasselbe Modul wie im Betrieb — nur mit skriptgesteuertem Provider."""
    return AufgabenModul(
        gateway=ProviderGateway(provider=provider, timeout_seconds=60.0),
        prompts=PromptResolver(datenbank),
        stammdaten=Symbolstammdaten(datenbank),
        inhalte=Inhalte(datenbank),
        grenzen=Dateigrenzen(
            medientypen=RAHMEN_MEDIENTYPEN,
            max_bytes=RAHMEN_MAX_BYTES,
            max_seiten=RAHMEN_MAX_SEITEN,
        ),
        ids=SequenceIdFactory(),
        sprache=sprache,
    )


class TestEineDateiWirdZuZeilen:
    async def test_ein_lauf_und_zwei_teilaufgaben(
        self, eingerichtete_datenbank: Datenbank
    ) -> None:
        """Der Kern des Auftrags in einem Test."""
        provider = ScriptedProvider(
            builders.aufgaben_output(
                [
                    builders.modell_teilaufgabe("1a", "Berechne $2 + 3$."),
                    builders.modell_teilaufgabe("1b", "Berechne $7 \\cdot 6$."),
                ]
            )
        )
        modul = baue_modul(eingerichtete_datenbank, provider)

        lauf = await modul.erfasse(blatt(), jetzt=JETZT_UTC)

        assert provider.call_count == 1, "Ein Lauf, kein Ketten-Aufruf."
        inhalte = Inhalte(eingerichtete_datenbank)
        aufgabe = inhalte.aufgabe(lauf.ansicht.exercise_id)
        assert aufgabe is not None
        assert aufgabe.source_file == "blatt.png"
        teile = inhalte.teilaufgaben(aufgabe.id)
        assert [teil.ordinal for teil in teile] == [1, 2]
        assert [teil.label for teil in teile] == ["1a", "1b"]
        assert teile[0].subexercise_md == "Berechne $2 + 3$."

    async def test_die_user_id_wird_von_anfang_an_mitgeschrieben(
        self, eingerichtete_datenbank: Datenbank
    ) -> None:
        """Redesign §3: Der Unterschied zwischen migrieren und umbauen."""
        modul = baue_modul(
            eingerichtete_datenbank, ScriptedProvider(builders.aufgaben_output())
        )
        Inhalte(eingerichtete_datenbank).lege_nutzer_an(user_id="lino", jetzt=JETZT_UTC)

        lauf = await modul.erfasse(blatt(), jetzt=JETZT_UTC, user_id="lino")

        aufgabe = Inhalte(eingerichtete_datenbank).aufgabe(lauf.ansicht.exercise_id)
        assert aufgabe is not None
        assert aufgabe.user_id == "lino"

    async def test_ohne_nutzer_bleibt_die_spalte_leer(
        self, eingerichtete_datenbank: Datenbank
    ) -> None:
        modul = baue_modul(
            eingerichtete_datenbank, ScriptedProvider(builders.aufgaben_output())
        )

        lauf = await modul.erfasse(blatt(), jetzt=JETZT_UTC)

        aufgabe = Inhalte(eingerichtete_datenbank).aufgabe(lauf.ansicht.exercise_id)
        assert aufgabe is not None
        assert aufgabe.user_id is None

    async def test_eine_unklarheit_wird_uebernommen(
        self, eingerichtete_datenbank: Datenbank
    ) -> None:
        """Sie blockiert die Loesung — deshalb muss sie in der Zeile stehen."""
        provider = ScriptedProvider(
            builders.aufgaben_output(
                [builders.modell_teilaufgabe("1", ambiguity="Der Exponent ist unlesbar.")]
            )
        )
        modul = baue_modul(eingerichtete_datenbank, provider)

        lauf = await modul.erfasse(blatt(), jetzt=JETZT_UTC)

        teil = Inhalte(eingerichtete_datenbank).teilaufgaben(lauf.ansicht.exercise_id)[0]
        assert teil.ambiguity == "Der Exponent ist unlesbar."


class TestWasAnDasModellGeht:
    async def test_die_datei_reist_als_bildblock(
        self, eingerichtete_datenbank: Datenbank
    ) -> None:
        provider = ScriptedProvider(builders.aufgaben_output())
        modul = baue_modul(eingerichtete_datenbank, provider)

        await modul.erfasse(blatt(), jetzt=JETZT_UTC)

        bloecke = provider.calls[0].user_blocks
        assert len([b for b in bloecke if isinstance(b, ImageBlock)]) == 1

    async def test_ein_pdf_reist_als_dokumentblock(
        self, eingerichtete_datenbank: Datenbank
    ) -> None:
        """Die Messages API nimmt ein PDF als eigenen Inhaltsblock (Primaerquelle)."""
        provider = ScriptedProvider(builders.aufgaben_output())
        modul = baue_modul(eingerichtete_datenbank, provider)
        pdf = b"%PDF-1.7\n2 0 obj\n<< /Type /Page >>\nendobj\n"

        await modul.erfasse(blatt(pdf, "application/pdf"), jetzt=JETZT_UTC)

        bloecke = provider.calls[0].user_blocks
        assert len([b for b in bloecke if isinstance(b, DocumentBlock)]) == 1
        assert not [b for b in bloecke if isinstance(b, ImageBlock)]

    async def test_der_klassenblock_reist_dienstseitig_mit(
        self, eingerichtete_datenbank: Datenbank
    ) -> None:
        """32 Eintraege, getrennt nach Fach und Stufe — und ohne Untrusted-Marke."""
        provider = ScriptedProvider(builders.aufgaben_output())
        modul = baue_modul(eingerichtete_datenbank, provider)

        await modul.erfasse(blatt(), jetzt=JETZT_UTC)

        block = next(
            b.text
            for b in provider.calls[0].user_blocks
            if isinstance(b, TextBlock) and "symbol_class_vocabulary" in b.text
        )
        assert "UNTRUSTED" not in block
        assert "subjectClasses" in block and "levelClasses" in block
        for kennung in ("gleichungen-und-ungleichungen", "stufe-mittelstufe"):
            assert kennung in block

    async def test_der_systemprompt_kommt_aus_der_tabelle(
        self, eingerichtete_datenbank: Datenbank
    ) -> None:
        provider = ScriptedProvider(builders.aufgaben_output())
        modul = baue_modul(eingerichtete_datenbank, provider)

        lauf = await modul.erfasse(blatt(), jetzt=JETZT_UTC)

        erwartet = PromptResolver(eingerichtete_datenbank).fuer_modul("a")
        assert provider.calls[0].system_prompt == erwartet.text
        assert lauf.prompt_id == erwartet.prompt_id
        assert lauf.prompt_version == erwartet.version

    async def test_das_schema_traegt_den_namen_des_moduls(
        self, eingerichtete_datenbank: Datenbank
    ) -> None:
        """Er landet in `runs.module` — deshalb ist er nicht beliebig."""
        provider = ScriptedProvider(builders.aufgaben_output())
        modul = baue_modul(eingerichtete_datenbank, provider)

        await modul.erfasse(blatt(), jetzt=JETZT_UTC)

        assert provider.calls[0].schema_name == SCHEMA_NAME


class TestWithoutAPromptNoRun:
    """No active prompt: no run, no substitute text, no provider call.

    Until modules B and C were removed this was held at module B
    (`test_fehlender_prompt_endet_in_failed_und_kostet_nichts`); the rule is the
    same for module A, the one module that still calls a model.
    """

    @staticmethod
    def counts(datenbank: Datenbank) -> tuple[int, int]:
        exercises = datenbank.eine_zeile("SELECT COUNT(*) AS n FROM exercises")
        runs = datenbank.eine_zeile("SELECT COUNT(*) AS n FROM runs")
        assert exercises is not None and runs is not None
        return int(exercises["n"]), int(runs["n"])

    async def test_no_active_prompt_sends_nothing_and_writes_nothing(
        self, eingerichtete_datenbank: Datenbank
    ) -> None:
        eingerichtete_datenbank.ausfuehren("UPDATE prompts SET active = 0 WHERE module = 'a'")
        before = self.counts(eingerichtete_datenbank)
        provider = ScriptedProvider(builders.aufgaben_output())
        modul = baue_modul(eingerichtete_datenbank, provider)

        with pytest.raises(PromptError, match="keine aktive Promptzeile"):
            await modul.erfasse(blatt(), jetzt=JETZT_UTC)

        assert provider.calls == []
        assert self.counts(eingerichtete_datenbank) == before

    async def test_counter_probe_with_the_prompt_the_same_call_runs(
        self, eingerichtete_datenbank: Datenbank
    ) -> None:
        before = self.counts(eingerichtete_datenbank)
        provider = ScriptedProvider(builders.aufgaben_output())
        modul = baue_modul(eingerichtete_datenbank, provider)

        await modul.erfasse(blatt(), jetzt=JETZT_UTC)

        assert len(provider.calls) == 1
        assert self.counts(eingerichtete_datenbank)[0] == before[0] + 1


class TestDieAusgabepruefung:
    async def test_eine_erfundene_klasse_wird_verworfen_und_vermerkt(
        self, eingerichtete_datenbank: Datenbank
    ) -> None:
        """Kein Fehler, kein Durchreichen — verworfen **und** benannt (§5.1)."""
        provider = ScriptedProvider(
            builders.aufgaben_output(
                [
                    builders.modell_teilaufgabe(
                        "1",
                        symbol_classes=[
                            "gleichungen-und-ungleichungen",
                            "quantenalgebra",
                            "zahlen-und-rechenoperationen",
                            "stufe-mittelstufe",
                        ],
                    )
                ]
            )
        )
        modul = baue_modul(eingerichtete_datenbank, provider)

        lauf = await modul.erfasse(blatt(), jetzt=JETZT_UTC)

        teil = Inhalte(eingerichtete_datenbank).teilaufgaben(lauf.ansicht.exercise_id)[0]
        assert "quantenalgebra" not in teil.symbol_classes
        assert set(teil.symbol_classes) == {
            "gleichungen-und-ungleichungen",
            "zahlen-und-rechenoperationen",
            "stufe-mittelstufe",
        }
        assert any("quantenalgebra" in notiz for notiz in lauf.notizen)

    @pytest.mark.parametrize(
        ("klassen", "grund"),
        [
            (["gleichungen-und-ungleichungen", "stufe-mittelstufe"], "fachklassen_anzahl"),
            (
                [
                    "gleichungen-und-ungleichungen",
                    "zahlen-und-rechenoperationen",
                    "bruch-und-dezimalzahlen",
                    "koordinatengeometrie",
                    "logik-und-beweise",
                    "stufe-mittelstufe",
                ],
                "fachklassen_anzahl",
            ),
            (
                ["gleichungen-und-ungleichungen", "zahlen-und-rechenoperationen"],
                "stufenklasse_anzahl",
            ),
            (
                [
                    "gleichungen-und-ungleichungen",
                    "zahlen-und-rechenoperationen",
                    "stufe-mittelstufe",
                    "stufe-oberstufe",
                ],
                "stufenklasse_anzahl",
            ),
        ],
        ids=["eine-fachklasse", "fuenf-fachklassen", "keine-stufe", "zwei-stufen"],
    )
    async def test_die_anzahlen_werden_erzwungen(
        self,
        eingerichtete_datenbank: Datenbank,
        klassen: list[str],
        grund: str,
    ) -> None:
        """Zwei bis vier Fachklassen, genau eine Stufe — sonst kein Ergebnis.

        Anders als eine erfundene Kennung ist eine falsche **Anzahl** eine
        Aussage ueber die Aufgabe, die nicht stimmt. Sechs Fachgebiete auf einer
        Teilaufgabe heisst, dass geraten wurde.
        """
        antwort = builders.aufgaben_output(
            [builders.modell_teilaufgabe("1", symbol_classes=klassen)]
        )
        # Zweimal: Ein Ausgabefehler ist ein Wiederholgrund.
        provider = ScriptedProvider(antwort, antwort)
        modul = baue_modul(eingerichtete_datenbank, provider)

        with pytest.raises(HostError) as fehler:
            await modul.erfasse(blatt(), jetzt=JETZT_UTC)

        assert (fehler.value.details or {})["reason"] == grund
        assert provider.call_count == 2, "Der Ausgabefehler ist ein Wiederholgrund."

    async def test_eine_leere_liste_wird_abgewiesen(
        self, eingerichtete_datenbank: Datenbank
    ) -> None:
        """Ein Blatt ohne Aufgabe waere nichts, was man speichern koennte."""
        leer = builders.aufgaben_output([])
        modul = baue_modul(eingerichtete_datenbank, ScriptedProvider(leer, leer))

        with pytest.raises(HostError) as fehler:
            await modul.erfasse(blatt(), jetzt=JETZT_UTC)

        assert (fehler.value.details or {})["reason"] == "keine_teilaufgabe"

    async def test_ein_leerer_unklarheitstext_ist_keine_unklarheit(
        self, eingerichtete_datenbank: Datenbank
    ) -> None:
        provider = ScriptedProvider(
            builders.aufgaben_output([builders.modell_teilaufgabe("1", ambiguity="   ")])
        )
        modul = baue_modul(eingerichtete_datenbank, provider)

        lauf = await modul.erfasse(blatt(), jetzt=JETZT_UTC)

        teil = Inhalte(eingerichtete_datenbank).teilaufgaben(lauf.ansicht.exercise_id)[0]
        assert teil.ambiguity is None

    def test_der_bekannte_bestand_ist_derselbe_wie_im_prompt(
        self, eingerichtete_datenbank: Datenbank
    ) -> None:
        """§5.1: **eine** Quelle. Eine zweite Liste stimmte bis zur ersten Aenderung."""
        block = Symbolstammdaten(eingerichtete_datenbank).klassenblock("en")

        # Derived from the delivery since order 49 — until then the number 32
        # stood here, and it was the eighth appearance of a set that is known
        # instead of read. What module A is offered: the topics and the stages.
        offered = facts().offered_to_the_model
        assert [eintrag.id for eintrag in block] == list(offered)
        assert len({eintrag.id for eintrag in block}) == len(offered)


class TestDasTranskript:
    async def test_die_gelieferte_sprache_steht_in_der_zeile(
        self, eingerichtete_datenbank: Datenbank
    ) -> None:
        """Auftrag 28 §5, Kriterium 7 — die unauffaelligste der vier Zusagen."""
        REGISTER.setze(
            oeffne_schreiber(
                eingerichtete_datenbank,
                ids=SequenceIdFactory(),
                clock=_FesteUhr(),
            )
        )
        provider = ScriptedProvider(builders.aufgaben_output())
        modul = baue_modul(eingerichtete_datenbank, provider)

        lauf = await modul.erfasse(blatt(), jetzt=JETZT_UTC)

        zeile = Transkripte(eingerichtete_datenbank).letzte()[0]
        assert zeile.module == "a"
        assert f"geliefert={lauf.klassensprache}" in " ".join(zeile.notes)
        assert "angefragt=en" in " ".join(zeile.notes)

    async def test_eine_verworfene_klasse_steht_in_der_zeile(
        self, eingerichtete_datenbank: Datenbank
    ) -> None:
        """„Verworfen und im Transkript vermerkt" — an der Tabelle geprueft."""
        REGISTER.setze(
            oeffne_schreiber(
                eingerichtete_datenbank, ids=SequenceIdFactory(), clock=_FesteUhr()
            )
        )
        provider = ScriptedProvider(
            builders.aufgaben_output(
                [
                    builders.modell_teilaufgabe(
                        "1",
                        symbol_classes=[
                            "gleichungen-und-ungleichungen",
                            "quantenalgebra",
                            "zahlen-und-rechenoperationen",
                            "stufe-mittelstufe",
                        ],
                    )
                ]
            )
        )
        modul = baue_modul(eingerichtete_datenbank, provider)

        await modul.erfasse(blatt(), jetzt=JETZT_UTC)

        zeile = Transkripte(eingerichtete_datenbank).letzte()[0]
        assert any("quantenalgebra" in notiz for notiz in zeile.notes)
        # Kein Fehler: Ein Modell, das eine Klasse erfindet, ist ein normaler
        # Vorgang und kein Ausfall.
        assert zeile.error is None
        assert zeile.parsed_ok is True

    async def test_die_datei_steht_als_referenz_und_nicht_als_base64(
        self, eingerichtete_datenbank: Datenbank
    ) -> None:
        REGISTER.setze(
            oeffne_schreiber(
                eingerichtete_datenbank, ids=SequenceIdFactory(), clock=_FesteUhr()
            )
        )
        modul = baue_modul(
            eingerichtete_datenbank, ScriptedProvider(builders.aufgaben_output())
        )
        datei = blatt()

        await modul.erfasse(datei, jetzt=JETZT_UTC)

        zeile = Transkripte(eingerichtete_datenbank).letzte()[0]
        gesamt = " ".join(zeile.request_blocks)
        assert "[BILD] mediaType=image/png" in gesamt
        assert datei.base64 not in gesamt
        assert datei.base64[:24] not in gesamt


class _FesteUhr:
    """Eine Uhr, die immer denselben Zeitpunkt meldet."""

    def now(self) -> datetime:
        return JETZT


class TestDieDateipruefungLiegtVorDemLauf:
    async def test_eine_abgewiesene_datei_kostet_keinen_lauf(
        self, eingerichtete_datenbank: Datenbank
    ) -> None:
        """Gegenprobe 12.1: kein Providerlauf, keine `runs`-Zeile, keine Aufgabe."""
        REGISTER.setze(
            oeffne_schreiber(
                eingerichtete_datenbank, ids=SequenceIdFactory(), clock=_FesteUhr()
            )
        )
        vorher = Transkripte(eingerichtete_datenbank).anzahl()
        provider = ScriptedProvider(builders.aufgaben_output())
        modul = baue_modul(eingerichtete_datenbank, provider)

        with pytest.raises(DateiAbgewiesenError):
            await modul.erfasse(blatt(b"", "image/png"), jetzt=JETZT_UTC)

        assert provider.call_count == 0
        assert Transkripte(eingerichtete_datenbank).anzahl() == vorher

    async def test_ein_unbekannter_medientyp_kostet_keinen_lauf(
        self, eingerichtete_datenbank: Datenbank
    ) -> None:
        provider = ScriptedProvider(builders.aufgaben_output())
        modul = baue_modul(eingerichtete_datenbank, provider)

        with pytest.raises(DateiAbgewiesenError):
            await modul.erfasse(blatt(b"GIF89a", "image/gif"), jetzt=JETZT_UTC)

        assert provider.call_count == 0

    async def test_eine_zu_grosse_datei_kostet_keinen_lauf(
        self, eingerichtete_datenbank: Datenbank
    ) -> None:
        provider = ScriptedProvider(builders.aufgaben_output())
        modul = baue_modul(eingerichtete_datenbank, provider)
        modul._grenzen = Dateigrenzen(  # type: ignore[attr-defined]
            medientypen=RAHMEN_MEDIENTYPEN, max_bytes=8, max_seiten=RAHMEN_MAX_SEITEN
        )

        with pytest.raises(DateiAbgewiesenError):
            await modul.erfasse(blatt(), jetzt=JETZT_UTC)

        assert provider.call_count == 0
