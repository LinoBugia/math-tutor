# Symbol-Taxonomie — Stammdaten fuer das Math-Symbols-Feature

Ergebnis von **Auftrag 33**. Dieser Ordner enthaelt **Daten und Werkzeuge, keinen
Anwendungscode**. Kein Codebaum des Projekts wurde veraendert; der Client wurde nur
gelesen.

Grundlage: `../project-management/architecture/FEATURE-MATH-SYMBOLS.md`.
Abnehmer: Auftrag 27 (Import), Auftrag 28 (Klassenblock im Prompt), Auftrag 32
(Palette und i-Feld im Client).

## Dateien

| Datei | Inhalt |
|---|---|
| `klassen.json` | 34 Symbolklassen auf zwei Achsen (`fach`, `stufe`). Die `id` ist stabil und landet in `subexercises.symbol_classes`. **Erzeugt**, seit Auftrag 34. |
| `symbole.json` | 320 Symbole mit LaTeX, Unicode, Bezeichnung, Erklaerung, Klassen und Quelle. **Erzeugt**, nicht von Hand gepflegt. |
| `nicht-darstellbar.json` | Zeichen, die der Client heute anbietet, die KaTeX aber nicht rendern kann. Sie stehen bewusst **nicht** im Bestand. |
| `stichprobe-fuer-lino.md` | 20 Eintraege zur fachlichen Abnahme, dazu alle fachlich unsicheren Eintraege. |
| `pruefbericht.txt` | Ausgabe des letzten vollstaendigen Pruefungslaufs. |
| `schema/*.schema.json` | JSON Schema (Draft 2020-12) fuer beide Datendateien. |
| `werkzeuge/*.quelle.txt` | **Struktur** von `symbole.json` und `klassen.json`, pipe-getrennt. Hier wird geaendert, nicht im JSON. Ohne jeden Anzeigetext. |
| `werkzeuge/texte/<ebene>.<locale>.txt` | **Anzeigetexte je Sprache.** Eine neue Sprache ist eine neue Datei hier und fasst keine bestehende an. |
| `werkzeuge/lieferung.json` | Der Kopf der Lieferung: `fallback_locale`, `version`, `stand`, `hinweis`. |

## Aendern und pruefen

`symbole.json` wird **erzeugt**, nicht von Hand gepflegt. Der Umweg hat einen Grund:
in JSON muss jeder LaTeX-Backslash verdoppelt werden, und das ist beim Redigieren von
dreihundert Erklaerungen eine sichere Fehlerquelle. Die Quelldatei haelt LaTeX so, wie
es auch im Client steht.

```sh
./pruefe-alles.sh
```

Der Lauf baut beide JSON-Dateien neu, prueft gegen die Schemata und prueft die Sache:
Klassengrenze, Verweise, Pflichtfelder je Sprache, Vollstaendigkeit der deklarierten
Fallback-Sprache, KaTeX-Faehigkeit jedes einzelnen `latex`, und die Abdeckung des
heutigen Client-Bestands in beide Richtungen. Als vierten Schritt schickt er eine
**Pruefsprache `zz`** durch eine Kopie der Lieferung und weist nach, dass dabei keine
Schemadatei und keine Codezeile angefasst wird (Auftrag 34 §8.2/§8.3). Er endet mit
Rueckgabewert 0 nur, wenn alles besteht.

## Eine Sprache hinzufuegen

Seit Auftrag 34 tragen `label`, `description` und `explanation` ein **Objekt mit
Sprachschluesseln** statt eines `_de`-Suffixes:

```jsonc
"label":       { "de": "Integralzeichen" }
"explanation": { "de": "Steht fuer ..." }
```

Eine neue Sprache ist damit eine **Datenlieferung**:

1. `werkzeuge/texte/symbole.<locale>.txt` anlegen — `id | label | explanation`;
2. `werkzeuge/texte/klassen.<locale>.txt` anlegen — `id | label | description`;
3. `./pruefe-alles.sh`.

Keine bestehende Datei wird dabei angefasst, kein Schema und keine Codezeile.
Die neue Sprache **darf lueckenhaft sein**: ein leeres Feld heisst „nicht
uebersetzt", und der Rueckfall geht je Feld auf die deklarierte Fallback-Sprache.

**Vollstaendig sein muss genau eine Sprache** — die, die `werkzeuge/lieferung.json`
als `fallback_locale` deklariert. Sie umzustellen ist ebenfalls eine Datenzeile:
Wert in `lieferung.json` aendern, neu bauen, pruefen. Weder Schema noch Code kennen
den Namen einer Sprache.

## Zwei Dinge, die beim Weiterbauen zaehlen

**Die `id` ist der Schluessel, nicht das `latex`.** Sie ist stabil und steht in
Transkripten; ein Umbenennen macht alte Eintraege unlesbar.

**Die `explanation` erreicht nie ein Modell.** Sie ist Anzeigetext fuer das i-Feld
im Client — so steht es in `FEATURE-MATH-SYMBOLS.md` §3.3.

---

## Woher die Notation kommt

Der kanonische Notationsbestand des Projekts steht **nicht** in diesem Ordner,
sondern unbeweglich im Projektwurzelordner:

> **`../math-formulas-reference-list.md`** — Single Source of Truth für Notation,
> Vertragskennung `math-formulas-reference-list@v1.1`.

Er liegt dort mit Absicht und wird nicht hierher verschoben: Er ist älter als
diese Taxonomie, gilt projektweit, ist in `ADR-001-math-common-ground.md`
relativ verlinkt und in abgeschlossenen Berichten als Vertrag zitiert. **Diese
Taxonomie leitet sich aus ihm ab, nicht umgekehrt** — 126 der 320 Symbole tragen
ihn als Quelle.

Wer Notation ändern will, ändert dort. Wer Klassen oder Erklärungen ändern will,
ändert hier.
