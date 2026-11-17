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

    def test_es_gibt_genau_zwei_bildfreie_pakete(self) -> None:
        """Modul B und Modul C. Als Gleichheit, damit ein Wegfall auffaellt."""
        assert len(BILDFREIE_PAKETE) == 2

    def test_es_gibt_genau_zwei_bildfreie_blockbauer(self) -> None:
        """Einer je bildfreiem Paket — die Zahlen gehoeren zusammen."""
        assert len(BILDFREIE_BLOCKBAUER) == 2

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


# --- Die Modulgrenze zwischen A und B (Auftrag 21 §5) ---------------------------
#
# Zwei Zusagen, die den Split überhaupt lohnend machen:
#
# **A importiert B nicht, B importiert A nicht.** Sie sprechen ausschließlich
# über die `subexercise_id` in der Datenbank. Wäre eine der beiden Richtungen
# erlaubt, wäre „ersetzbar" eine Absichtserklärung.
#
# **Seit Auftrag 30 kommt Modul C dazu, mit einer gerichteten Ausnahme.** C kennt
# A nicht, und B kennt C nicht. C kennt von B genau eines: die **Form** einer
# Lösung — beide schreiben in dieselbe Zeile, und zwei Formen für eine Spalte
# hießen, dass jeder spätere Leser nach `origin` verzweigen müsste
# (`app/oracle/rueckfrage/modellausgabe.py`).
#
# **Modul B und Modul C kennen kein Bild.** Kein Import, kein Feld, kein Pfad,
# über den ein `CanvasImage` hineingelangt. Das ist die Eigenschaft, die B billig
# und ohne Vision wiederholbar macht, und bei C die aus Redesign §6 — sie muss
# geprüft sein, nicht zugesagt.
#
# Die Gegenprobe steht in `tests/oracle/test_modulgrenze_gegenprobe.py`: Dort
# ist belegt, welche Manipulation welchen dieser Tests rot macht.

#: Die Pakete der zwei Fachmodule, die **kein Bild** kennen duerfen.
#:
#: Als Konstante mit Schranke und nicht als Literal in der Parametrisierung
#: (Auftrag 30a §9, Host-Review 30 B-8). Der Unterschied ist nicht Stil: Ein
#: gestrichenes Element ist dort ein Fall weniger und **kein Laut** — der Review
#: hat `"oracle/rueckfrage"` entfernt und bekam 0 rot bei 1330 passed. Modul C
#: waere ab da ungeprueft gewesen, und niemand haette es gemerkt.
#:
#: Modul A fehlt hier mit Absicht: Es **bekommt** das Bild, es ist die
#: hochgeladene Datei selbst.
BILDFREIE_PAKETE = ("oracle/solver", "oracle/rueckfrage")

#: Die Blockbauer der zwei Fachmodule, die kein Bild kennen duerfen.
#:
#: Sie liegen in `user_content.py` und damit **ausserhalb** der Pakete darueber;
#: die Namenspruefung ueber `BILDFREIE_PAKETE` erreicht sie nicht. Zwei Mengen,
#: weil es zwei verschiedene Fundorte sind — und dieselbe Schranke aus demselben
#: Grund.
BILDFREIE_BLOCKBAUER = ("build_solver_blocks", "build_rueckfrage_blocks")

#: Namen, die in Modul B nirgends vorkommen dürfen.
#:
#: Nicht nur `CanvasImage`: Auch der Eingabevertrag, der es als Pflichtfeld
#: trägt, der Bildblock des Providerports und der Blockbauer von Modul A wären
#: jeweils ein Weg, auf dem ein Bild hineinkäme.
BILDNAMEN = frozenset(
    {
        "CanvasImage",
        "ImageBlock",
        "OracleInput",
        "build_exercise_blocks",
        "canvas_image",
        "canvasImage",
        "data_base64",
        "dataBase64",
        "media_type",
        "decoded_size_bytes",
    }
)


