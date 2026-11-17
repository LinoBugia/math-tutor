"""Der Eingang von Modul A: eine Datei, geprüft **vor** dem Providerlauf.

Die Kernaussage dieser Datei ist eine Kostenaussage: Eine Datei, die der Anbieter
ohnehin ablehnen würde, wird hier abgewiesen — bevor Geld ausgegeben ist. Die
Grenzen selbst sind belegt und nicht angenommen (Primärquelle, `datei.py`).

Die zweite Aussage ist eine über Konfigurierbarkeit: **Die Zeile darf nur
verengen.** Ein Betreiber, der 64 MB einträgt und 32 bekäme, wüsste nicht, dass
er sie nicht hat — deshalb ist ein Wert über dem Rahmen ein lauter Fehler und
kein stilles Zurechtstutzen.
"""

from __future__ import annotations

import pathlib
import re
import zlib

import pytest

from app.core.errors import ErrorCode, HostError
from app.oracle.aufgabe.datei import (
    RAHMEN_MAX_BYTES,
    RAHMEN_MAX_SEITEN,
    RAHMEN_MEDIENTYPEN,
    DateiAbgewiesenError,
    Dateigrenzen,
    Quelldatei,
    pruefe_datei,
    zaehle_seiten,
)
from app.storage.datenbank import Datenbank, verbinde
from app.storage.konfiguration import Konfiguration, KonfigurationsError
from tests.conftest import konfiguriere, make_png

#: Grenzen, die in diesen Tests nicht im Weg stehen sollen.
WEITE_GRENZEN = Dateigrenzen(
    medientypen=RAHMEN_MEDIENTYPEN, max_bytes=RAHMEN_MAX_BYTES, max_seiten=RAHMEN_MAX_SEITEN
)


def pdf(seiten: int = 1, *, komprimiert: bool = False, verschluesselt: bool = False) -> bytes:
    """Ein minimales PDF mit einer bestimmten Zahl von Seitenobjekten.

    Kein echtes PDF im Sinne eines Betrachters — aber eines mit genau der
    Struktur, an der `zaehle_seiten()` zaehlt: `/Type /Page` je Seite, wahlweise
    in einem `FlateDecode`-Objektstrom.
    """
    koerper = b"".join(
        f"{nummer} 0 obj\n<< /Type /Page /Parent 1 0 R >>\nendobj\n".encode()
        for nummer in range(2, 2 + seiten)
    )
    kopf = b"%PDF-1.7\n"
    if verschluesselt:
        kopf += b"<< /Encrypt 9 0 R >>\n"
    if komprimiert:
        gepackt = zlib.compress(koerper)
        return kopf + b"7 0 obj\n<< /Type /ObjStm >>\nstream\n" + gepackt + b"\nendstream\n"
    return kopf + koerper


class TestDerRahmenIstBelegt:
    """Die Zahlen stammen aus der Primaerquelle, nicht aus einer Annahme."""

    def test_die_anfragegroesse_ist_32_mb(self) -> None:
        assert RAHMEN_MAX_BYTES == 32 * 1024 * 1024

    def test_die_seitenzahl_ist_hundert(self) -> None:
        """100 und nicht 600: Das 1M-Kontextfenster fordert dieser Host nicht an."""
        assert RAHMEN_MAX_SEITEN == 100

    def test_der_rahmen_kennt_pdf_und_drei_bildformate(self) -> None:
        assert {
            "application/pdf",
            "image/jpeg",
            "image/png",
            "image/webp",
        } == RAHMEN_MEDIENTYPEN


