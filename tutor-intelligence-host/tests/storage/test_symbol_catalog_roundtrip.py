"""Import, export, and the console in between — order 49 §6 and "Nachweis".

> **Rundlauf:** Import, dann Export, ergibt Dateien, die inhaltlich der
> Lieferung gleich sind. Eine Konsolenänderung erscheint im Export.
>
> **CLI:** `katalog-export` schreibt den Stand der Datenbank zurück in Dateien
> im Format der Taxonomie. `katalog-import` über eine Datenbank mit
> Konsolenänderungen wird **abgewiesen**, außer mit ausdrücklichem Schalter, und
> nennt die betroffenen Symbole.
>
> — order 49, quoted, not translated. The two commands are called
> `symbol-catalog-export` and `symbol-catalog-import` here: `katalog` is the
> catalog of runs since order 37, and command names are English.

What this file holds:

1. **The round trip** — the five exported files are equal to the delivery, as
   documents and byte for byte; and an export read back is the same catalog.
2. **A change of the console appears in the export** — in exactly the files and
   the members it concerns, and nowhere else.
3. **An import over a changed database is refused** (counter-probe 4 of the
   order, standing) — it names the symbols, says which of them it would
   overwrite, and writes nothing. With the switch it runs, and says what it
   overwrote.
4. **The export writes files and nothing else** — no row moves, an existing
   file is not replaced unasked, a catalog that does not hold is not exported.

Everything runs through the command line (`tools.datenbank`), the way the
operator runs it; the functions behind it are held in `test_symbolimport.py`.
"""

from __future__ import annotations

import hashlib
import json
import pathlib
from typing import Any

import pytest

from app.storage.datenbank import Datenbank, verbinde
from app.storage.symbol_catalog import (
    OVERWRITE_SWITCH,
    ImportRefusedError,
    LocaleTexts,
    SymbolChange,
    edited_symbols,
    export_catalog,
    import_catalog,
    read_catalog,
    read_delivery,
    set_symbol_checked,
)
from tests.catalog_support import (
    BASE_DOCUMENT,
    CATALOG_FILES,
    SCHEMA_ROOT,
    SYMBOL_DOCUMENT,
    documents,
    facts,
    symbol_record,
)
from tests.conftest import JETZT, TAXONOMIE
from tests.storage.test_symbolimport import dump
from tools.datenbank.__main__ import (
    EXIT_BEDIENFEHLER,
    EXIT_OK,
    SHOWN_EDITED_SYMBOLS,
    main,
)


def run(*arguments: str, path: pathlib.Path) -> tuple[int, str]:
    """The command line, with what it wrote."""
    lines: list[str] = []
    code = main(["--pfad", str(path), *arguments], schreiben=lines.append)
    return code, "\n".join(lines)


def export_to(target: pathlib.Path, *, path: pathlib.Path, more: tuple[str, ...] = ()) -> str:
    code, output = run("symbol-catalog-export", "--target", str(target), *more, path=path)
    assert code == EXIT_OK, output
    return output


def changed_label(datenbank: Datenbank, symbol_id: str) -> dict[str, str]:
    """Changes the label of one symbol the way the console does. Returns the new one."""
    label = dict(symbol_record(documents(), symbol_id)["label"])
    fallback = facts().fallback_locale
    new = {**label, fallback: label[fallback] + " (console)"}
    verdict = set_symbol_checked(datenbank, SymbolChange(symbol_id=symbol_id, label=new), now=JETZT)
    assert verdict.changed
    return new


def file_hashes(directory: pathlib.Path) -> dict[str, str]:
    return {
        name: hashlib.sha256((directory / name).read_bytes()).hexdigest() for name in CATALOG_FILES
    }