def modulnamen(datei: pathlib.Path) -> set[str]:
    """Alle Bezeichner, Attribute und Zeichenketten einer Datei.

    Bewusst breiter als die Importliste: Ein Feldname taucht als Attribut auf,
    ein Wire-Name als Zeichenkette. Eine reine Importprüfung übersähe beides.
    """
    baum = ast.parse(datei.read_text(encoding="utf-8"), filename=str(datei))
    namen: set[str] = set()
    for knoten in ast.walk(baum):
        if isinstance(knoten, ast.Name):
            namen.add(knoten.id)
        elif isinstance(knoten, ast.Attribute):
            namen.add(knoten.attr)
        elif isinstance(knoten, ast.arg | ast.keyword) and knoten.arg:
            namen.add(knoten.arg)
        elif isinstance(knoten, ast.Constant) and isinstance(knoten.value, str):
            namen.add(knoten.value)
        elif isinstance(knoten, ast.alias):
            namen.add(knoten.asname or knoten.name.rsplit(".", 1)[-1])
    return namen


def test_modul_a_importiert_modul_b_nicht() -> None:
    """Seit Auftrag 28 heisst Modul A `aufgabe/` statt `exercise/`."""
    dateien = dateien_in("oracle/aufgabe")
    assert dateien, "Ohne Dateien waere diese Abwesenheitspruefung stumm."

    for datei in dateien:
        treffer = {
            name for name in importierte_module(datei) if name.startswith("app.oracle.solver")
        }
        assert not treffer, f"{datei.relative_to(WURZEL)} importiert {treffer}"


def test_modul_b_importiert_modul_a_nicht() -> None:
    dateien = dateien_in("oracle/solver")
    assert dateien, "Ohne Dateien waere diese Abwesenheitspruefung stumm."

    for datei in dateien:
        treffer = {
            name for name in importierte_module(datei) if name.startswith("app.oracle.aufgabe")
        }
        assert not treffer, f"{datei.relative_to(WURZEL)} importiert {treffer}"


def test_modul_c_importiert_modul_a_nicht() -> None:
    """Seit Auftrag 30 gibt es Modul C als Paket — und es kennt A so wenig wie B.

    Von Modul **B** kennt es genau eines: die Form einer Loesung
    (`app/oracle/rueckfrage/modellausgabe.py` erklaert, warum). Das ist eine
    gerichtete Abhaengigkeit C → B und ausdruecklich keine gegenseitige; die
    Gegenrichtung prueft `test_modul_b_importiert_modul_c_nicht`.
    """
    dateien = dateien_in("oracle/rueckfrage")
    assert dateien, "Ohne Dateien waere diese Abwesenheitspruefung stumm."

    for datei in dateien:
        treffer = {
            name for name in importierte_module(datei) if name.startswith("app.oracle.aufgabe")
        }
        assert not treffer, f"{datei.relative_to(WURZEL)} importiert {treffer}"


def test_modul_b_importiert_modul_c_nicht() -> None:
    """Die Abhaengigkeit laeuft C → B und nicht zurueck.

    Ohne diese Zeile waere „Modul B ist austauschbar" wieder eine Absicht: Ein
    Solver, der die Rueckfrage kennte, liesse sich nicht mehr ersetzen, ohne
    beide anzufassen.
    """
    for datei in dateien_in("oracle/solver"):
        treffer = {
            name
            for name in importierte_module(datei)
            if name.startswith("app.oracle.rueckfrage")
        }
        assert not treffer, f"{datei.relative_to(WURZEL)} importiert {treffer}"


