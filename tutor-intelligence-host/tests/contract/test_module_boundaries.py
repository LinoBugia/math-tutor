"""Die Grenzen, von denen die Trennung der beiden Systeme abhängt.

Bis Auftrag 18 stand hier die Regel „`app/ocr` und `app/oracle` importieren
einander nicht". Sie ist gegenstandslos geworden: OCR liegt seit der Trennung im
Schwesterbaum `ocr-translator-service/` und ist aus diesem Host vollständig
verschwunden.

**An ihre Stelle tritt die stärkere Invariante:** Der Host enthält *kein* OCR —
kein Modul `app.ocr`, keinen OCR-Vertrag, keinen OCR-Import, kein
OCR-Settingfeld, keine OCR-Route. Das ist ab jetzt der Schutz der Trennung. Sie
ist nicht als Zusage formuliert, sondern als Test: käme OCR über einen Import,
eine Datei oder eine Umgebungsvariable zurück in diesen Baum, fiele das beim
nächsten `pytest` auf und nicht erst im Betrieb.

Die übrigen Regeln gelten unverändert weiter: Der gesperrte Kern hängt an keinem
Fachmodul, das Fachmodul benutzt nur gemeinsame Bausteine, `app/main.py` ist der
Kompositionspunkt, und kein Client- oder Provider-SDK wird importiert.
"""

from __future__ import annotations

import ast
import pathlib

import pytest

from tests.baum import BAUM, python_dateien

WURZEL = BAUM / "app"

#: Was gemeinsam benutzt werden darf. Alles andere ist Fachlogik.
GEMEINSAM = {"app.core", "app.contracts", "app.storage"}

#: Kennung des OCR-Vertrags. Sie darf im Hostcode nirgends mehr stehen.
OCR_VERTRAG = "ai-math-tutor-ocr@v1"

#: Präfix der OCR-Umgebungsvariablen. Er darf in keiner Hostvorlage mehr stehen.
OCR_ENV_PRAEFIX = "TIH_OCR_"

#: Ordner mit ausführbarem Hostcode. `tests/oracle/**` steht bewusst nicht hier:
#: der eingefrorene Eingabevertrag `ai-math-tutor-oracle-input@v1` kennt
#: `kind = ocr_text | ocr_math` und `source = ocr`, und diese Felder bleiben
#: unverändert bestehen — sie sind Vokabular des Oracle-Vertrags, kein OCR-Modul.
CODEBEREICHE = ("app", "tools")


def importierte_module(datei: pathlib.Path) -> set[str]:
    """Liest die Importe einer Datei, ohne sie auszuführen."""
    baum = ast.parse(datei.read_text(encoding="utf-8"), filename=str(datei))
    namen: set[str] = set()
    for knoten in ast.walk(baum):
        if isinstance(knoten, ast.Import):
            namen.update(alias.name for alias in knoten.names)
        elif isinstance(knoten, ast.ImportFrom) and knoten.module and knoten.level == 0:
            namen.add(knoten.module)
    return namen


def dateien_in(paket: str) -> list[pathlib.Path]:
    """Alle Python-Dateien eines Pakets unterhalb von `app/`.

    Der Ordner **muss** existieren und Dateien enthalten. Ohne diese Zusicherung
    liefe jede Abwesenheitsprüfung über eine leere Liste und wäre grün, ohne
    irgendetwas geprüft zu haben — genau der Fehler, den die Gegenprobe zu
    Auftrag 21 an dieser Datei aufgedeckt hat.

    Seit Auftrag 22a liegt diese Zusicherung nicht mehr hier, sondern in
    `tests/baum.py` — dieselbe Prüfung für alle Sammelstellen des Hosts, mit
    einer Untergrenze statt nur „nicht leer".
    """
    return python_dateien(f"app/{paket}")


def hostcode() -> list[pathlib.Path]:
    """Alle ausführbaren Python-Dateien des Hosts."""
    return python_dateien(*CODEBEREICHE)


class TestDieGrundmengeTraegt:
    """`CODEBEREICHE` geleert liess `hostcode()` null Dateien liefern.

    Die Suite meldete danach **dieselbe Zahl wie vorher**, und die
    OCR-Trennungsinvariante aus Auftrag 18 lief ueber nichts (Host-Review 28,
    W-1b). Zwei Zeilen schliessen das: die Schranke hier und der Abbruch in
    `python_dateien()` ohne Bereich.
    """

    def test_es_gibt_genau_zwei_codebereiche(self) -> None:
        assert len(CODEBEREICHE) == 2

    def test_es_gibt_ueberhaupt_hostcode(self) -> None:
        assert len(hostcode()) >= 30


# --- Die Trennungsinvariante: der Host enthält kein OCR --------------------------


