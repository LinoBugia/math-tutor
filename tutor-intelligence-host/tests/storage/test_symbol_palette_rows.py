"""The two rows of the palette — base symbols and stage rule (order 49 §2).

> **Grundzeichen** als Daten. Startbestand sind die acht IDs aus der
> Entscheidung, geprüfter Wertebereich: nur vorhandene Symbol-IDs, keine
> doppelten, höchstens eine Obergrenze (Vorschlag 24).
> **Stufenregel** als Konfigurationszeile mit Wert `kumulativ` (Vorgabe) oder
> `exakt`. Der Client liest sie, statt sie fest einzubauen.
>
> — order 49 §2, quoted, not translated. The two values are `cumulative` and
> `exact` on the wire: values of a configuration row are English.

A row has a range in three layers (`app/storage/konfiguration.py`): the frame in
the code, the bounds of the row, the value. For the base symbols there is a
fourth thing no bound of a row can say — that every id **is a symbol of the
catalog**. It is asked by one function wherever the row is read
(`symbol_catalog.base_symbols`): the route of the client, the console before it
writes, the start of the host, and `stand`. This file holds that function and
the places that ask it.

That the generic range checks see the two rows — a value over the frame, a
broken pattern, a foreign value of the enumeration — is held for every row
there is in `tests/storage/test_konfiguration.py` and
`tests/integration/test_admin_setting.py`.
"""

from __future__ import annotations

import pathlib

import pytest

from app.core.config import Settings
from app.main import create_app
from app.storage.datenbank import Datenbank
from app.storage.konfiguration import (
    BASE_SYMBOLS_DEFAULT,
    MAX_BASE_SYMBOLS,
    PALETTE_ROWS,
    ZEILEN,
    Konfiguration,
    KonfigurationsError,
    setze,
)
from app.storage.symbol_catalog import (
    BASE_SYMBOLS_ROW,
    STAGE_RULE_ROW,
    CatalogMissingError,
    base_symbol_findings,
    base_symbols,
    catalog_findings,
    demand_catalog,
    palette_findings,
    split_base_symbols,
    stored_symbol_ids,
)
from tests.catalog_support import facts
from tests.conftest import JETZT
from tools.datenbank.__main__ import EXIT_OK, main

#: The start stock, word for word from the decision of 2026-10-02 §2 — the one
#: place in the tests where symbol ids are written down, because the decision
#: writes them down. That each is a symbol of the delivery is asked below.
THE_DECISIONS_EIGHT = (
    "plus",
    "minus",
    "gleich",
    "kleiner",
    "groesser",
    "klammer-rund",
    "doppelpunkt-geteilt",
    "unbekannte-x",
)


def test_the_ground_sets_of_this_file_are_not_empty() -> None:
    assert len(THE_DECISIONS_EIGHT) == 8
    assert len(PALETTE_ROWS) == 2


class TestTheStartStock:
    def test_the_default_of_the_row_is_the_eight_of_the_decision(self) -> None:
        assert split_base_symbols(BASE_SYMBOLS_DEFAULT) == list(THE_DECISIONS_EIGHT)
        assert ZEILEN[BASE_SYMBOLS_ROW].vorgabe == BASE_SYMBOLS_DEFAULT

    def test_each_of_the_eight_is_a_symbol_of_the_delivery(self) -> None:
        delivered = set(facts().symbol_ids)

        assert [name for name in THE_DECISIONS_EIGHT if name not in delivered] == []

    def test_a_fresh_database_reads_them(self, eingerichtete_datenbank: Datenbank) -> None:
        konfiguration = Konfiguration(eingerichtete_datenbank)

        read = base_symbols(konfiguration, stored_symbol_ids(eingerichtete_datenbank))

        assert read == list(THE_DECISIONS_EIGHT)
        assert konfiguration.auswahl(STAGE_RULE_ROW) == "cumulative"

    def test_the_two_rows_are_the_rows_of_the_palette(self) -> None:
        assert PALETTE_ROWS == (BASE_SYMBOLS_ROW, STAGE_RULE_ROW)
        assert ZEILEN[STAGE_RULE_ROW].vokabular == ("cumulative", "exact")
        assert ZEILEN[STAGE_RULE_ROW].vorgabe == "cumulative"