class TestTheRoundTrip:
    def test_the_export_is_the_delivery_document_for_document(
        self, eingerichteter_pfad: pathlib.Path, tmp_path: pathlib.Path
    ) -> None:
        """ "…Dateien, die inhaltlich der Lieferung gleich sind.\""""
        target = tmp_path / "export"

        export_to(target, path=eingerichteter_pfad)

        delivered = documents()
        assert sorted(path.name for path in target.iterdir()) == sorted(CATALOG_FILES)
        for name in CATALOG_FILES:
            exported = json.loads((target / name).read_text(encoding="utf-8"))
            assert exported == delivered[name], name

    def test_the_export_is_the_delivery_byte_for_byte(
        self, eingerichteter_pfad: pathlib.Path, tmp_path: pathlib.Path
    ) -> None:
        """More than the order asks: for the delivery as it lies there today the
        files are **identical** — member order, language order, the order of the
        notes, the line break at the end. A diff against the symbol tree is then
        a diff of what the console changed, and of nothing else.
        """
        target = tmp_path / "export"

        output = export_to(target, path=eingerichteter_pfad)

        assert file_hashes(target) == file_hashes(TAXONOMIE)
        assert output.count("as imported") == len(CATALOG_FILES)
        assert "DIFFERS" not in output
        assert "no symbol was changed in the console since the last import." in output

    def test_an_export_read_back_is_the_same_catalog(
        self, eingerichteter_pfad: pathlib.Path, tmp_path: pathlib.Path
    ) -> None:
        """Export → import of the export → export: a fixed point. The export
        carries no schema; it is read against the schemas of the symbol tree.
        """
        first, second = tmp_path / "first", tmp_path / "second"
        export_to(first, path=eingerichteter_pfad)
        with verbinde(eingerichteter_pfad, anlegen=False) as datenbank:
            before = dump(datenbank)

        code, output = run(
            "symbol-catalog-import",
            "--source",
            str(first),
            "--schemas",
            str(SCHEMA_ROOT),
            path=eingerichteter_pfad,
        )
        export_to(second, path=eingerichteter_pfad)

        assert code == EXIT_OK, output
        assert file_hashes(first) == file_hashes(second)
        with verbinde(eingerichteter_pfad, anlegen=False) as datenbank:
            assert dump(datenbank) == before

    def test_what_is_read_from_the_database_passes_the_import_contract(
        self, eingerichteter_pfad: pathlib.Path, tmp_path: pathlib.Path
    ) -> None:
        """ "…im Format der Taxonomie": the three schemas and the form function
        accept the export — the same reader an import uses.
        """
        target = tmp_path / "export"
        export_to(target, path=eingerichteter_pfad)

        delivery = read_delivery(target, schemas=SCHEMA_ROOT)

        assert len(delivery.catalog.symbol_records) == len(facts().symbol_ids)


class TestAChangeOfTheConsoleAppearsInTheExport:
    def test_a_changed_label_stands_in_both_symbol_files_and_nowhere_else(
        self, eingerichteter_pfad: pathlib.Path, tmp_path: pathlib.Path
    ) -> None:
        held = facts()
        symbol_id = held.symbol_ids[0]
        with verbinde(eingerichteter_pfad, anlegen=False) as datenbank:
            new_label = changed_label(datenbank, symbol_id)
        target = tmp_path / "export"

        output = export_to(target, path=eingerichteter_pfad)

        delivered = documents()
        exported = {
            name: json.loads((target / name).read_text(encoding="utf-8")) for name in CATALOG_FILES
        }
        # The two files that carry a label differ — in that label, and in nothing else.
        for name in (BASE_DOCUMENT, SYMBOL_DOCUMENT):
            assert symbol_record({SYMBOL_DOCUMENT: exported[name]}, symbol_id)["label"] == new_label
            expected = delivered[name]
            symbol_record({SYMBOL_DOCUMENT: expected}, symbol_id)["label"] = new_label
            assert exported[name] == expected, name
        # The other three are the files that were imported.
        untouched = [name for name in CATALOG_FILES if name not in (BASE_DOCUMENT, SYMBOL_DOCUMENT)]
        assert len(untouched) == 3
        before, after = file_hashes(TAXONOMIE), file_hashes(target)
        assert [name for name in CATALOG_FILES if before[name] == after[name]] == untouched
        # And the command says all of it.
        assert output.count("as imported") == 3
        assert output.count("DIFFERS from the import") == 2
        assert f"changed in the console since the last import: 1 symbol(s): {symbol_id}" in output

    def test_a_changed_card_stands_in_the_export_with_its_composed_markdown(
        self, eingerichteter_pfad: pathlib.Path, tmp_path: pathlib.Path
    ) -> None:
        files = documents()
        fallback = facts(files).fallback_locale
        record = files[SYMBOL_DOCUMENT]["symbole"][2]
        content = {
            **record["explanation_content"][fallback],
            "summary": "A summary typed in the console.",
        }
        with verbinde(eingerichteter_pfad, anlegen=False) as datenbank:
            set_symbol_checked(
                datenbank,
                SymbolChange(
                    symbol_id=record["id"], texts={fallback: LocaleTexts(content=content)}
                ),
                now=JETZT,
            )
        target = tmp_path / "export"

        export_to(target, path=eingerichteter_pfad)

        exported = json.loads((target / SYMBOL_DOCUMENT).read_text(encoding="utf-8"))
        changed = symbol_record({SYMBOL_DOCUMENT: exported}, record["id"])
        assert changed["explanation_content"][fallback] == content
        assert changed["explanation"][fallback].startswith("**A summary typed in the console.**")
        # The export of a changed catalog is still a delivery the import accepts.
        read_delivery(target, schemas=SCHEMA_ROOT)
        # The superseded file is untouched by a change of the card: it carries
        # the one-sentence explanation, which the console does not set.
        assert file_hashes(target)[BASE_DOCUMENT] == file_hashes(TAXONOMIE)[BASE_DOCUMENT]