def test_es_gibt_kein_ocr_modul_im_host() -> None:
    """Kein `app/ocr`, keine OCR-Datei irgendwo im Hostcode.

    Der Übersetzerdienst ist ein eigener Baum mit eigenem Lebenszyklus. Käme auch
    nur eine Datei zurück, wäre die gemeinsame Verpackung wieder da — und mit ihr
    der Serialisierungszwang, den die Trennung gerade beseitigt hat.
    """
    assert not (WURZEL / "ocr").exists(), "app/ocr ist zurueckgekehrt"

    verdaechtig = [
        datei.relative_to(BAUM)
        for datei in hostcode()
        if datei.name.startswith("ocr_") or datei.name == "ocr.py" or "ocr" in datei.parent.name
    ]
    assert not verdaechtig, f"OCR-Dateien im Host: {verdaechtig}"


def test_kein_ocr_vertrag_im_host() -> None:
    """Weder die Vertragsdatei noch die Vertragskennung."""
    assert not (WURZEL / "contracts" / "ocr_v1.py").exists()

    treffer = [
        datei.relative_to(BAUM)
        for datei in hostcode()
        if OCR_VERTRAG in datei.read_text(encoding="utf-8")
    ]
    assert not treffer, f"{OCR_VERTRAG} steht wieder im Host: {treffer}"


def test_kein_ocr_import_im_host() -> None:
    """Kein Modul des Hosts importiert etwas aus einem OCR-Paket."""
    for datei in hostcode():
        treffer = {
            name
            for name in importierte_module(datei)
            if name.startswith(("app.ocr", "app.contracts.ocr", "ocr"))
        }
        assert not treffer, f"{datei.relative_to(BAUM)} importiert {treffer}"


def test_kein_ocr_settingfeld_im_host() -> None:
    """Die Settings kennen keinen OCR-Namespace mehr — auch nicht als Klasse."""
    from app.core import config
    from app.core.config import Settings

    assert "ocr" not in Settings.model_fields
    assert not [name for name in dir(config) if name.lower().startswith("ocr")]


def test_keine_ocr_variable_in_der_vorlage() -> None:
    """`.env.example` beschreibt den Betrieb — eine OCR-Variable wäre eine Lüge."""
    vorlage = (BAUM / ".env.example").read_text(encoding="utf-8")

    assert OCR_ENV_PRAEFIX not in vorlage


def alle_routenpfade(app: object) -> set[str]:
    """Sammelt **alle** Pfade, auch die eingebundener Router.

    FastAPI hält einen eingebundenen Router als eigenes Objekt; seine
    Blattrouten stehen nicht flach in `app.routes`. Ein Test, der nur die
    oberste Ebene liest, fände deshalb nie eine Route — und wäre als
    Abwesenheitsnachweis wertlos.
    """
    gefunden: set[str] = set()
    offen = list(getattr(app, "routes", []))
    gesehen: set[int] = set()
    while offen:
        eintrag = offen.pop()
        if id(eintrag) in gesehen:
            continue
        gesehen.add(id(eintrag))
        pfad = getattr(eintrag, "path", None)
        if isinstance(pfad, str):
            gefunden.add(pfad)
        # `routes` bei einem gewöhnlichen Router, `original_router` bei einem
        # eingebundenen: FastAPI hängt den Router selbst als Objekt ein.
        offen.extend(getattr(eintrag, "routes", []) or [])
        original = getattr(eintrag, "original_router", None)
        if original is not None:
            offen.append(original)
    return gefunden


def _app(pfad: pathlib.Path):  # type: ignore[no-untyped-def]
    """Die gebaute App — seit Auftrag 28 nur noch mit Datenbank."""
    from app.core.config import Settings
    from app.main import create_app

    return create_app(
        Settings(
            environment="test",
            db_path=str(pfad),
            cors_allow_origins=["http://localhost:5173"],
        )
    )


def test_die_routensammlung_findet_eingebundene_router(
    eingerichteter_pfad: pathlib.Path,
) -> None:
    """Gegenprobe zum Abwesenheitsnachweis: Der Sammler findet ueberhaupt etwas.

    Ohne sie wäre `test_keine_ocr_route_im_host` ein Test, der auch dann grün
    bliebe, wenn er gar nichts prüft.
    """
    assert "/api/exercises" in alle_routenpfade(_app(eingerichteter_pfad))


def test_keine_ocr_route_im_host(eingerichteter_pfad: pathlib.Path) -> None:
    """Die Routenliste der gebauten App enthält keinen OCR-Pfad."""
    pfade = alle_routenpfade(_app(eingerichteter_pfad))

    assert not [pfad for pfad in pfade if "ocr" in pfad.lower()]


