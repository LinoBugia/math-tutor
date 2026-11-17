"""The class lists of existing subexercises move into the new vocabulary — order 49 §1.

> **Bestand umziehen:** `subexercises.symbol_classes` aller vorhandenen Aufgaben
> werden über `migration-klassen.json` auf die neuen Klassen umgeschrieben, auch
> die gesperrten aus 46; die Lösungen in `solutions` bleiben unberührt; jede
> Zeile, die sich nicht eindeutig umschreiben lässt, ist ein **Befund** und wird
> nicht geraten.
>
> — order 49 §1, quoted, not translated

## Two steps, and why

**Migration step 10** cannot rewrite a list: it is SQL, and the lines stand in a
file of the delivery. It does the one thing that cannot be done later — it marks
every row that exists as written in the **first** vocabulary
(`symbol_class_vocabulary = 1`). The mark is needed because twelve class ids
exist in both vocabularies and three of them mean something else in the second
(`funktionen`, `geometrie`, `stochastik` are superclasses there): from the list
alone nobody can tell which vocabulary it is written in.

**The import** rewrites the marked rows through the lines of
`migration-klassen.json`, in the transaction that writes the catalog, and sets
the mark to `2`. Exactly once: a row marked `2` is never rewritten.

What this file holds:

1. Step 10 marks, and rewrites nothing.
2. Every line of the migration file is applied as it stands — one subexercise
   per line, the lines read from the delivery.
3. A list is rewritten in its order, each class once; a locked list as well,
   and its latch stays; the solutions and the runs do not move.
4. **A class without a line is a finding and is not guessed** (counter-probe 5
   of the order, standing) — nothing is written, the catalog included.
5. Exactly once.
6. A host does not start on a database that was migrated and not imported.
7. A list that grew through its lines can be read by the browser.
"""

from __future__ import annotations

import json
import pathlib
import re
from typing import Any

import httpx
import pytest

from app.core.config import Settings
from app.core.ids import FixedClock, SequenceIdFactory
from app.main import create_app
from app.oracle.aufgabe.contracts import MAX_SYMBOLKLASSEN
from app.oracle.router_client import EXERCISE_PATH
from app.storage.datenbank import Datenbank, verbinde
from app.storage.inhalte import MAX_SUBEXERCISE_CLASSES, Inhalte
from app.storage.konfiguration import Konfiguration, lege_vorgaben_an
from app.storage.migrationen import (
    MIGRATIONEN,
    SCHEMA_VERSION,
    SCHRITT_10,
    lies_version,
    migriere,
)
from app.storage.symbol_catalog import (
    CURRENT_VOCABULARY,
    IMPORT_COMMAND,
    OLD_VOCABULARY,
    CatalogError,
    CatalogMissingError,
    demand_catalog,
    import_catalog,
    import_findings,
    migrate_class_lists,
    pending_class_lists,
)
from app.storage.symbolstammdaten import Symbolstammdaten
from tests.admin_support import all_rows
from tests.catalog_support import (
    MIGRATION_DOCUMENT,
    SCHEMA_ROOT,
    documents,
    facts,
    mutated,
)
from tests.conftest import JETZT, TAXONOMIE, run_lifespan
from tests.oracle import builders
from tests.storage.test_symbolimport import dump
from tools.datenbank.__main__ import EXIT_FINDING, EXIT_OK, main

#: The steps before order 49 — a database as the code of order 54b left it.
BEFORE_STEP_10 = tuple(step for step in MIGRATIONEN if step.version < SCHRITT_10.version)

NOW = "2026-09-20T10:00:00+00:00"


def lines() -> dict[str, list[str]]:
    """The lines of the migration file — read from the delivery, a copy."""
    loaded: dict[str, list[str]] = documents()[MIGRATION_DOCUMENT]
    return loaded


def rewritten(old: list[str], migration: dict[str, list[str]] | None = None) -> list[str]:
    """What a list of the first vocabulary becomes — spelled out here a second
    time **on purpose**: the tests must not ask the code under test.
    """
    migration = lines() if migration is None else migration
    new: list[str] = []
    for name in old:
        for target in migration[name]:
            if target not in new:
                new.append(target)
    return new


