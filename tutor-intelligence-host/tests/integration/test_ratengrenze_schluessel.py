"""Woran die Ratengrenze je Schlüssel wirklich hängt — und wo das steht.

Auftrag 28a §4, Host-Review 28 W-3. `app/main.py` behauptete, der Schlüssel sei
„seit Auftrag 28 der **Nutzer**". `app/core/middleware.py` las unverändert
`?oracleSessionId=`. Beides zugleich war nicht wahr.

**Die getroffene Entscheidung.** Umgehängt wird nicht: Im Client-Realm gibt es
keine Nutzerkennung im Anfragepfad — keine Anmeldung, kein `userId`-Parameter,
bis Stufe P auch keine geplante. Ein vom Aufrufer frei gewählter Schlüssel wäre
schlimmer als keiner, weil er sich je Anfrage neu wählen ließe **und** dabei die
ehrliche globale Grenze verdrängte. Also wird die Aussage wahr gemacht, und der
offene Punkt geht an Auftrag 29.

**Warum das ein Test ist und keine Zusage.** Genau diese Sorte Satz hat sich
zuletzt vom Code gelöst, ohne dass es auffiel — ein Kommentar wird von keinem
`pytest` geprüft. Diese Datei prüft ihn: Wer den Schlüssel eines Tages umhängt,
wird hier rot und muss Kommentar und `README.md` mitnehmen.
"""

from __future__ import annotations

import pathlib

from tests.baum import BAUM

MIDDLEWARE = BAUM / "app" / "core" / "middleware.py"
MAIN = BAUM / "app" / "main.py"
README = BAUM / "README.md"

#: Der Parameter, auf den der Zähler je Schlüssel heute schlüsselt.
SCHLUESSEL_PARAMETER = "oracleSessionId"


def _quelle(datei: pathlib.Path) -> str:
    assert datei.is_file(), f"{datei} gibt es nicht — die Pruefung liefe ueber nichts."
    text = datei.read_text(encoding="utf-8")
    assert len(text) > 500, f"{datei} ist verdaechtig kurz: {len(text)} Zeichen"
    return text


class TestDerCodeSagtWasErTut:
    def test_der_zaehler_je_schluessel_liest_die_oracle_sitzung(self) -> None:
        """Die Tatsache, um die es geht — positiv festgehalten."""
        assert SCHLUESSEL_PARAMETER in _quelle(MIDDLEWARE)

    def test_er_liest_keine_nutzerkennung_aus_der_anfrage(self) -> None:
        """Die Gegenrichtung: Es gibt sie nicht, also darf sie nicht auftauchen.

        Ohne diese Zeile wäre „der Schlüssel ist die Sitzung" nur eine Aussage
        darüber, dass ein Wort vorkommt.
        """
        quelle = _quelle(MIDDLEWARE)

        assert "userId" not in quelle
        assert "user_id" not in quelle


class TestDerKommentarSagtDasselbe:
    """Die eigentliche Auflage: Code, Kommentar und Doku sagen **dasselbe**."""

    def test_der_kommentar_behauptet_nicht_mehr_den_nutzer(self) -> None:
        """Der widerlegte Satz aus Auftrag 28 darf nicht zurückkehren."""
        quelle = _quelle(MAIN)

        assert "Schluessel ist seit Auftrag 28 der **Nutzer**" not in quelle

    def test_der_kommentar_nennt_den_parameter_beim_namen(self) -> None:
        quelle = _quelle(MAIN)

        assert SCHLUESSEL_PARAMETER in quelle

    def test_der_kommentar_nennt_den_offenen_punkt(self) -> None:
        """„Gemeldet" heisst hier: es steht dort, wo der Nächste hinsieht."""
        quelle = _quelle(MAIN)

        assert "Auftrag 29" in quelle


class TestDieBetreiberdokuSagtDasselbe:
    def test_die_readme_nennt_den_schluessel(self) -> None:
        assert SCHLUESSEL_PARAMETER in _quelle(README)

    def test_die_readme_behauptet_keine_nutzergrenze_auf_dem_uploadpfad(self) -> None:
        """`POST /api/exercises` trägt heute **keine** Grenze je Schlüssel.

        Ein Betreiber, der das Gegenteil liest, plant seine Kostenkontrolle auf
        etwas, das nicht greift — und genau dafür gibt es seit Auftrag 28a den
        Kostendeckel über `runs`.
        """
        quelle = _quelle(README)

        assert "rate_limit_user_requests" in quelle
        assert "Kostendeckel" in quelle