class TestTheRangeBeyondThePattern:
    """ "Nur vorhandene Symbol-IDs, keine doppelten, höchstens eine Obergrenze.\""""

    def test_a_symbol_the_catalog_does_not_have(self) -> None:
        known = facts().symbol_ids

        findings = base_symbol_findings(f"{known[0]},no-such-symbol", known)

        assert findings == [
            "symbols.base_symbols names symbols the catalog does not have: ['no-such-symbol']."
        ]

    def test_a_symbol_named_twice(self) -> None:
        known = facts().symbol_ids

        findings = base_symbol_findings(f"{known[0]},{known[1]},{known[0]}", known)

        assert findings == [f"symbols.base_symbols names symbols twice: ['{known[0]}']."]

    def test_one_more_than_the_frame(self) -> None:
        known = facts().symbol_ids
        assert len(known) > MAX_BASE_SYMBOLS

        at_the_frame = base_symbol_findings(",".join(known[:MAX_BASE_SYMBOLS]), known)
        over_it = base_symbol_findings(",".join(known[: MAX_BASE_SYMBOLS + 1]), known)

        assert at_the_frame == []
        assert over_it == [
            f"symbols.base_symbols names {MAX_BASE_SYMBOLS + 1} symbols; at most "
            f"{MAX_BASE_SYMBOLS} are base symbols."
        ]

    def test_every_finding_at_once(self) -> None:
        known = facts().symbol_ids
        value = ",".join([*known[: MAX_BASE_SYMBOLS + 1], known[0], "no-such-symbol"])

        assert len(base_symbol_findings(value, known)) == 3

    def test_none_at_all_is_inside_the_range(self) -> None:
        """No base symbols is a choice the operator has."""
        assert split_base_symbols("") == []
        assert base_symbol_findings("", facts().symbol_ids) == []

    def test_the_frame_of_the_row_holds_the_most_it_may_name(self) -> None:
        """Twenty-four ids of the longest kind the delivery has, with their
        commas, fit into the length frame of the row — or the frame of the count
        could not be reached.
        """
        longest = max(len(name) for name in facts().symbol_ids)
        needed = MAX_BASE_SYMBOLS * longest + (MAX_BASE_SYMBOLS - 1)

        assert ZEILEN[BASE_SYMBOLS_ROW].maximum is not None
        assert needed <= ZEILEN[BASE_SYMBOLS_ROW].maximum


class TestTheReaderRefusesLoudly:
    """Grundsatz K: never a shortened list, never the default in its place."""

    def test_a_row_written_past_the_console_is_refused_where_it_is_read(
        self, eingerichtete_datenbank: Datenbank
    ) -> None:
        setze(eingerichtete_datenbank, BASE_SYMBOLS_ROW, "plus,no-such-symbol", jetzt=JETZT)
        konfiguration = Konfiguration(eingerichtete_datenbank)

        with pytest.raises(KonfigurationsError, match="names symbols the catalog does not have"):
            base_symbols(konfiguration, stored_symbol_ids(eingerichtete_datenbank))

        assert palette_findings(eingerichtete_datenbank, konfiguration) == [
            "symbols.base_symbols names symbols the catalog does not have: ['no-such-symbol']."
        ]

    def test_a_value_that_is_no_list_of_ids_is_refused_by_the_pattern(
        self, eingerichtete_datenbank: Datenbank
    ) -> None:
        setze(eingerichtete_datenbank, BASE_SYMBOLS_ROW, "plus, minus", jetzt=JETZT)

        with pytest.raises(KonfigurationsError, match="passt nicht auf"):
            base_symbols(
                Konfiguration(eingerichtete_datenbank), stored_symbol_ids(eingerichtete_datenbank)
            )

    def test_both_rows_are_asked_and_both_findings_come_back(
        self, eingerichtete_datenbank: Datenbank
    ) -> None:
        setze(eingerichtete_datenbank, BASE_SYMBOLS_ROW, "plus,plus", jetzt=JETZT)
        setze(eingerichtete_datenbank, STAGE_RULE_ROW, "kumulativ", jetzt=JETZT)

        findings = palette_findings(eingerichtete_datenbank, Konfiguration(eingerichtete_datenbank))

        assert len(findings) == 2
        assert "names symbols twice" in findings[0]
        assert "kumulativ" in findings[1] and "cumulative, exact" in findings[1]

    def test_a_database_as_it_should_be_has_no_finding(
        self, eingerichtete_datenbank: Datenbank
    ) -> None:
        """Counter-probe: the checks do not refuse what is in order."""
        konfiguration = Konfiguration(eingerichtete_datenbank)

        assert catalog_findings(eingerichtete_datenbank, konfiguration) == []
        demand_catalog(eingerichtete_datenbank, konfiguration)


