"""Der Eingang von Modul A: **eine Datei**, geprueft, bevor sie Geld kostet.

## Der aeussere Rahmen steht im Code, die Verengung in der Tabelle

Grundsatz K verlangt, dass sich Grenzen ohne Codeaenderung verstellen lassen.
Er verlangt nicht, dass sich die Grenzen einer **fremden Plattform** verstellen
lassen — die sind Tatsachen und keine Meinungen. Deshalb zwei Ebenen:

* `RAHMEN` hier im Code: Was die Messages API kann. Nachgeprueft an der
  Primaerquelle am 2026-09-06
  (`https://platform.claude.com/docs/en/build-with-claude/pdf-support`):
  32 MB Anfragegroesse, 100 Seiten unterhalb des 1M-Kontextfensters,
  Standard-PDF ohne Passwort, alle aktiven Modelle.
* `Dateigrenzen.aus_konfiguration()`: Was **dieser Host** annimmt. Die Zeile
  darf nur **verengen**; ein Wert darueber ist ein lauter Fehler und kein
  stilles Zurechtstutzen. Ein Betreiber, der 64 MB einträgt und 32 bekäme,
  wüsste nicht, dass er sie nicht hat.

## Warum vor dem Providerlauf und nicht danach

Ein Providerlauf ist bezahlt, sobald er hinausgeht. Eine zu grosse Datei
abzuweisen, nachdem der Anbieter mit 400 geantwortet hat, kostet dieselbe
Latenz und meldet ausserdem `internal_error` statt „diese Datei ist zu gross".

## Warum die Seitenzahl selbst gezaehlt wird

Ohne neue Dependency (Auftrag 28 §3, §13). Ein PDF fuehrt seine Seiten als
Objekte `/Type /Page`; seit PDF 1.5 duerfen die in komprimierten Objektstroemen
(`/ObjStm`) liegen. Beide Faelle sind mit der Standardbibliothek erreichbar:
`re` fuer den unkomprimierten Teil, `zlib` fuer `FlateDecode` — das ist derselbe
Algorithmus, den `tests/conftest.py` schon zum Bauen eines PNG benutzt.

**Was passiert, wenn die Zahl sich nicht bestimmen laesst.** Die Datei wird
**abgewiesen**, mit genau diesem Grund. Der Gegenvorschlag waere, sie
durchzulassen — dann waere die Seitengrenze eine Zusage, die genau bei den
Dateien nicht gilt, bei denen sie gebraucht wird. Bekannte Grenze: Ein PDF mit
einem anderen Stromfilter (`/LZWDecode`, verschluesselt) faellt darunter; es ist
nach derselben Primaerquelle ohnehin kein „Standard-PDF ohne Passwort".
"""

from __future__ import annotations

import base64
import re
import zlib
from dataclasses import dataclass
from typing import Final

from app.core.errors import ErrorCode, HostError
from app.storage.konfiguration import Konfiguration

#: Medientypen, die dieser Host ueberhaupt annehmen kann.
#:
#: Enger als die Plattform (die auch `image/gif` kennt) und ausdruecklich so:
#: Ein Medientyp, den niemand braucht, ist ein Eingang, den niemand prueft.
RAHMEN_MEDIENTYPEN: Final = frozenset(
    {"application/pdf", "image/jpeg", "image/png", "image/webp"}
)

#: Groesste Anfragegroesse der Messages API in Bytes (Primaerquelle, §3).
RAHMEN_MAX_BYTES: Final = 32 * 1024 * 1024

#: Groesste Seitenzahl je Anfrage unterhalb des 1M-Kontextfensters (Primaerquelle).
RAHMEN_MAX_SEITEN: Final = 100

#: Der Medientyp, der eine Seitenzaehlung verlangt.
PDF_MEDIENTYP: Final = "application/pdf"