def add_old_subexercise(
    datenbank: Datenbank,
    identifier: str,
    classes: list[str],
    *,
    locked: bool = False,
    vocabulary: int | None = OLD_VOCABULARY,
) -> None:
    """A subexercise as a host before order 49 wrote it — by hand, in SQL."""
    exercise = f"ex_{identifier}"
    datenbank.ausfuehren(
        "INSERT INTO exercises (id, user_id, source_file, created_at, curated, origin) "
        "VALUES (?, NULL, 'old.png', ?, 0, 'upload')",
        (exercise, NOW),
    )
    columns = (
        "id, exercise_id, ordinal, label, subexercise_md, ambiguity, symbol_classes, "
        "sol_counter, created_at, symbol_classes_locked"
    )
    values: list[Any] = [
        identifier,
        exercise,
        1,
        "a",
        "Solve $x + 1 = 3$.",
        None,
        json.dumps(classes),
        0,
        NOW,
        int(locked),
    ]
    if vocabulary is not None:
        columns += ", symbol_class_vocabulary"
        values.append(vocabulary)
    marks = ", ".join("?" * len(values))
    datenbank.ausfuehren(
        f"INSERT INTO subexercises ({columns}) VALUES ({marks})",  # noqa: S608 - fixed names
        values,
    )


def stored_list(datenbank: Datenbank, identifier: str) -> tuple[list[str], int, int]:
    """`(classes, vocabulary, latch)` of one subexercise, as the row holds them."""
    row = datenbank.eine_zeile(
        "SELECT symbol_classes, symbol_class_vocabulary, symbol_classes_locked "
        "FROM subexercises WHERE id = ?",
        (identifier,),
    )
    assert row is not None, identifier
    return (
        json.loads(str(row["symbol_classes"])),
        int(row["symbol_class_vocabulary"]),
        int(row["symbol_classes_locked"]),
    )


@pytest.fixture
def at_step_9(leere_datenbank: Datenbank) -> Datenbank:
    """A database as it stood before order 49: the first vocabulary, by hand."""
    migriere(leere_datenbank, migrationen=BEFORE_STEP_10)
    assert lies_version(leere_datenbank.verbindung) == SCHRITT_10.version - 1
    leere_datenbank.ausfuehren(
        "INSERT INTO symbol_classes (id, name, axis, art, label, description) "
        "VALUES ('geometrie', 'geometrie', 'fach', 'fach', '{\"de\": \"Geometrie\"}', "
        '\'{"de": "Die alte Klasse."}\')'
    )
    leere_datenbank.ausfuehren(
        "INSERT INTO symbols (id, latex, unicode, label, explanation, class_ids) "
        "VALUES ('winkel', '\\\\angle', NULL, '{\"de\": \"Winkel\"}', "
        '\'{"de": "Ein alter Satz."}\', \'["geometrie"]\')'
    )
    add_old_subexercise(
        leere_datenbank, "sub_a", ["geometrie", "stufe-mittelstufe"], vocabulary=None
    )
    add_old_subexercise(
        leere_datenbank, "sub_locked", ["bruchrechnung"], locked=True, vocabulary=None
    )
    return leere_datenbank


def test_the_ground_sets_of_this_file_are_not_empty() -> None:
    held = facts()

    assert len(BEFORE_STEP_10) == 9
    assert len(lines()) == held.migration_lines >= 10
    # The reason the mark exists: ids of the first vocabulary that are classes of
    # the second too — and some of them something else there.
    in_both = [name for name in lines() if name in held.class_ids]
    reinterpreted = [name for name in in_both if name in held.superclasses]
    assert len(in_both) >= 1
    assert len(reinterpreted) >= 1
    assert all(lines()[name] != [name] for name in reinterpreted)