class TestAnImportOverAChangedDatabase:
    """**Counter-probe 4 of order 49, standing**: "Import über eine geänderte
    Datenbank ohne Schalter → abgewiesen".
    """

    def test_without_the_switch_it_is_refused_names_the_symbols_and_writes_nothing(
        self, eingerichteter_pfad: pathlib.Path
    ) -> None:
        held = facts()
        first, second = held.symbol_ids[0], held.symbol_ids[1]
        with verbinde(eingerichteter_pfad, anlegen=False) as datenbank:
            changed_label(datenbank, first)
            changed_label(datenbank, second)
            before = dump(datenbank)

        code, output = run(
            "symbol-catalog-import", "--source", str(TAXONOMIE), path=eingerichteter_pfad
        )

        assert code == EXIT_BEDIENFEHLER
        assert "2 symbol(s) were changed in the console since the last import" in output
        named = ", ".join(sorted([first, second]))
        assert f"would be OVERWRITTEN (the delivery says something else): {named}" in output
        assert "Nothing was written." in output
        assert OVERWRITE_SWITCH in output and "symbol-catalog-export" in output
        with verbinde(eingerichteter_pfad, anlegen=False) as datenbank:
            assert dump(datenbank) == before
            assert sorted(name for name, _ in edited_symbols(datenbank)) == sorted([first, second])

    def test_the_refusal_stands_also_when_the_delivery_would_change_nothing(
        self, eingerichteter_pfad: pathlib.Path, tmp_path: pathlib.Path
    ) -> None:
        """The rule of the decision, taken literally: *any* import over console
        changes needs the switch — and the refusal says that nothing would be
        lost, so that the decision about the switch needs no diff by hand.
        """
        symbol_id = facts().symbol_ids[0]
        with verbinde(eingerichteter_pfad, anlegen=False) as datenbank:
            changed_label(datenbank, symbol_id)
        carried = tmp_path / "carried"
        export_to(carried, path=eingerichteter_pfad)

        with (
            verbinde(eingerichteter_pfad, anlegen=False) as datenbank,
            pytest.raises(ImportRefusedError) as refused,
        ):
            import_catalog(datenbank, carried, schemas=SCHEMA_ROOT)

        assert refused.value.would_change == ()
        assert refused.value.already_delivered == (symbol_id,)
        assert "none would be overwritten" in str(refused.value)
        assert f"already in the delivery as the console left them: {symbol_id}" in str(
            refused.value
        )

    def test_with_the_switch_it_runs_and_says_what_it_overwrote(
        self, eingerichteter_pfad: pathlib.Path
    ) -> None:
        symbol_id = facts().symbol_ids[0]
        with verbinde(eingerichteter_pfad, anlegen=False) as datenbank:
            changed_label(datenbank, symbol_id)

        code, output = run(
            "symbol-catalog-import",
            "--source",
            str(TAXONOMIE),
            OVERWRITE_SWITCH,
            path=eingerichteter_pfad,
        )

        assert code == EXIT_OK, output
        assert f"OVERWRITTEN  : 1 symbol(s) changed in the console: {symbol_id}" in output
        with verbinde(eingerichteter_pfad, anlegen=False) as datenbank:
            assert edited_symbols(datenbank) == []
            stored = read_catalog(datenbank).symbol(symbol_id)
        assert stored == symbol_record(documents(), symbol_id)

    def test_the_way_the_refusal_names_keeps_the_change(
        self, eingerichteter_pfad: pathlib.Path, tmp_path: pathlib.Path
    ) -> None:
        """Export, carry the files into the delivery, import: the console's
        change is in the catalog afterwards, the mark is gone, and the command
        says "confirmed", not "overwritten".
        """
        symbol_id = facts().symbol_ids[0]
        with verbinde(eingerichteter_pfad, anlegen=False) as datenbank:
            new_label = changed_label(datenbank, symbol_id)
        carried = tmp_path / "carried"
        export_to(carried, path=eingerichteter_pfad)

        code, output = run(
            "symbol-catalog-import",
            "--source",
            str(carried),
            "--schemas",
            str(SCHEMA_ROOT),
            OVERWRITE_SWITCH,
            path=eingerichteter_pfad,
        )

        assert code == EXIT_OK, output
        assert "OVERWRITTEN" not in output
        assert "confirmed    : 1 symbol(s) changed in the console stand in the delivery" in output
        with verbinde(eingerichteter_pfad, anlegen=False) as datenbank:
            assert edited_symbols(datenbank) == []
            stored = read_catalog(datenbank).symbol(symbol_id)
        assert stored is not None and stored["label"] == new_label

    def test_a_database_nobody_changed_needs_no_switch(
        self, eingerichteter_pfad: pathlib.Path
    ) -> None:
        """Counter-probe: the refusal hangs on the mark, not on "a second import"."""
        code, output = run(
            "symbol-catalog-import", "--source", str(TAXONOMIE), path=eingerichteter_pfad
        )

        assert code == EXIT_OK, output
        assert "OVERWRITTEN" not in output and "confirmed" not in output