#: Signaturen, an denen ein Inhalt seinen Medientyp verraet.
#:
#: Geprueft wird der **Inhalt** und nicht die Angabe des Aufrufers: Ein Aufrufer,
#: der `image/png` behauptet und ein PDF schickt, bekaeme sonst einen 400 des
#: Anbieters — im Host ein `internal_error` und als Formatfehler nicht erkennbar.
_SIGNATUREN: Final[dict[str, tuple[bytes, ...]]] = {
    "application/pdf": (b"%PDF-",),
    "image/png": (b"\x89PNG\r\n\x1a\n",),
    "image/jpeg": (b"\xff\xd8\xff",),
    "image/webp": (b"RIFF",),
}

#: Ein Seitenobjekt im unkomprimierten Teil eines PDF.
#:
#: `/Type` gefolgt von `/Page`, aber **nicht** `/Pages`: Der Seitenbaumknoten
#: heisst `/Pages` und ist keine Seite. Die Negativsicht am Ende schliesst ihn
#: aus, ohne eine zweite Suche zu brauchen.
_SEITENOBJEKT: Final = re.compile(rb"/Type\s*/Page(?![s\w])")

#: Ein Stromobjekt eines PDF, aus dem sich `FlateDecode` inflaten laesst.
_STROM: Final = re.compile(rb"stream\r?\n(.*?)endstream", re.DOTALL)

#: Wie viele Stroeme hoechstens inflatet werden.
#:
#: Eine Grenze und keine Vollstaendigkeit: Das Inflaten laeuft auf einer Datei,
#: die noch niemand geprueft hat, und eine Datei mit zehntausend winzigen
#: Stroemen waere ein Rechenzeithebel vor jeder anderen Pruefung. Objektstroeme
#: sind wenige; die ersten Hundert decken jedes reale Aufgabenblatt.
MAX_INFLATE_STROEME: Final = 100

#: Groesste Menge, die ein einzelner Strom beim Inflaten ergeben darf.
MAX_INFLATE_BYTES: Final = 16 * 1024 * 1024


class DateiAbgewiesenError(HostError):
    """Die Datei wird **vor** dem Providerlauf abgewiesen.

    Ein `HostError` und keine eigene Ausnahmefamilie: Der Aufrufer bekommt
    denselben Fehlerumschlag wie bei jeder anderen Ablehnung, und der Grund
    steht maschinenlesbar in `details.reason`. Der Dateiname wird nie zitiert —
    er kommt von aussen.
    """

    def __init__(self, reason: str) -> None:
        super().__init__(ErrorCode.VALIDATION_FAILED, {"module": "oracle", "reason": reason})
        self.reason = reason


@dataclass(frozen=True)
class Quelldatei:
    """Die hochgeladene Datei, roh. Kein Vertragsmodell — sie ueberquert nichts.

    `name` dient ausschliesslich der Spalte `exercises.source_file`: Lino soll
    ein Blatt wiederfinden. Er geht **nie** an das Modell und **nie** in eine
    Systemanweisung.
    """

    name: str
    media_type: str
    inhalt: bytes

    @property
    def base64(self) -> str:
        return base64.b64encode(self.inhalt).decode("ascii")

    @property
    def ist_pdf(self) -> bool:
        return self.media_type == PDF_MEDIENTYP