@pytest.mark.parametrize("paket", BILDFREIE_PAKETE)
def test_weder_modul_b_noch_modul_c_nennen_ein_bild(paket: str) -> None:
    """Weder als Import noch als Feld, Attribut oder Zeichenkette.

    **Seit Auftrag 30 gilt es fuer beide.** Modul C hatte bis dahin ein
    optionales Canvasbild; Redesign §6 nimmt es ihm — sein Kontext ist
    `solution_md` + `subexercise_md` + Frage, optional Canvas-**Markdown**. Damit
    nimmt von den drei Fachmodulen nur noch A ein Bild entgegen, und dort ist es
    die hochgeladene Datei selbst.
    """
    dateien = dateien_in(paket)
    assert dateien, "Ohne Dateien waere diese Abwesenheitspruefung stumm."

    for datei in dateien:
        treffer = modulnamen(datei) & BILDNAMEN
        assert not treffer, f"{datei.relative_to(WURZEL)} nennt {treffer}"


@pytest.mark.parametrize("bauer", BILDFREIE_BLOCKBAUER)
def test_der_blockbauer_von_modul_b_und_c_erzeugt_kein_bild(bauer: str) -> None:
    """Der eine Pfad, über den ein Bild nach B oder C käme — und er ist zu.

    Beide Blockbauer liegen in `user_content.py`, also **nicht** in ihrem Paket;
    die Namensprüfung oben erreicht sie nicht. Geprüft wird deshalb ihre
    Funktionsdefinition einzeln: keine Bildnamen im Rumpf, keiner in der
    Signatur.

    **`build_rueckfrage_blocks` kam mit Auftrag 30 dazu.** Seine Vorgängerin
    `build_reconsult_blocks` hängte auf `needsCanvasVision` hin einen Bildblock
    vorn an — sie war der letzte Erzeuger eines solchen Blocks außerhalb von
    Modul A.
    """
    baum = ast.parse((WURZEL / "oracle" / "user_content.py").read_text(encoding="utf-8"))
    funktionen = {
        knoten.name: knoten
        for knoten in ast.walk(baum)
        if isinstance(knoten, ast.FunctionDef)
    }
    assert bauer in funktionen

    funktion = funktionen[bauer]
    # Der Docstring benennt die Invariante ausdrücklich — geprüft wird der Code.
    rumpf = [knoten for knoten in funktion.body if not _ist_docstring(knoten)]
    quelle = ast.unparse(funktion.args) + "\n" + "\n".join(ast.unparse(k) for k in rumpf)

    assert rumpf, "Die Funktion hat keinen Rumpf mehr."
    for verboten in ("ImageBlock", "CanvasImage", "OracleInput", "data_base64"):
        assert verboten not in quelle, f"{bauer} nennt {verboten}"


def _ist_docstring(knoten: ast.stmt) -> bool:
    return isinstance(knoten, ast.Expr) and isinstance(knoten.value, ast.Constant)


def test_die_eingabe_von_modul_b_ist_genau_ein_text() -> None:
    """Strukturell: Ueber die Eingabe von Modul B kaeme kein Bild herein.

    Bis Auftrag 29 stand hier die Feldmenge von `OracleSolveRequest` — einer
    Anfrage im Client-Realm. Es gibt sie nicht mehr: Modul B wird nicht
    angefragt, es wird **gefragt**, und die ganze Eingabe seines Laufs ist der
    Text der Teilaufgabe.

    Geprueft wird deshalb die Signatur des Laufs selbst. Sie ist die engste
    Form dieser Zusicherung, die es geben kann: Ein Parameter mehr faellt hier
    auf, gleich wie er heisst.
    """
    import inspect

    from app.oracle.solver import LoesungsModul

    unterschrift = inspect.signature(LoesungsModul.loese_text)
    parameter = {
        name: eintrag.annotation
        for name, eintrag in unterschrift.parameters.items()
        if name != "self"
    }

    assert set(parameter) == {"subexercise_md", "user_id", "subexercise_id"}
    assert parameter["subexercise_md"] == "str"
    # Die beiden anderen sind dienstseitige Kennungen fuer Deckel und
    # Transkript, keine Inhalte — und ohne Vorgabewert waeren sie Pflicht.
    assert unterschrift.parameters["user_id"].default is None
    assert unterschrift.parameters["subexercise_id"].default is None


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