class TestAnExportIsImportedWithTheSchemasOfTheTree:
    """The way that keeps a console change: export, carry the files into the
    delivery, import. An export carries no schemas — the refusal has to say
    where they are, or the way ends at "File not readable".
    """

    def test_without_schemas_the_refusal_names_the_option(
        self, eingerichteter_pfad: pathlib.Path, tmp_path: pathlib.Path
    ) -> None:
        target = tmp_path / "export"
        export_to(target, path=eingerichteter_pfad)
        before = file_hashes(target)

        code, output = run(
            "symbol-catalog-import", "--source", str(target), path=eingerichteter_pfad
        )

        assert code == EXIT_BEDIENFEHLER
        assert f"No schemas at {target / 'schema'}" in output
        assert "--schemas <dir>" in output
        assert file_hashes(target) == before

    def test_a_kept_change_is_confirmed_and_loses_its_mark(
        self, eingerichteter_pfad: pathlib.Path, tmp_path: pathlib.Path
    ) -> None:
        symbol_id = facts().symbol_ids[0]
        with verbinde(eingerichteter_pfad, anlegen=False) as datenbank:
            new_label = changed_label(datenbank, symbol_id)
        target = tmp_path / "export"
        export_to(target, path=eingerichteter_pfad)

        code, output = run(
            "symbol-catalog-import",
            "--source",
            str(target),
            "--schemas",
            str(SCHEMA_ROOT),
            "--overwrite-console-changes",
            path=eingerichteter_pfad,
        )

        assert code == EXIT_OK, output
        confirmed = "confirmed    : 1 symbol(s) changed in the console stand in the delivery"
        assert f"{confirmed} exactly so: {symbol_id}" in output
        assert "OVERWRITTEN" not in output
        with verbinde(eingerichteter_pfad, anlegen=False) as datenbank:
            assert edited_symbols(datenbank) == []
            stored = read_catalog(datenbank).symbol(symbol_id)
        assert stored is not None and stored["label"] == new_label


class TestTheStateReportNamesWhatTheConsoleChanged:
    """`stand` is the look before anything else — and the next import will ask
    about exactly these symbols.
    """

    def test_it_names_the_symbols_and_counts_no_finding(
        self, eingerichteter_pfad: pathlib.Path
    ) -> None:
        first, second = facts().symbol_ids[:2]
        with verbinde(eingerichteter_pfad, anlegen=False) as datenbank:
            changed_label(datenbank, second)
            changed_label(datenbank, first)

        code, output = run("stand", "--strict", path=eingerichteter_pfad)

        named = ", ".join(sorted([first, second]))
        assert f"changed in the console since the last import: 2 symbol(s): {named}" in output
        assert "Symbol catalog       : in order" in output
        assert code == EXIT_OK

    def test_a_database_nobody_changed_has_no_such_line(
        self, eingerichteter_pfad: pathlib.Path
    ) -> None:
        code, output = run("stand", "--strict", path=eingerichteter_pfad)

        assert "changed in the console" not in output
        assert code == EXIT_OK

    def test_a_long_list_is_cut_and_the_count_is_not(
        self, eingerichteter_pfad: pathlib.Path
    ) -> None:
        changed = facts().symbol_ids[: SHOWN_EDITED_SYMBOLS + 3]
        with verbinde(eingerichteter_pfad, anlegen=False) as datenbank:
            for symbol_id in changed:
                changed_label(datenbank, symbol_id)

        _, output = run("stand", path=eingerichteter_pfad)
        line = next(line for line in output.splitlines() if "changed in the console" in line)

        assert f"{len(changed)} symbol(s): " in line
        assert line.endswith(", …")
        assert line.count(",") == SHOWN_EDITED_SYMBOLS


