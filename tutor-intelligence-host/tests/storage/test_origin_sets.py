"""The origins of a solution, split into two sets: readable and writable.

`READABLE_ORIGINS` is every origin a stored version may carry — the set of the
database's `CHECK` — and so every origin a reader has to understand.
`WRITABLE_ORIGINS` is what `schreibe_loesung()` writes. They differ by `agent`
today, which has a write path of its own. When a writer goes, its origin
leaves the second set and stays in the first: old versions still carry it.

Both sets are held as equalities over their values, so that a change to either
is a decision taken here too, and not a line that slips in.
"""

from __future__ import annotations

import sqlite3

import pytest

from app.storage import inhalte as inhalte_module
from app.storage.datenbank import Datenbank
from app.storage.inhalte import (
    HERKUENFTE,
    READABLE_ORIGINS,
    WRITABLE_ORIGINS,
    InhaltNichtGefundenError,
)
from tests.oracle import builders

SUB = "sub_origins"
NOW = "2026-11-27T12:00:00+00:00"

#: What the database is asked about: every readable origin and three it must
#: refuse — an invented one, a different spelling, the empty string.
REFUSED_ORIGIN_CANDIDATES = ("fifth", "SOLVER", "")


def accepted_by_the_check(datenbank: Datenbank) -> tuple[str, ...]:
    """The origins the `CHECK` of `solutions.origin` accepts — asked of the
    database row by row, not read off a literal.

    Each value is offered the way its writer would offer it: an `agent` row with
    its sub-conversation, every other one without (the second `CHECK` of
    migration step 12).
    """
    builders.lege_teilaufgabe_an(datenbank, teilaufgabe_id=SUB, aufgabe_id="ex_origins")
    accepted = []
    for version, origin in enumerate((*READABLE_ORIGINS, *REFUSED_ORIGIN_CANDIDATES), start=1):
        conversation = "invk_probe" if origin == "agent" else None
        try:
            datenbank.ausfuehren(
                "INSERT INTO solutions (id, subexercise_id, version, solution_md, origin, "
                "created_at, sub_conversation_id) VALUES (?, ?, ?, 'typed by hand', ?, ?, ?)",
                (f"sol_probe_{version}", SUB, version, origin, NOW, conversation),
            )
        except sqlite3.IntegrityError:
            continue
        accepted.append(origin)
    return tuple(accepted)


def write(datenbank: Datenbank, origin: str, number: int = 1) -> None:
    builders.lege_loesung_an(
        datenbank, teilaufgabe_id=SUB, origin=origin, loesung_id=f"sol_written_{number}"
    )


class TestReadableIsTheCheck:
    def test_readable_is_exactly_what_the_database_accepts(
        self, eingerichtete_datenbank: Datenbank
    ) -> None:
        assert accepted_by_the_check(eingerichtete_datenbank) == READABLE_ORIGINS

    def test_the_values_are_these(self) -> None:
        assert READABLE_ORIGINS == ("solver", "reconsult", "curated", "agent")
        # `reconsult` left the writable set with module C; `solver` stays for the
        # sample data and the set-up of tests.
        assert WRITABLE_ORIGINS == ("solver", "curated")

    def test_the_old_name_is_the_readable_set(self) -> None:
        assert HERKUENFTE is READABLE_ORIGINS

    def test_the_database_is_offered_values_it_must_refuse(self) -> None:
        """Without them "exactly what it accepts" would not tell a check from none."""
        assert len(REFUSED_ORIGIN_CANDIDATES) == 3