class TestStep10MarksAndRewritesNothing:
    def test_every_row_that_exists_is_marked_as_the_first_vocabulary(
        self, at_step_9: Datenbank
    ) -> None:
        ran = migriere(at_step_9)

        # Step 10 and every step after it (since order 56c: step 11, which
        # touches `config` alone) — as `test_solutions_rebuild.py` says it for step 7.
        assert [step.version for step in ran] == list(range(SCHRITT_10.version, SCHEMA_VERSION + 1))
        assert stored_list(at_step_9, "sub_a") == (["geometrie", "stufe-mittelstufe"], 1, 0)
        assert stored_list(at_step_9, "sub_locked") == (["bruchrechnung"], 1, 1)
        assert pending_class_lists(at_step_9) == 2

    def test_a_row_written_afterwards_is_of_the_current_vocabulary(
        self, at_step_9: Datenbank
    ) -> None:
        """The column's default — every writer of this host gets it without
        saying so (`Inhalte` names no vocabulary).
        """
        migriere(at_step_9)

        inhalte = Inhalte(at_step_9)
        inhalte.lege_aufgabe_an(aufgabe_id="ex_new", source_file="new.png", jetzt=JETZT)
        inhalte.lege_teilaufgabe_an(
            teilaufgabe_id="sub_new",
            aufgabe_id="ex_new",
            ordinal=1,
            label="a",
            subexercise_md="Solve.",
            ambiguity=None,
            symbol_classes=("mengenlehre",),
            jetzt=JETZT,
        )

        assert stored_list(at_step_9, "sub_new")[1] == CURRENT_VOCABULARY
        assert pending_class_lists(at_step_9) == 2

    def test_the_old_symbol_rows_are_gone_and_the_tables_wait_for_the_import(
        self, at_step_9: Datenbank
    ) -> None:
        migriere(at_step_9)

        assert at_step_9.abfragen("SELECT id FROM symbols") == []
        assert at_step_9.abfragen("SELECT id FROM symbol_classes") == []
        assert import_findings(at_step_9) == [
            "This database holds no symbol catalog yet. Bring it in with: "
            "python -m tools.datenbank symbol-catalog-import"
        ]


class TestTheImportRewritesThroughTheLines:
    def test_every_line_of_the_migration_file_is_applied_as_it_stands(
        self, datenbank: Datenbank
    ) -> None:
        """One subexercise per line — as many as the delivery has lines."""
        migration = lines()
        for number, old in enumerate(migration):
            add_old_subexercise(datenbank, f"sub_{number}", [old])

        report = import_catalog(datenbank, TAXONOMIE)

        assert report.migration_lines == len(migration) == report.vocabulary.migrated
        for number, (old, targets) in enumerate(migration.items()):
            assert stored_list(datenbank, f"sub_{number}") == (targets, CURRENT_VOCABULARY, 0), old
        # How many lists read differently now: every line that is not "the same id".
        assert report.vocabulary.changed == sum(
            targets != [old] for old, targets in migration.items()
        )
        assert pending_class_lists(datenbank) == 0

    def test_a_list_keeps_its_order_and_names_each_class_once(self, datenbank: Datenbank) -> None:
        """Two old classes whose lines share a target — found in the delivery."""
        migration = lines()
        first, second = next(
            (one, other)
            for one in migration
            for other in migration
            if one != other and set(migration[one]) & set(migration[other])
        )
        stage = facts().stages[0]
        add_old_subexercise(datenbank, "sub_shared", [first, second, stage])

        import_catalog(datenbank, TAXONOMIE)

        classes, vocabulary, _ = stored_list(datenbank, "sub_shared")
        assert classes == rewritten([first, second, stage])
        assert len(classes) == len(set(classes))
        assert len(classes) < len(migration[first]) + len(migration[second]) + 1
        assert classes[-1] == stage and vocabulary == CURRENT_VOCABULARY

    def test_an_id_that_means_something_else_now_is_replaced_by_its_line(
        self, datenbank: Datenbank
    ) -> None:
        """`geometrie` was a class a task could name; in the second vocabulary it
        is a superclass, which no symbol carries. Kept as it stands, the palette
        of that task would be empty — and it would look like a valid list.
        """
        held = facts()
        reinterpreted = next(name for name in lines() if name in held.superclasses)
        add_old_subexercise(datenbank, "sub_super", [reinterpreted])

        import_catalog(datenbank, TAXONOMIE)

        classes, _, _ = stored_list(datenbank, "sub_super")
        assert classes == lines()[reinterpreted]
        assert reinterpreted not in classes
        assert set(classes) <= Symbolstammdaten(datenbank).namable_class_ids()

    def test_a_locked_list_is_rewritten_and_stays_locked(self, datenbank: Datenbank) -> None:
        """ "…auch die gesperrten aus 46." The latch keeps modules B and C from
        adding to the palette; it does not keep its classes from being renamed.
        """
        old = next(name for name, targets in lines().items() if targets != [name])
        add_old_subexercise(datenbank, "sub_locked", [old], locked=True)

        import_catalog(datenbank, TAXONOMIE)

        assert stored_list(datenbank, "sub_locked") == (lines()[old], CURRENT_VOCABULARY, 1)

    def test_an_empty_list_stays_empty_and_is_marked_all_the_same(
        self, datenbank: Datenbank
    ) -> None:
        """A sheet from Markdown has no classes (order 54 §1)."""
        add_old_subexercise(datenbank, "sub_empty", [])

        report = import_catalog(datenbank, TAXONOMIE)

        assert stored_list(datenbank, "sub_empty") == ([], CURRENT_VOCABULARY, 0)
        assert (report.vocabulary.migrated, report.vocabulary.changed) == (1, 0)

    def test_the_solutions_and_the_runs_do_not_move(
        self, eingerichtete_datenbank: Datenbank
    ) -> None:
        """ "…die Lösungen in `solutions` bleiben unberührt." Row by row, value by
        value — for every table that is not the catalog's, with one column of
        `subexercises` as the only thing that moved.
        """
        builders.lege_teilaufgabe_an(eingerichtete_datenbank)
        builders.lege_loesung_an(eingerichtete_datenbank, teilaufgabe_id="sub_1")
        old = next(name for name, targets in lines().items() if targets != [name])
        add_old_subexercise(eingerichtete_datenbank, "sub_old", [old])
        before = all_rows(eingerichtete_datenbank)
        assert len(before["solutions"]) >= 1

        import_catalog(eingerichtete_datenbank, TAXONOMIE)

        after = all_rows(eingerichtete_datenbank)
        for table in ("solutions", "runs", "exercises", "prompts", "config", "users", "secrets"):
            assert after[table] == before[table], table
        moved = {
            key: {name: (row[name], after["subexercises"][key][name]) for name in row}
            for key, row in before["subexercises"].items()
            if after["subexercises"][key] != row
        }
        assert set(moved) == {("sub_old",)}
        changed = {name for name, (was, now) in moved[("sub_old",)].items() if was != now}
        assert changed == {"symbol_classes", "symbol_class_vocabulary"}