def test_die_readiness_meldet_kein_ocr_modul() -> None:
    """Ein `modules.ocr` in der Antwort würde ein Modul behaupten, das es nicht gibt."""
    from app.core.health import ReadyResponse

    assert "ocr" not in ReadyResponse.model_fields
    assert set(ReadyResponse.model_fields) == {
        "status",
        "version",
        "environment",
        "modules",
        # Seit Auftrag 22: ob der Agent-Realm gesichert ist — nie womit.
        "agent_realm",
        # Seit Auftrag 25a: aus welchem Zweig eine Antwort kaeme — `replay`
        # (offline, $0) oder `anthropic` (bezahlt). Ein Aufzaehlungswert wie
        # `agent_realm`, damit dort kein Schluessel stehen *kann*.
        "oracle_branch",
        # Since order 43: whether the admin realm is `off`, `configured` or
        # `generated` — an enumeration like the two above, never a value.
        "admin_realm",
        # Since order 43: who this process is — `instance.id` and
        # `instance.label`, the same object every log line carries.
        "instance",
        "reasons",
    }


# --- Die unveränderten Grenzen ---------------------------------------------------


@pytest.mark.parametrize("paket", ["core", "contracts", "storage"])
def test_gemeinsame_teile_haengen_nicht_an_den_fachmodulen(paket: str) -> None:
    """Sonst könnte ein Fachmodul den gesperrten Kern zum Mitziehen zwingen.

    Der Kern muss ohne jedes Fachmodul vollständig sein — sonst könnte eine
    Modulanforderung ihn nach dem Einfrieren wieder aufreißen.
    """
    for datei in dateien_in(paket):
        treffer = {
            name
            for name in importierte_module(datei)
            if name.startswith(("app.ocr", "app.oracle"))
        }
        assert not treffer, f"{datei.relative_to(WURZEL)} importiert {treffer}"


def test_das_fachmodul_benutzt_nur_gemeinsame_bausteine() -> None:
    for datei in dateien_in("oracle"):
        for name in importierte_module(datei):
            if not name.startswith("app."):
                continue
            assert any(name.startswith(erlaubt) for erlaubt in GEMEINSAM | {"app.oracle"}), (
                f"{datei.relative_to(WURZEL)} importiert {name}"
            )


def test_nur_die_app_factory_kennt_das_fachmodul() -> None:
    """`app/main.py` ist der einzige Ort, an dem der Kern das Oracle sieht."""
    importe = importierte_module(WURZEL / "main.py")

    assert any(name.startswith("app.oracle") for name in importe)
    assert not any(name.startswith("app.ocr") for name in importe)


def test_kein_client_oder_provider_sdk_im_host() -> None:
    """TASK.md §3: keine Excalidraw-, React- oder ElevenLabs-Abhängigkeit.

    Und weiterhin kein LLM-SDK und keine OCR-Engine — die kommen mit eigener
    Begründung durch ein Gate, nicht nebenbei.
    """
    verboten = (
        "elevenlabs",
        "anthropic",
        "openai",
        "paddleocr",
        "mathpix",
        "pix2text",
        "cv2",
        "torch",
    )
    for datei in python_dateien("app"):
        for name in importierte_module(datei):
            wurzelname = name.split(".")[0].lower()
            assert wurzelname not in verboten, f"{datei.name} importiert {name}"


# --- Ein Bild entsteht nur bei Modul A -------------------------------------------------
#
# Until the cut of modules B and C this section held the borders between the
# three modules — A and B do not import each other, C knows neither A nor B
# beyond the form of a solution, and B and C know no image. Modules B and C are
# gone (git tag `archive/oracle-modules-b-c`), and with them those borders; that
# nothing imports them any more is held by
# `tests/contract/test_modules_b_and_c_are_gone.py`. What stays is the rule
# about images: only module A builds an image block.


def test_nur_modul_a_baut_einen_bildblock() -> None:
    """Ein `ImageBlock` entsteht an genau **einer** Stelle, und sie gehoert Modul A.

    Bis Auftrag 30 waren es zwei: Modul C durfte auf ausdrueckliche Anforderung
    des Tutors (`needsCanvasVision`) ein Canvasbild mitschicken. Redesign §6
    nimmt es ihm. Die Zusicherung ist damit schaerfer geworden — sie sagt nicht
    mehr „hoechstens diese zwei", sondern „genau diese eine".
    """
    stellen: set[str] = set()
    for datei in python_dateien("app/oracle"):
        baum = ast.parse(datei.read_text(encoding="utf-8"), filename=str(datei))
        for knoten in ast.walk(baum):
            ist_bildblock = (
                isinstance(knoten, ast.Call)
                and isinstance(knoten.func, ast.Name)
                and knoten.func.id == "ImageBlock"
            )
            if ist_bildblock:
                stellen.add(str(datei.relative_to(WURZEL)))

    assert stellen == {"oracle/user_content.py"}