class TestWritableIsASubsetThatIsReallyWritten:
    def test_writable_is_a_non_empty_subset_of_readable(self) -> None:
        assert WRITABLE_ORIGINS
        assert set(WRITABLE_ORIGINS) <= set(READABLE_ORIGINS)
        assert len(set(WRITABLE_ORIGINS)) == len(WRITABLE_ORIGINS)

    def test_every_writable_origin_is_written(self, eingerichtete_datenbank: Datenbank) -> None:
        builders.lege_teilaufgabe_an(
            eingerichtete_datenbank, teilaufgabe_id=SUB, aufgabe_id="ex_origins"
        )
        for number, origin in enumerate(WRITABLE_ORIGINS, start=1):
            write(eingerichtete_datenbank, origin, number)

        written = [
            str(row["origin"])
            for row in eingerichtete_datenbank.abfragen(
                "SELECT origin FROM solutions WHERE subexercise_id = ? ORDER BY version", (SUB,)
            )
        ]
        assert tuple(written) == WRITABLE_ORIGINS

    def test_a_readable_origin_outside_writable_is_refused(
        self, eingerichtete_datenbank: Datenbank
    ) -> None:
        builders.lege_teilaufgabe_an(
            eingerichtete_datenbank, teilaufgabe_id=SUB, aufgabe_id="ex_origins"
        )
        readable_only = [origin for origin in READABLE_ORIGINS if origin not in WRITABLE_ORIGINS]

        assert readable_only == ["reconsult", "agent"]
        with pytest.raises(InhaltNichtGefundenError, match=r"save_agent_version\(\) only"):
            write(eingerichtete_datenbank, "agent")
        with pytest.raises(InhaltNichtGefundenError, match="'reconsult' is readable only"):
            write(eingerichtete_datenbank, "reconsult")
        assert eingerichtete_datenbank.abfragen(
            "SELECT id FROM solutions WHERE subexercise_id = ?", (SUB,)
        ) == []

    def test_an_old_version_of_module_c_stays_readable(
        self, eingerichtete_datenbank: Datenbank
    ) -> None:
        """Module C wrote `reconsult` until it was removed; such a row is read
        like any other, and it is the youngest when it was written last."""
        from app.storage.inhalte import Inhalte

        builders.lege_teilaufgabe_an(
            eingerichtete_datenbank, teilaufgabe_id=SUB, aufgabe_id="ex_origins"
        )
        write(eingerichtete_datenbank, "solver", 1)
        builders.lege_alte_loesung_an(
            eingerichtete_datenbank, teilaufgabe_id=SUB, loesung_id="sol_old_c", origin="reconsult"
        )

        youngest = Inhalte(eingerichtete_datenbank).juengste_loesung(SUB)
        assert youngest is not None
        assert (youngest.id, youngest.origin, youngest.version) == ("sol_old_c", "reconsult", 2)

    def test_counter_probe_reconsult_put_back_is_written_again(
        self, eingerichtete_datenbank: Datenbank, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The refusal above comes from the set, not from a rule of its own."""
        builders.lege_teilaufgabe_an(
            eingerichtete_datenbank, teilaufgabe_id=SUB, aufgabe_id="ex_origins"
        )
        monkeypatch.setattr(
            inhalte_module, "WRITABLE_ORIGINS", ("solver", "reconsult", "curated")
        )

        write(eingerichtete_datenbank, "reconsult")

    def test_an_unknown_origin_is_refused_naming_the_readable_set(
        self, eingerichtete_datenbank: Datenbank
    ) -> None:
        builders.lege_teilaufgabe_an(
            eingerichtete_datenbank, teilaufgabe_id=SUB, aufgabe_id="ex_origins"
        )
        with pytest.raises(InhaltNichtGefundenError, match="solver, reconsult, curated, agent"):
            write(eingerichtete_datenbank, "fifth")


class TestTheSetsAreWhatTheWritePathReads:
    """Standing counter-probes: the write path reads the two sets themselves."""

    def test_an_origin_taken_out_of_writable_is_refused_and_stays_readable(
        self, eingerichtete_datenbank: Datenbank, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        builders.lege_teilaufgabe_an(
            eingerichtete_datenbank, teilaufgabe_id=SUB, aufgabe_id="ex_origins"
        )
        monkeypatch.setattr(inhalte_module, "WRITABLE_ORIGINS", ("curated",))

        with pytest.raises(InhaltNichtGefundenError, match="'solver' is readable only"):
            write(eingerichtete_datenbank, "solver")
        write(eingerichtete_datenbank, "curated")

    def test_an_origin_taken_out_of_readable_is_unknown(
        self, eingerichtete_datenbank: Datenbank, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        builders.lege_teilaufgabe_an(
            eingerichtete_datenbank, teilaufgabe_id=SUB, aufgabe_id="ex_origins"
        )
        monkeypatch.setattr(inhalte_module, "READABLE_ORIGINS", ("solver", "reconsult", "agent"))

        with pytest.raises(InhaltNichtGefundenError, match="'curated' ist unbekannt"):
            write(eingerichtete_datenbank, "curated")