class TestAClassWithoutALineIsAFinding:
    """**Counter-probe 5 of order 49, standing**: "eine alte Klasse ohne
    Migrationszeile in einer Aufgabe → Befund statt Raten".
    """

    def test_the_import_stops_names_it_and_writes_nothing(self, datenbank: Datenbank) -> None:
        known = next(iter(lines()))
        add_old_subexercise(datenbank, "sub_ok", [known])
        add_old_subexercise(datenbank, "sub_unknown", [known, "eine-erfundene-klasse"])
        before = dump(datenbank)
        assert before["symbols"] == []

        with pytest.raises(CatalogError) as refused:
            import_catalog(datenbank, TAXONOMIE)

        assert refused.value.findings == (
            "subexercise sub_unknown: class 'eine-erfundene-klasse' of the old vocabulary has "
            "no line in migration-klassen.json",
        )
        assert "Nothing was written, the catalog included" in str(refused.value)
        # The refusal names the two ways out — the host does not start without a
        # catalog, so the operator must be able to act on this line alone.
        assert "give the class a line in migration-klassen.json" in str(refused.value)
        # Nothing: not the catalog, not the good row next to it, not the mark.
        assert dump(datenbank) == before
        assert stored_list(datenbank, "sub_ok") == ([known], OLD_VOCABULARY, 0)
        assert stored_list(datenbank, "sub_unknown")[1] == OLD_VOCABULARY

    def test_it_is_not_kept_when_the_new_vocabulary_happens_to_know_the_name(
        self, datenbank: Datenbank
    ) -> None:
        """The tempting guess: "the id exists in the catalog, so keep it". A
        class of the **second** vocabulary in a list of the **first** has no line
        — and it is a finding like any other, because what the name meant when
        the row was written is not known.
        """
        only_new = next(name for name in facts().topics if name not in lines())
        add_old_subexercise(datenbank, "sub_new_name", [only_new])

        with pytest.raises(CatalogError) as refused:
            import_catalog(datenbank, TAXONOMIE)

        assert only_new in refused.value.findings[0]
        assert stored_list(datenbank, "sub_new_name") == ([only_new], OLD_VOCABULARY, 0)

    def test_a_delivery_that_lost_a_line_is_the_same_finding(
        self, datenbank: Datenbank, tmp_path: pathlib.Path
    ) -> None:
        dropped = next(iter(lines()))
        add_old_subexercise(datenbank, "sub_old", [dropped])

        def drop(files: dict[str, Any]) -> None:
            del files[MIGRATION_DOCUMENT][dropped]

        with pytest.raises(CatalogError) as refused:
            import_catalog(datenbank, mutated(tmp_path, drop), schemas=SCHEMA_ROOT)

        assert refused.value.findings == (
            f"subexercise sub_old: class {dropped!r} of the old vocabulary has no line in "
            f"migration-klassen.json",
        )
        assert datenbank.abfragen("SELECT id FROM symbols") == []

    def test_every_finding_is_named_not_only_the_first(self) -> None:
        rewritten_lists, findings = migrate_class_lists(
            {"sub_1": ["x", "y"], "sub_2": ["z"]}, {"x": ["a"]}
        )

        assert findings == [
            "subexercise sub_1: class 'y' of the old vocabulary has no line in "
            "migration-klassen.json",
            "subexercise sub_2: class 'z' of the old vocabulary has no line in "
            "migration-klassen.json",
        ]
        assert rewritten_lists["sub_1"] == ["a"]

    def test_a_list_past_the_frame_is_a_finding_too(self) -> None:
        """A line may name many classes; a list that could not be read afterwards
        is not written. Not reachable with the delivery's lines — driven on lines
        made for it.
        """
        wide = {f"old-{n}": [f"new-{n}-{m}" for m in range(9)] for n in range(8)}
        assert sum(len(targets) for targets in wide.values()) > MAX_SUBEXERCISE_CLASSES

        _, findings = migrate_class_lists({"sub_wide": list(wide)}, wide)

        assert findings == [
            f"subexercise sub_wide: 72 classes after the migration, the answer to the browser "
            f"carries at most {MAX_SUBEXERCISE_CLASSES}"
        ]