@dataclass(frozen=True)
class Dateigrenzen:
    """Was dieser Host annimmt — gelesen, nicht angenommen."""

    medientypen: frozenset[str]
    max_bytes: int
    max_seiten: int

    @classmethod
    def aus_konfiguration(cls, konfiguration: Konfiguration) -> Dateigrenzen:
        """Liest die drei Zeilen und prueft, dass sie nur **verengen**.

        Der Wertebereich je Zeile (`min`/`max`) faengt die Zahlen; die
        Medientypen faengt er nicht — eine Teilmenge ist kein Intervall und
        keine Aufzaehlung mit einem Wert. Deshalb steht die Pruefung hier, an
        derselben Stelle, an der `zeitschichten.py` die Ordnung der Zeitzahlen
        prueft: Der Wertebereich einer einzelnen Zeile gehoert der Tabelle, die
        Beziehung zwischen Zeile und Code gehoert dem Leser.
        """
        roh = konfiguration.text("upload.media_types")
        typen = frozenset(eintrag.strip() for eintrag in roh.split(",") if eintrag.strip())
        unbekannt = sorted(typen - RAHMEN_MEDIENTYPEN)
        if unbekannt:
            raise HostError(
                ErrorCode.SERVICE_NOT_READY,
                {"module": "oracle", "reason": "upload_medientyp_ausserhalb_des_rahmens"},
            )
        if not typen:
            raise HostError(
                ErrorCode.SERVICE_NOT_READY,
                {"module": "oracle", "reason": "upload_medientypen_leer"},
            )
        return cls(
            medientypen=typen,
            max_bytes=konfiguration.ganzzahl("upload.max_file_bytes"),
            max_seiten=konfiguration.ganzzahl("upload.max_pdf_pages"),
        )


def pruefe_datei(datei: Quelldatei, grenzen: Dateigrenzen) -> int | None:
    """Weist ab oder liefert die Seitenzahl (bei einem Bild: `None`).

    Die Reihenfolge ist die der Kosten: erst was ohne Rechnen entschieden ist
    (leer, Medientyp, Groesse), dann die Signatur, dann die Seitenzaehlung.
    """
    if not datei.inhalt:
        raise DateiAbgewiesenError("datei_leer")
    if datei.media_type not in grenzen.medientypen:
        raise DateiAbgewiesenError("medientyp_nicht_zugelassen")
    if len(datei.inhalt) > grenzen.max_bytes:
        raise DateiAbgewiesenError("datei_zu_gross")

    erwartete = _SIGNATUREN.get(datei.media_type, ())
    if erwartete and not any(datei.inhalt.startswith(marke) for marke in erwartete):
        raise DateiAbgewiesenError("inhalt_passt_nicht_zum_medientyp")

    if not datei.ist_pdf:
        return None

    if b"/Encrypt" in datei.inhalt[:MAX_INFLATE_BYTES]:
        # Die Primaerquelle verlangt „Standard PDF (no passwords/encryption)".
        raise DateiAbgewiesenError("pdf_verschluesselt")

    seiten = zaehle_seiten(datei.inhalt)
    if seiten is None:
        raise DateiAbgewiesenError("pdf_seitenzahl_unbestimmbar")
    if seiten > grenzen.max_seiten:
        raise DateiAbgewiesenError("pdf_zu_viele_seiten")
    return seiten


def zaehle_seiten(rohbytes: bytes) -> int | None:
    """Seiten eines PDF, ohne neue Dependency. `None` heisst **unbestimmbar**.

    Zwei Orte, an denen ein Seitenobjekt stehen kann, und beide werden gelesen:
    der unkomprimierte Teil der Datei und die `FlateDecode`-Objektstroeme
    (PDF 1.5+). Ein Strom, der sich nicht inflaten laesst, wird uebergangen —
    er ist dann kein Objektstrom, sondern ein Bild.

    Null gefundene Seiten heisst ausdruecklich **nicht** „null Seiten": Ein PDF
    ohne Seite gibt es nicht. Es heisst, dass diese Zaehlung an dieser Datei
    nichts aussagt, und das ist eine andere Auskunft als eine Zahl.
    """
    gefunden = len(_SEITENOBJEKT.findall(rohbytes))

    for nummer, treffer in enumerate(_STROM.finditer(rohbytes)):
        if nummer >= MAX_INFLATE_STROEME:
            break
        try:
            entpackt = zlib.decompressobj().decompress(treffer.group(1), MAX_INFLATE_BYTES)
        except zlib.error:
            continue
        gefunden += len(_SEITENOBJEKT.findall(entpackt))

    return gefunden or None