class TestDieZeileDarfNurVerengen:
    def test_die_vorgaben_liegen_im_rahmen(self, konfigurierte_datenbank: Datenbank) -> None:
        grenzen = Dateigrenzen.aus_konfiguration(Konfiguration(konfigurierte_datenbank))

        assert grenzen.medientypen <= RAHMEN_MEDIENTYPEN
        assert grenzen.max_bytes <= RAHMEN_MAX_BYTES
        assert grenzen.max_seiten <= RAHMEN_MAX_SEITEN

    def test_eine_verengung_wird_uebernommen(self, eingerichteter_pfad: pathlib.Path) -> None:
        konfiguriere(
            eingerichteter_pfad,
            upload__max_file_bytes=1024,
            upload__max_pdf_pages=3,
            upload__media_types="image/png",
        )

        with verbinde(eingerichteter_pfad, anlegen=False) as datenbank:
            grenzen = Dateigrenzen.aus_konfiguration(Konfiguration(datenbank))

        assert grenzen.max_bytes == 1024
        assert grenzen.max_seiten == 3
        assert grenzen.medientypen == {"image/png"}

    def test_ein_wert_ueber_dem_rahmen_wird_laut_abgewiesen(
        self, eingerichteter_pfad: pathlib.Path
    ) -> None:
        """Nicht zurechtgestutzt: Ein stiller Ersatzwert waere Grundsatz K verletzt.

        Geprueft beim **Lesen** und nicht beim Schreiben — so ist es in
        `app/storage/konfiguration.py` gebaut, und aus gutem Grund: Eine Zeile
        aendert sich auch dann, wenn niemand durch den Code schreibt (ein
        SQLite-Werkzeug tut es auch).
        """
        konfiguriere(eingerichteter_pfad, upload__max_file_bytes=RAHMEN_MAX_BYTES + 1)

        with (
            verbinde(eingerichteter_pfad, anlegen=False) as datenbank,
            pytest.raises(KonfigurationsError, match=re.escape("upload.max_file_bytes")),
        ):
            Dateigrenzen.aus_konfiguration(Konfiguration(datenbank))

    def test_eine_seitenzahl_ueber_dem_rahmen_wird_abgewiesen(
        self, eingerichteter_pfad: pathlib.Path
    ) -> None:
        konfiguriere(eingerichteter_pfad, upload__max_pdf_pages=RAHMEN_MAX_SEITEN + 1)

        with (
            verbinde(eingerichteter_pfad, anlegen=False) as datenbank,
            pytest.raises(KonfigurationsError, match=re.escape("upload.max_pdf_pages")),
        ):
            Dateigrenzen.aus_konfiguration(Konfiguration(datenbank))

    def test_ein_medientyp_ausserhalb_des_rahmens_wird_abgewiesen(
        self, eingerichteter_pfad: pathlib.Path
    ) -> None:
        """Eine Teilmenge ist weder Intervall noch Aufzaehlung — die Pruefung
        sitzt deshalb beim Leser, nicht an der Zeile.
        """
        konfiguriere(eingerichteter_pfad, upload__media_types="image/png,image/gif")

        with (
            verbinde(eingerichteter_pfad, anlegen=False) as datenbank,
            pytest.raises(HostError) as fehler,
        ):
            Dateigrenzen.aus_konfiguration(Konfiguration(datenbank))

        assert fehler.value.code is ErrorCode.SERVICE_NOT_READY
        details = fehler.value.details or {}
        assert details["reason"] == "upload_medientyp_ausserhalb_des_rahmens"