class TestExactlyOnce:
    def test_a_second_import_rewrites_nothing(self, datenbank: Datenbank) -> None:
        """`potenzen-und-wurzeln` is the case that shows it: the id stands in both
        vocabularies, and its line names it **and** a second class. Rewritten
        twice, the list would grow at every import.
        """
        growing = next(
            name for name, targets in lines().items() if name in targets and len(targets) > 1
        )
        add_old_subexercise(datenbank, "sub_twice", [growing])

        first = import_catalog(datenbank, TAXONOMIE)
        after_first = stored_list(datenbank, "sub_twice")
        second = import_catalog(datenbank, TAXONOMIE)

        assert first.vocabulary.migrated == 1 and second.vocabulary.migrated == 0
        assert after_first == (lines()[growing], CURRENT_VOCABULARY, 0)
        assert stored_list(datenbank, "sub_twice") == after_first

    def test_a_row_of_the_current_vocabulary_is_never_rewritten(self, datenbank: Datenbank) -> None:
        growing = next(
            name for name, targets in lines().items() if name in targets and len(targets) > 1
        )
        add_old_subexercise(datenbank, "sub_current", [growing], vocabulary=CURRENT_VOCABULARY)

        report = import_catalog(datenbank, TAXONOMIE)

        assert report.vocabulary.migrated == 0
        assert stored_list(datenbank, "sub_current") == ([growing], CURRENT_VOCABULARY, 0)

    def test_a_current_row_that_names_a_class_the_delivery_retired_is_a_finding(
        self, datenbank: Datenbank, tmp_path: pathlib.Path
    ) -> None:
        """The next delivery may drop a class. A list that names it is then a list
        the client cannot resolve — said at the import, not found in the browser.
        """
        import_catalog(datenbank, TAXONOMIE)
        add_old_subexercise(
            datenbank, "sub_retired", ["a-class-of-yesterday"], vocabulary=CURRENT_VOCABULARY
        )
        before = dump(datenbank)

        with pytest.raises(CatalogError) as refused:
            import_catalog(datenbank, TAXONOMIE)

        assert (
            "subexercise sub_retired: names ['a-class-of-yesterday']" in refused.value.findings[0]
        )
        assert dump(datenbank) == before


