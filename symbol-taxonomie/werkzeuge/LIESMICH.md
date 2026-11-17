# Werkzeuge

| Datei | Zweck |
|---|---|
| `lieferung.json` | Der Kopf beider Lieferdateien: `fallback_locale`, `version`, `stand`, `hinweis`. Die **deklarierte** Fallback-Sprache steht hier und nirgends im Code (Auftrag 34 §4.3). |
| `symbole.quelle.txt` | **Struktur** von `../symbole.json`: id, latex, unicode, Klassen, Quellen, insert, unsicher. Pipe-getrennt, damit LaTeX nicht doppelt escaped werden muss. Ohne jeden Anzeigetext. |
| `klassen.quelle.txt` | **Struktur** von `../klassen.json`: id, name, axis. |
| `texte/<ebene>.<locale>.txt` | **Anzeigetexte je Sprache.** Eine neue Sprache ist eine neue Datei hier; keine bestehende wird angefasst. Ein leeres Feld heisst „nicht uebersetzt". |
| `sprachtexte.mjs` | Liest Struktur und Sprachtexte. Die eine Stelle, an der eine Sprache **entdeckt** wird — aus den Dateinamen, nicht aus einer Liste im Code. |
| `vollstaendigkeit.mjs` | Prueft, dass die deklarierte Fallback-Sprache vollstaendig ist. Bewusst hier und nicht im Schema. |
| `baue-symbole.mjs` | Baut `../symbole.json` aus Struktur und Sprachtexten und fuellt `unicode` aus KaTeX' eigener Symboltabelle. |
| `baue-klassen.mjs` | Baut `../klassen.json` aus Struktur und Sprachtexten. |
| `pruefe-neue-sprache.mjs` | Gegenproben 34 §8.2/§8.3: schickt die Pruefsprache `zz` durch eine Kopie der Lieferung und weist nach, dass dabei keine Schemadatei und keine Codezeile angefasst wird. |
| `extract-katex-symbols.mjs` | Zieht die Tabelle Befehl → Unicode-Zeichen aus dem installierten KaTeX-Paket. Erzeugt `katex-symbols.json` (533 Zuordnungen). |
| `katex-check.mjs` | Strenge KaTeX-Pruefung: eine Warnung zaehlt wie ein Fehler, weil ein Zeichen ohne Glyphenmetrik im Browser falsch gesetzt erscheint. |
| `pruefe.mjs` | Sachpruefung der Kriterien 2 bis 7 aus Auftrag 33. Schreibt `../pruefbericht.txt`. |
| `pruefe-schema.py` | Schemapruefung mit `jsonschema` (Draft 2020-12), unabhaengig vom Node-Teil. Nimmt optional eine andere Lieferungswurzel entgegen. |
| `baue-stichprobe.mjs` | Erzeugt `../stichprobe-fuer-lino.md`. |
| `palettengroesse.mjs` | Rechnet aus, wie viele Symbole eine Palette bei typischen Klassenkombinationen wirklich zeigt. Grundlage fuer die Empfehlung an Auftrag 28/32. |
| `probe-liste.mjs` | Prueft eine Liste von LaTeX-Kandidaten gegen KaTeX. Fuer die Recherche benutzt. |
| `kandidaten.txt`, `kandidaten2.txt` | Die geprueften Kandidatenlisten — Nachweis, welche Befehle vor der Aufnahme getestet wurden. |
| `mathlive-keyboard-cmds.txt` | Die 195 LaTeX-Befehle der MathLive-Standardtastatur, maschinell aus dem Bundle gezogen. |
| `katex-symbols.json` | Erzeugt, nicht von Hand gepflegt. |

Alle Werkzeuge lesen KaTeX und MathLive aus
`../../math-tutor-poc/node_modules/` — genau die Fassungen, mit denen der Client
rendert. Sie schreiben **nichts** in den Client.