class TestTheCommandLineSaysWhatItSet:
    """`konfiguration-setzen` writes unchecked and reads back at once — "wer sie
    hier setzt, soll den Befund trotzdem sofort sehen" (`_melde_wert`). For the
    base symbols that includes the part of the range no bound of a row can say.
    """

    def test_a_symbol_the_catalog_does_not_have_is_said_at_once(
        self, eingerichteter_pfad: pathlib.Path
    ) -> None:
        said: list[str] = []
        arguments = ["--pfad", str(eingerichteter_pfad), "konfiguration-setzen"]

        code = main(
            [*arguments, "--key", BASE_SYMBOLS_ROW, "--wert", "plus,no-such-symbol"],
            schreiben=said.append,
        )

        assert code == EXIT_OK
        assert [line for line in said if "names symbols the catalog does not have" in line]
        assert not [line for line in said if "liegt in seinem Bereich" in line]

    def test_a_value_inside_the_whole_range_is_confirmed(
        self, eingerichteter_pfad: pathlib.Path
    ) -> None:
        """Counter-probe: the line of confirmation is still there for a value that holds."""
        said: list[str] = []
        arguments = ["--pfad", str(eingerichteter_pfad), "konfiguration-setzen"]

        code = main(
            [*arguments, "--key", BASE_SYMBOLS_ROW, "--wert", "plus,minus"], schreiben=said.append
        )

        assert code == EXIT_OK
        assert said[-1] == "  Wert liegt in seinem Bereich."


class TestTheHostDoesNotStartOnABrokenRow:
    """Read per request **and demanded at start** — a row that would refuse the
    first request refuses the start instead.
    """

    def test_a_base_symbol_the_catalog_does_not_have_stops_the_start(
        self, eingerichteter_pfad: pathlib.Path, eingerichtete_datenbank: Datenbank
    ) -> None:
        setze(eingerichtete_datenbank, BASE_SYMBOLS_ROW, "no-such-symbol", jetzt=JETZT)

        with pytest.raises(CatalogMissingError, match="names symbols the catalog does not have"):
            create_app(Settings(environment="test", db_path=str(eingerichteter_pfad)))

    def test_a_stage_rule_outside_its_values_stops_the_start(
        self, eingerichteter_pfad: pathlib.Path, eingerichtete_datenbank: Datenbank
    ) -> None:
        setze(eingerichtete_datenbank, STAGE_RULE_ROW, "exakt", jetzt=JETZT)

        with pytest.raises(CatalogMissingError, match="cumulative, exact"):
            create_app(Settings(environment="test", db_path=str(eingerichteter_pfad)))

    def test_a_missing_row_stops_the_start_and_names_the_command(
        self, eingerichteter_pfad: pathlib.Path, eingerichtete_datenbank: Datenbank
    ) -> None:
        """A database of a release before order 49, migrated and imported, without
        `konfiguration-anlegen`.
        """
        eingerichtete_datenbank.ausfuehren("DELETE FROM config WHERE key = ?", (STAGE_RULE_ROW,))

        with pytest.raises(CatalogMissingError, match="konfiguration-anlegen"):
            create_app(Settings(environment="test", db_path=str(eingerichteter_pfad)))

    def test_a_database_without_its_catalog_stops_the_start(
        self, eingerichteter_pfad: pathlib.Path, eingerichtete_datenbank: Datenbank
    ) -> None:
        eingerichtete_datenbank.ausfuehren("DELETE FROM symbol_catalog_meta")

        with pytest.raises(CatalogMissingError, match="symbol-catalog-import"):
            create_app(Settings(environment="test", db_path=str(eingerichteter_pfad)))

    def test_the_fixture_database_starts(self, eingerichteter_pfad: pathlib.Path) -> None:
        """Counter-probe to the four stops above."""
        create_app(Settings(environment="test", db_path=str(eingerichteter_pfad)))