class TestTheHostDoesNotStartInBetween:
    """Migrated and not imported: module A would get an empty class block."""

    def test_the_start_check_names_the_command(self, at_step_9: Datenbank) -> None:
        migriere(at_step_9)
        lege_vorgaben_an(at_step_9, jetzt=JETZT)

        with pytest.raises(CatalogMissingError, match=re.escape(IMPORT_COMMAND)):
            demand_catalog(at_step_9, Konfiguration(at_step_9))

    def test_a_catalog_with_lists_still_to_move_is_refused_too(
        self, eingerichtete_datenbank: Datenbank
    ) -> None:
        """A database copied together by hand: the catalog is there, a row of the
        first vocabulary is too. The import carries it over — until then the
        palette of that task would be built from names of another catalog.
        """
        add_old_subexercise(eingerichtete_datenbank, "sub_left", [next(iter(lines()))])

        still_named = re.escape("1 subexercise(s) still name symbol classes")
        with pytest.raises(CatalogMissingError, match=still_named):
            demand_catalog(eingerichtete_datenbank, Konfiguration(eingerichtete_datenbank))

        import_catalog(eingerichtete_datenbank, TAXONOMIE)
        demand_catalog(eingerichtete_datenbank, Konfiguration(eingerichtete_datenbank))

    def test_stand_says_it_and_names_the_next_command(
        self, at_step_9: Datenbank, datenbankpfad: pathlib.Path
    ) -> None:
        """What `start.sh` asks before it starts the host (order 54b)."""
        at_step_9.schliessen()

        def stand() -> tuple[int, str]:
            written: list[str] = []
            code = main(
                ["--pfad", str(datenbankpfad), "stand", "--strict"], schreiben=written.append
            )
            return code, "\n".join(written)

        def run(*arguments: str) -> None:
            assert (
                main(["--pfad", str(datenbankpfad), *arguments], schreiben=lambda _: None)
                == EXIT_OK
            )

        code, output = stand()
        assert code == EXIT_FINDING and "Next: python -m tools.datenbank migrieren" in output
        run("migrieren")
        run("konfiguration-anlegen")
        run("prompts-import")

        code, output = stand()

        assert code == EXIT_FINDING
        assert "Symbol catalog       : 1 finding(s)" in output
        assert "This database holds no symbol catalog yet." in output
        assert output.rstrip().endswith(
            "Next: python -m tools.datenbank symbol-catalog-import   — then run stand again."
        )

        run("symbol-catalog-import", "--source", str(TAXONOMIE))
        code, output = stand()

        assert code == EXIT_OK, output
        assert "Symbol catalog       : in order" in output
        with verbinde(datenbankpfad, anlegen=False) as migrated:
            # The two rows of the fixture went through their lines.
            assert stored_list(migrated, "sub_a") == (
                rewritten(["geometrie", "stufe-mittelstufe"]),
                CURRENT_VOCABULARY,
                0,
            )
            assert stored_list(migrated, "sub_locked") == (
                rewritten(["bruchrechnung"]),
                CURRENT_VOCABULARY,
                1,
            )


class TestAListThatGrewCanBeRead:
    """The lines fan out — up to five new classes for one old one. Until order 49
    the answer to the browser carried at most eight classes, and a longer list
    was HTTP 500 for good.
    """

    def test_the_frame_of_the_answer_is_the_frame_of_the_column(self) -> None:
        held = facts()

        assert MAX_SYMBOLKLASSEN == MAX_SUBEXERCISE_CLASSES
        # Every class a subexercise can name fits — so no list of distinct
        # classes of the catalog can be too long to read.
        assert len(held.namable) <= MAX_SUBEXERCISE_CLASSES
        widest = max(len(targets) for targets in lines().values())
        assert widest >= 2

    async def test_the_browser_reads_a_list_of_more_than_eight_classes(
        self, eingerichteter_pfad: pathlib.Path, clock: FixedClock, id_factory: SequenceIdFactory
    ) -> None:
        migration = lines()
        # The old classes with the widest lines, as many as module A could name.
        widest = sorted(migration, key=lambda name: len(migration[name]), reverse=True)[:4]
        stage = facts().stages[0]
        expected = rewritten([*widest, stage])
        assert len(expected) > 8, "the delivery's lines no longer exceed the old bound"
        with verbinde(eingerichteter_pfad, anlegen=False) as datenbank:
            add_old_subexercise(datenbank, "sub_wide", [*widest, stage])
            import_catalog(datenbank, TAXONOMIE)

        app = create_app(
            Settings(environment="test", db_path=str(eingerichteter_pfad), log_json=True),
            clock=clock,
            id_factory=id_factory,
        )
        async with (
            run_lifespan(app),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://host.test"
            ) as client,
        ):
            answer = await client.get(EXERCISE_PATH.format(exerciseId="ex_sub_wide"))

        assert answer.status_code == 200, answer.text[:300]
        assert answer.json()["subexercises"][0]["symbolClasses"] == expected