class TestTheExportWritesFilesAndNothingElse:
    def test_no_row_moves(self, eingerichteter_pfad: pathlib.Path, tmp_path: pathlib.Path) -> None:
        """Also not the marks of the console: whether a change reached the
        delivery is known when that delivery is imported, not when it is written.
        """
        symbol_id = facts().symbol_ids[0]
        with verbinde(eingerichteter_pfad, anlegen=False) as datenbank:
            changed_label(datenbank, symbol_id)
            before = dump(datenbank)

        export_to(tmp_path / "export", path=eingerichteter_pfad)

        with verbinde(eingerichteter_pfad, anlegen=False) as datenbank:
            assert dump(datenbank) == before
            assert [name for name, _ in edited_symbols(datenbank)] == [symbol_id]

    def test_a_file_that_stands_there_is_not_replaced_unasked(
        self, eingerichteter_pfad: pathlib.Path, tmp_path: pathlib.Path
    ) -> None:
        """The target may be the symbol tree itself — what stands there is
        somebody's work.
        """
        target = tmp_path / "export"
        target.mkdir()
        (target / SYMBOL_DOCUMENT).write_text("somebody's work", encoding="utf-8")

        code, output = run(
            "symbol-catalog-export", "--target", str(target), path=eingerichteter_pfad
        )

        assert code == EXIT_BEDIENFEHLER
        assert "already holds" in output and "--overwrite" in output
        assert (target / SYMBOL_DOCUMENT).read_text(encoding="utf-8") == "somebody's work"
        assert sorted(path.name for path in target.iterdir()) == [SYMBOL_DOCUMENT]

        export_to(target, path=eingerichteter_pfad, more=("--overwrite",))
        assert file_hashes(target) == file_hashes(TAXONOMIE)

    def test_a_catalog_that_does_not_hold_is_not_exported(
        self, eingerichtete_datenbank: Datenbank, tmp_path: pathlib.Path
    ) -> None:
        """A row changed past the console — an export the import would refuse is
        not "in the format of the symbol tree".
        """
        symbol_id = facts().symbol_ids[0]
        eingerichtete_datenbank.ausfuehren(
            "UPDATE symbols SET label = ? WHERE id = ?", ('{"zz": "no fallback"}', symbol_id)
        )
        target = tmp_path / "export"

        with pytest.raises(Exception, match="does not hold; nothing was exported") as refused:
            export_catalog(eingerichtete_datenbank, target)

        assert f"{symbol_id}.label" in str(refused.value)
        assert not target.exists()

    def test_a_column_that_is_no_json_is_said_in_words_with_the_command_that_restores(
        self, eingerichteter_pfad: pathlib.Path, tmp_path: pathlib.Path
    ) -> None:
        """A row written past the host. Driven before the reader was guarded,
        the export ended in a traceback (`JSONDecodeError`) — the answer that
        looks like a fault of the tool and is a statement about the file.
        """
        with verbinde(eingerichteter_pfad, anlegen=False) as datenbank:
            datenbank.ausfuehren(
                "UPDATE symbol_explanations SET content = '{' WHERE symbol_id = ?",
                (facts().symbol_ids[0],),
            )

        code, output = run(
            "symbol-catalog-export", "--target", str(tmp_path / "export"), path=eingerichteter_pfad
        )

        assert code == EXIT_BEDIENFEHLER
        assert "The stored catalog cannot be read" in output
        assert f"symbol-catalog-import {OVERWRITE_SWITCH}" in output
        assert not (tmp_path / "export").exists()

    def test_a_database_without_a_catalog_says_which_command_brings_it(
        self, datenbankpfad: pathlib.Path, tmp_path: pathlib.Path
    ) -> None:
        run("migrieren", path=datenbankpfad)
        run("konfiguration-anlegen", path=datenbankpfad)

        code, output = run(
            "symbol-catalog-export", "--target", str(tmp_path / "export"), path=datenbankpfad
        )

        assert code == EXIT_BEDIENFEHLER
        assert "python -m tools.datenbank symbol-catalog-import" in output
        assert not (tmp_path / "export").exists()


def test_the_symbol_tree_is_never_a_target_of_these_tests() -> None:
    """The delivery is another agent's tree. Every export above goes into
    `tmp_path`; this holds that the files there are what `tests/catalog_support`
    read at the start — a test that wrote into the tree would move them.
    """
    cached: dict[str, Any] = documents()

    assert len(CATALOG_FILES) == 5
    for name in CATALOG_FILES:
        assert json.loads((TAXONOMIE / name).read_text(encoding="utf-8")) == cached[name], name