class TestWasVorDemLaufAbgewiesenWird:
    def test_eine_leere_datei(self) -> None:
        with pytest.raises(DateiAbgewiesenError) as fehler:
            pruefe_datei(Quelldatei("x.png", "image/png", b""), WEITE_GRENZEN)

        assert fehler.value.reason == "datei_leer"

    def test_ein_nicht_zugelassener_medientyp(self) -> None:
        with pytest.raises(DateiAbgewiesenError) as fehler:
            pruefe_datei(Quelldatei("x.gif", "image/gif", b"GIF89a"), WEITE_GRENZEN)

        assert fehler.value.reason == "medientyp_nicht_zugelassen"

    def test_ein_fehlender_medientyp(self) -> None:
        """Kein Raten: Der leere String steht in keiner Allowlist."""
        with pytest.raises(DateiAbgewiesenError) as fehler:
            pruefe_datei(Quelldatei("x", "", make_png(8, 4)), WEITE_GRENZEN)

        assert fehler.value.reason == "medientyp_nicht_zugelassen"

    def test_eine_zu_grosse_datei(self) -> None:
        eng = Dateigrenzen(
            medientypen=RAHMEN_MEDIENTYPEN, max_bytes=16, max_seiten=RAHMEN_MAX_SEITEN
        )

        with pytest.raises(DateiAbgewiesenError) as fehler:
            pruefe_datei(Quelldatei("x.png", "image/png", make_png(8, 4)), eng)

        assert fehler.value.reason == "datei_zu_gross"

    def test_ein_inhalt_der_nicht_zum_medientyp_passt(self) -> None:
        """Ein PDF unter `image/png` waere sonst ein 400 des Anbieters."""
        with pytest.raises(DateiAbgewiesenError) as fehler:
            pruefe_datei(Quelldatei("x.png", "image/png", pdf()), WEITE_GRENZEN)

        assert fehler.value.reason == "inhalt_passt_nicht_zum_medientyp"

    def test_ein_verschluesseltes_pdf(self) -> None:
        """Die Primaerquelle verlangt „Standard PDF (no passwords/encryption)"."""
        with pytest.raises(DateiAbgewiesenError) as fehler:
            pruefe_datei(
                Quelldatei("x.pdf", "application/pdf", pdf(verschluesselt=True)),
                WEITE_GRENZEN,
            )

        assert fehler.value.reason == "pdf_verschluesselt"

    def test_ein_pdf_mit_zu_vielen_seiten(self) -> None:
        eng = Dateigrenzen(
            medientypen=RAHMEN_MEDIENTYPEN, max_bytes=RAHMEN_MAX_BYTES, max_seiten=2
        )

        with pytest.raises(DateiAbgewiesenError) as fehler:
            pruefe_datei(Quelldatei("x.pdf", "application/pdf", pdf(seiten=5)), eng)

        assert fehler.value.reason == "pdf_zu_viele_seiten"

    def test_ein_pdf_ohne_bestimmbare_seitenzahl(self) -> None:
        """Abgewiesen statt durchgelassen — sonst gaelte die Grenze genau dort
        nicht, wo sie gebraucht wird.
        """
        with pytest.raises(DateiAbgewiesenError) as fehler:
            pruefe_datei(
                Quelldatei("x.pdf", "application/pdf", b"%PDF-1.7\nkeine Seiten"),
                WEITE_GRENZEN,
            )

        assert fehler.value.reason == "pdf_seitenzahl_unbestimmbar"

    def test_jede_ablehnung_ist_ein_validierungsfehler_ohne_dateiname(self) -> None:
        """Der Name kommt von aussen und gehoert nicht in eine Fehlermeldung."""
        with pytest.raises(DateiAbgewiesenError) as fehler:
            pruefe_datei(Quelldatei("GEHEIM.gif", "image/gif", b"GIF"), WEITE_GRENZEN)

        assert fehler.value.code is ErrorCode.VALIDATION_FAILED
        assert "GEHEIM" not in str(fehler.value.details)


class TestWasDurchgeht:
    def test_ein_png(self) -> None:
        assert pruefe_datei(Quelldatei("x.png", "image/png", make_png(8, 4)), WEITE_GRENZEN) is None

    def test_ein_pdf_mit_seiten_im_rahmen(self) -> None:
        seiten = pruefe_datei(
            Quelldatei("x.pdf", "application/pdf", pdf(seiten=3)), WEITE_GRENZEN
        )

        assert seiten == 3


class TestDieSeitenzaehlung:
    def test_unkomprimierte_seitenobjekte_werden_gezaehlt(self) -> None:
        assert zaehle_seiten(pdf(seiten=7)) == 7

    def test_ein_flate_objektstrom_wird_mitgelesen(self) -> None:
        """PDF 1.5+: Seitenobjekte duerfen in einem komprimierten Strom liegen.

        Ohne diesen Weg saehe die Zaehlung bei jedem modernen PDF null — und
        „null Seiten" gibt es nicht, also waere jede solche Datei abgewiesen.
        """
        assert zaehle_seiten(pdf(seiten=4, komprimiert=True)) == 4

    def test_der_seitenbaumknoten_zaehlt_nicht_mit(self) -> None:
        """`/Type /Pages` ist der Knoten, nicht eine Seite."""
        roh = b"%PDF-1.7\n1 0 obj\n<< /Type /Pages /Count 2 >>\nendobj\n" + pdf(seiten=2)[9:]

        assert zaehle_seiten(roh) == 2

    def test_ohne_seitenobjekt_ist_die_antwort_none(self) -> None:
        """Null heisst „unbestimmbar", nicht „null Seiten" — die Auskunft ist eine
        andere, und der Aufrufer behandelt sie anders.
        """
        assert zaehle_seiten(b"%PDF-1.7\nnichts hier") is None
