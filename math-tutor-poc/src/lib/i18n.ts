/**
 * Sprachen der Oberflaeche.
 *
 * **Englisch ist der Standard** — Entscheidung S-3 vom 2026-09-06, umgesetzt mit
 * Auftrag 36. Produktsprache ist Englisch: alles, was ein Lernender liest, und
 * alles, was der Tutor liest. Deutsch bleibt als zweite Produktsprache waehlbar,
 * aber **ohne Pflegepflicht** — eine Luecke dort ist kein Fehler mehr.
 *
 * Der Sprachwaehler bleibt deshalb bestehen. Deutsch wegzunehmen war nicht Teil
 * der Entscheidung und ist es bis heute nicht.
 *
 * Eine weitere Sprache kostet genau drei Dinge: ein Kuerzel hier, ein Eintrag in
 * `LANGUAGES` und ein Block in `STRINGS`. TypeScript erzwingt dabei, dass kein
 * Schluessel fehlt — eine unvollstaendige Uebersetzung faellt schon beim
 * Typecheck auf.
 *
 * **Der GERMAN-Block unten ist die einzige Stelle im Clientcode, an der
 * deutscher Oberflaechentext stehen darf.** `tests/produktsprache.test.ts` haelt
 * das offen: jedes deutsche Stringliteral ausserhalb dieses Blocks ist ein Fund.
 */
export type Language = "de" | "en";

export const DEFAULT_LANGUAGE: Language = "en";

export type LanguageEntry = {
  code: Language;
  /** Eigenbezeichnung, bewusst nicht uebersetzt. */
  label: string;
  /** Excalidraws Sprachschluessel (siehe dist/locales). */
  excalidraw: string;
  /** MathLive-Locale fuer Menue und Tastatur. */
  mathlive: string;
};

export const LANGUAGES: readonly LanguageEntry[] = [
  { code: "de", label: "Deutsch", excalidraw: "de-DE", mathlive: "de" },
  { code: "en", label: "English", excalidraw: "en", mathlive: "en" },
];

const GERMAN = {
  "language.label": "Sprache",

  "tool.math.title": "Formel einfügen — danach in den Canvas klicken (Esc bricht ab)",
  "tool.math.label": "Formel einfügen",

  "placing.text": "Klicke in den Canvas, um die Formel zu setzen",
  "placing.cancel": "bricht ab",

  "editor.commit": "übernimmt",
  "editor.cancel": "bricht ab",
  "editor.buttonCancel": "Abbrechen",
  "editor.buttonInsert": "Einfügen",
  "editor.buttonReplace": "Ersetzen",
  "editor.emptyHint": "\\text{Formel eingeben}",

  "quick.fraction": "Bruch",
  "quick.root": "Wurzel",
  "quick.power": "Potenz",
  "quick.sum": "Summe",
  "quick.integral": "Integral",
  "quick.abs": "Betrag",
  "quick.index": "Index",
  "quick.rootN": "n-te Wurzel",
  "quick.product": "Produkt",
  "quick.limit": "Grenzwert",
  "quick.derivative": "Ableitung",
  "quick.partial": "Partielle Ableitung",
  "quick.log": "Logarithmus",
  "quick.binom": "Binomialkoeffizient",
  "quick.vector": "Vektor",
  "quick.mean": "Mittelwert",
  "quick.norm": "Norm",
  "quick.matrix": "Matrix",
  "quick.cases": "Fallunterscheidung",
  "quick.pq": "pq-Formel",
  "quick.intIndef": "Unbestimmtes Integral",
  "quick.intDouble": "Doppelintegral",
  "quick.derivative2": "Zweite Ableitung",
  "quick.exp": "e-Funktion",
  "quick.ln": "Natürlicher Logarithmus",
  "quick.sin": "Sinus",
  "quick.hat": "Dach",
  "quick.overline": "Strecke",
  "quick.underbrace": "Unterklammer",
  "quick.numberSet": "Zahlenmenge",
  "quick.elementOf": "Element von",
  "quick.mapsto": "Zuordnung",
  "quick.implies": "Folgerung",
  "quick.bigCup": "Vereinigung",
  "quick.columnVector": "Spaltenvektor",
  "quick.determinant": "Determinante",
  "quick.bracketMatrix": "Matrix in eckigen Klammern",
  "quick.aligned": "Gleichungskette",
  /*
   * Die Symbolpalette — Auftrag 32a, §3.2; zwei Orte seit Auftrag 40.
   *
   * Kein Text hier nennt eine Klassenkennung: die Kennungen sind Stammdaten und
   * stehen so in Transkripten, die Oberflaeche zeigt das `label` aus dem Katalog
   * — in der aktiven Sprache, mit Rueckfall je Feld (Auftrag 34 §6.3).
   *
   * Und kein Text hier sagt etwas ueber eine Loesung — auch nicht, dass die
   * Empfehlung sich geaendert haette (B-4, Punkt 9 der neun Grenzen).
   */
  /*
   * Order 49b. The base symbols are a category of the catalog that is on the
   * page in every task. The three `offline` texts are what the palette says
   * before *Connect to TIHS*: it shows the quick building blocks, and it says
   * that the catalog and its explanations are not there yet — honestly, in the
   * client's own words. None of these is a text of the catalog.
   */
  "palette.base": "Grundzeichen",
  "palette.group.notation": "Notation",
  "palette.group.stages": "Nach Stufe",
  "palette.offline.title": "Schnellbausteine",
  "palette.offline.note":
    "Noch nicht mit TIHS verbunden. Hier stehen nur die Schnellbausteine; der Symbolkatalog mit seinen Erklärungen kommt mit „Mit TIHS verbinden“.",
  "palette.offline.explanation":
    "Erklärungen kommen aus dem Symbolkatalog des Hosts. Er wird mit „Mit TIHS verbinden“ geladen.",
  "palette.task": "Zur Aufgabe",
  "palette.stock": "Alle Symbole",
  "palette.noExercise": "Keine Aufgabe geöffnet. Jedes Symbol steht in der Liste darunter.",
  "palette.all": "Ganze Gebiete",
  "palette.all.on": "Alle Symbole der Gebiete dieser Aufgabe zeigen — ohne Filter nach Stufe",
  "palette.all.off": "Wieder auf die Symbole der Stufe eingrenzen",
  "palette.class.count": "{count} Symbole",
  "palette.inspect": "Ein Symbol erklären",
  "palette.inspect.prompt": "Jetzt das Symbol wählen, das erklärt werden soll.",
  "palette.inspect.idle": "Antippen fügt ein. Für eine Erklärung zuerst i drücken.",
  "palette.explanation.insert": "Einfügen",
  "palette.explanation.close": "Schließen",
  "palette.symbols": "Symbole",
  "palette.hide": "Symbole ausblenden",
  "palette.show": "Symbole einblenden",
  "palette.info.none": "Zu diesem Symbol gibt es keine Erklärung.",
  /*
   * Der Sprachhinweis am i-Feld — Auftrag 32b, die Ernte aus 34/35/36.
   *
   * Er steht da, wenn die gelieferte Sprache von der Oberflaechensprache
   * abweicht. Eine Oberflaeche, die Deutsch anzeigt und Englisch behauptet, ist
   * das stille Ersatzverhalten, das Grundsatz K ausschliesst.
   */
  "palette.info.otherLanguage": "noch nicht übersetzt — angezeigt auf:",
  "palette.empty":
    "Für diese Aufgabe und Stufe ist kein Symbol hinterlegt. „Ganze Gebiete“ zeigt alle Symbole der Gebiete dieser Aufgabe; die Liste darunter hat ohnehin alles.",

  "eye.label": "Was der Tutor hier sieht",
  "eye.tab.text": "Text",
  "eye.tab.math": "Mathe",
  "eye.handwriting":
    "Handschrift — der Tutor sieht, dass hier etwas steht, kann den Inhalt aber nicht lesen.",
  "eye.empty": "(leer)",

  /*
   * OCR-Zustände im Auge. Keiner dieser Texte behauptet einen Inhalt — in M2a gibt
   * es keine Transkription, und ein Platzhaltertext, der wie erkannter Text aussieht,
   * wäre schlimmer als gar keiner.
   */
  "eye.ocr.pending": "OCR wird vorbereitet …",
  "eye.ocr.detected": "Region erkannt — die Übersetzung folgt.",
  "eye.ocr.stale": "Quelle geändert — erneut OCR ausführen.",
  "eye.ocr.failed": "OCR fehlgeschlagen — die Region bleibt erneut versuchbar.",

  "legend.text": "Werkzeuge mit Auge sind für den Tutor sichtbar.",

  /*
   * Der Zustand im Auge. Er sagt nicht, was der Tutor VERSTANDEN hat, sondern nur,
   * was er BEKOMMEN hat — mehr weiss der Client nicht. Bei „nicht gesehen" steht
   * gleich dabei, was zu tun ist.
   */
  "eye.seen.seen": "Gesehen — der Tutor hat diesen Stand.",
  "eye.seen.unseen":
    "Noch nicht gesehen — sende eine Nachricht, dann bekommt der Tutor den Arbeitsstand.",
  "eye.seen.seen.short": "gesehen",
  "eye.seen.unseen.short": "nicht gesehen",

  "ocr.run": "OCR ausführen",
  "ocr.running": "OCR läuft …",
  "ocr.status.never": "Noch nicht ausgeführt.",
  "ocr.status.idle": "Keine neue oder geänderte Handschrift — nichts gesendet.",
  "ocr.status.done": "{regions} Region(en) gesendet, {detections} erkannt.",
  "ocr.status.failed": "Fehlgeschlagen ({code}).",


  "ocr.inspector.open": "Gesendet",
  "ocr.inspector.title": "An den Dienst gesendet",
  "ocr.inspector.close": "Schließen",
  "ocr.inspector.empty": "Noch nichts gesendet.",
  "ocr.inspector.counters": "{runs} Läufe · {requests} Anfragen · {regions} Regionen",
  "ocr.inspector.strokes": "{count} Freihand-Strich(e)",
  "ocr.inspector.clean": "Nur Freihand im Bild: keine Oberfläche, kein getippter Text, keine Formelbilder.",
  "ocr.inspector.dirty": "Achtung: {count} fremde(s) Element(e) in der Region.",
  "ocr.simulate": "Fehler simulieren",
  "ocr.simulate.none": "aus",
  "ocr.simulate.error": "Dienstfehler",
  "ocr.simulate.timeout": "Zeitüberschreitung",

  "textToMath.label": "Formel statt Text schreiben",
  "mathToText.label": "Text statt Formel schreiben",
  "mathToText.hint": "Textwerkzeug ist bereit — klicke, wo der Text beginnen soll",

  "crash.title": "Die Zeichenfläche ist abgestürzt",
  "crash.text":
    "Der Fehler steht unten und zusätzlich in der Browser-Konsole. Die Formeln der aktuellen Sitzung sind damit leider verloren — der Prototyp speichert nichts.",
  "crash.reload": "Neu laden",

  "ocr.reducedToolbar": "Reduzierte Werkzeugleiste (Test)",
  "ocr.reducedToolbar.hint":
    "Blendet Excalidraw-Werkzeuge aus außer Auswahl, Verschieben, Stift, Text, Mathe und Radiergummi. Nur Anzeige — die Szene bleibt vollständig.",

  /*
   * Die Chat-Oberflaeche — Auftrag „mehrsprachiger Chat". Dieselbe Surface laeuft
   * in der Haupt-App und in `chat-demo.html`; beide teilen diese Schluessel.
   */
  "chat.surface.ariaLabel": "Tutor-Chat",
  "chat.open": "Tutor öffnen",
  "chat.open.speaking": "Tutor öffnen — antwortet gerade",
  "chat.separator.width": "Breite des Tutor-Panels anpassen",
  "chat.separator.height": "Höhe des Tutor-Panels anpassen",
  "chat.rail.label": "Tutor",
  "chat.rail.answering": "antwortet …",

  "chat.header.title": "Tutor",
  "chat.header.speaking": "Tutor spricht",
  "chat.header.connect": "Verbinden",
  "chat.header.disconnect": "Trennen",
  "chat.header.collapse": "Einklappen",
  "chat.header.backToWorkspace": "Zurück zur Arbeitsfläche",

  "chat.status.disconnected": "Nicht verbunden",
  "chat.status.connecting": "Verbindet …",
  "chat.status.connected": "Verbunden",
  "chat.status.reconnecting": "Verbindung wird wiederhergestellt …",
  "chat.status.error": "Verbindungsfehler",

  "chat.context.ready": "Arbeitsstand bereit",
  "chat.context.readyWithRevision": "Arbeitsstand bereit · Revision {revision}",
  "chat.context.refreshing": "Arbeitsstand wird aktualisiert …",
  "chat.context.stale": "Arbeitsstand noch nicht aktuell",
  "chat.context.unavailable": "Arbeitsstand nicht verfügbar",

  "chat.voice.start": "Sprechen",
  "chat.voice.start.title": "Mit dem Tutor sprechen — das Mikrofon wird beim ersten Mal abgefragt",
  "chat.voice.end": "Auflegen",
  "chat.voice.end.title": "Sprache beenden und wieder schreiben",
  "chat.voice.switchingToVoice": "Sprache wird aufgebaut …",
  "chat.voice.switchingToText": "Zurück zum Text …",
  "chat.voice.mode": "Sprache",
  "chat.voice.micDenied": "Das Mikrofon wurde nicht freigegeben. Der Tutor bleibt im Textmodus.",
  "chat.voice.failed": "Die Sprachverbindung hat nicht geklappt. Der Tutor bleibt im Textmodus.",
  "chat.voice.endedSilence": "Sprache nach {seconds} s ohne Beitrag beendet — weiter im Text.",
  "chat.voice.languageNotApplied":
    "Die Sprache des Tutors ließ sich nicht setzen; er spricht in seiner Standardsprache.",
  "chat.readAloud.play": "Vorlesen",
  "chat.readAloud.play.title": "Diese Antwort vorlesen lassen",
  "chat.readAloud.loading": "Wird geladen …",
  "chat.readAloud.stop": "Stopp",
  "chat.readAloud.stop.title": "Vorlesen beenden",
  "chat.readAloud.failed": "Vorlesen hat nicht geklappt.",

  "chat.role.user": "Du",
  "chat.role.assistant": "Tutor",
  "chat.role.system": "Hinweis",
  "chat.failed.assistant": "Antwort abgebrochen — Verbindung unterbrochen.",
  "chat.failed.user": "Nicht gesendet — keine Verbindung zum Tutor.",
  "chat.streaming.ariaLabel": "Tutor antwortet gerade",

  "chat.empty.title": "Noch keine Nachrichten",
  "chat.empty.hint": "Verbinde dich und stelle deine erste Frage zur Aufgabe.",
  "chat.scrollToBottom": "Zum Ende springen",

  "chat.composer.label": "Nachricht an den Tutor",
  "chat.composer.placeholder": "Frage an den Tutor …",
  "chat.composer.hint.connected": "Enter sendet · Shift+Enter für eine neue Zeile",
  "chat.composer.hint.disconnected": "Nicht verbunden — Senden baut die Verbindung wieder auf",
  "chat.composer.send": "Senden",

  /*
   * Die lokale Erstbegrüßung — Auftrag „einmalige Begrüßung ohne ElevenLabs-
   * First-Message". Ein fester Platzhaltertext, an EINER Stelle definiert
   * (`chat-history.ts`), damit ein spaeterer Oracle-Text ihn an genau dieser
   * Stelle ersetzt und nicht an mehreren Uebersetzungen gleichzeitig.
   */
  "chat.greeting":
    "Hallo! Ich bin dein Tutor. Schreib mir, sobald du eine Frage zur Aufgabe hast — ich schaue mir dann an, was auf deiner Arbeitsfläche steht.",

  /*
   * Der Upload — Auftrag 32b, gegen Redesign §4 und §9.
   *
   * **Kein Text hier sagt etwas ueber eine Loesung** — nicht einmal ein
   * Zustandswort. Er koennte es auch nicht: Seit Auftrag 29 lazy loest, hat der
   * Browser keine Auskunft darueber, ob es eine gibt. Die Texte sprechen
   * ausschliesslich ueber die Datei und die Teilaufgaben des Blattes.
   *
   * Die Ablehnungstexte nennen **keine Zahlen und keine Typliste**: Die Grenzen
   * stehen im Host und sind nach Grundsatz K Konfiguration. Eine Zahl hier waere
   * eine zweite Wahrheit, die beim ersten Wechsel falsch wird.
   */
  "oracle.upload": "Aufgabenblatt hochladen",
  "oracle.upload.again": "Anderes Blatt hochladen",
  "oracle.upload.title": "Ein Foto oder ein PDF des Blattes an den Tutor geben",
  "oracle.upload.hint": "Der Tutor liest ein Blatt nur, wenn du es hier hochlädst.",
  "oracle.uploading": "Das Blatt wird gelesen …",
  "oracle.exercise.title": "Aufgabe",
  "oracle.exercise.empty": "Noch kein Blatt hochgeladen.",
  "oracle.subexercises.hint": "Welche Teilaufgabe willst du bearbeiten?",
  "oracle.rejected.empty": "Die Datei ist leer.",
  "oracle.rejected.type": "Diese Art von Datei kann der Tutor nicht lesen.",
  "oracle.rejected.size": "Die Datei ist zu groß für den Tutor.",
  "oracle.rejected.mismatch": "Der Inhalt der Datei passt nicht zu ihrer Endung.",
  "oracle.rejected.pdfProtected": "Dieses PDF ist geschützt, der Tutor kann es nicht öffnen.",
  "oracle.rejected.pdfPages": "Der Tutor kann dieses PDF nicht durchzählen.",
  "oracle.rejected.pdfTooManyPages": "Das PDF hat zu viele Seiten.",
  "oracle.error.tooLarge": "Die Datei ist zu groß für den Tutor.",
  "oracle.error.notFound": "Dieses Blatt gibt es beim Tutor nicht.",
  "oracle.error.rejected": "Der Tutor hat diese Datei nicht angenommen.",
  "oracle.error.unavailable": "Der Tutor ist gerade nicht erreichbar. Versuch es gleich noch einmal.",
  "oracle.error.network": "Keine Verbindung zum Tutor.",
  "oracle.error.generic": "Das Hochladen hat nicht geklappt.",
  "oracle.retry": "Nochmal versuchen",
  "oracle.previous": "Früheres Blatt öffnen",
  "oracle.previous.title": "Ein Blatt wählen, das der Tutor schon hat — ohne neuen Upload",
  "oracle.previous.heading": "Frühere Blätter",
  "oracle.previous.loading": "Die früheren Blätter werden geladen …",
  "oracle.previous.empty": "Noch keine Blätter.",
  "oracle.previous.failed": "Die früheren Blätter ließen sich nicht laden.",
  "oracle.previous.parts": "{count} Teilaufgabe(n)",
  "oracle.opening": "Das Blatt wird geöffnet …",

  /*
   * The client flow — order 55. Like every `oracle.` text: no word about a
   * solution, not even that one were being made (`tests/solution-free.test.ts`).
   */
  "oracle.host.connect": "Mit TIHS verbinden",
  "oracle.host.connect.title": "Prüfen, ob der Tutor Intelligence Host läuft, und die Aufgabenwahl öffnen",
  "oracle.host.checking": "Verbindung zu TIHS …",
  "oracle.host.connected": "Verbunden: {label}",
  "oracle.host.retry": "Erneut versuchen",
  "oracle.host.unreachable": "Der Host ist nicht erreichbar. Läuft er?",
  "oracle.host.notReady": "Der Host läuft, ist aber noch nicht bereit.",
  "oracle.host.notTihs": "Unter dieser Adresse antwortet etwas, aber nicht der Host des Tutors.",
  "oracle.host.failed": "Die Verbindung zum Host hat nicht geklappt.",
  "oracle.host.catalog":
    "Der Host antwortet, aber sein Symbolkatalog lässt sich nicht laden. Das ist am Host zu beheben.",
  "oracle.host.blocked":
    "Der Host läuft, aber der Browser blockt seine Antwort. Öffne die Seite unter http://localhost:5173, oder trag {origin} am Host in TIH_CORS_ALLOW_ORIGINS ein.",
  "oracle.choice.previous": "Vorhandene Blätter",
  "oracle.choice.reload": "Neu laden",
  "oracle.choice.file": "Aus einer Datei",
  "oracle.choice.markdown": "Aus Markdown",
  "oracle.choice.sheet": "Blatt: {name}",
  "oracle.upload.cost": "Eine Datei liest ein Modell einmal — dieser Lauf kostet Geld.",
  "oracle.markdown.label": "Markdown des Blattes",
  "oracle.markdown.placeholder": "## a)\nLöse $2x + 6 = 14$ nach $x$.\n\n## b)\n…",
  "oracle.markdown.format":
    "Jede Teilaufgabe beginnt mit einer Zeile „## <Kennung>“, zum Beispiel „## a)“. Vor der ersten solchen Zeile darf nichts stehen; ohne eine ist der ganze Text eine Teilaufgabe. Formeln in $…$ oder $$…$$.",
  "oracle.markdown.file": ".md-Datei laden",
  "oracle.markdown.fileLoaded": "Geladen: {name}",
  "oracle.markdown.submit": "Blatt anlegen",
  "oracle.markdown.free": "Kein Modell liest es — das kostet nichts.",
  "oracle.creating": "Das Blatt wird angelegt …",
  "oracle.markdown.tooLarge": "Der Text ist zu lang für den Host.",
  "oracle.markdown.notUtf8": "Die Datei ist kein UTF-8-Text.",
  "oracle.markdown.empty": "Der Text ist leer.",
  "oracle.markdown.refused": "Der Host hat das Format nicht angenommen.",
  "oracle.markdown.textBefore": "Vor der ersten Zeile „## <Kennung>“ steht Text. Dort darf nichts stehen.",
  "oracle.markdown.emptyPart": "Eine Teilaufgabe hat keinen Text.",
  "oracle.markdown.labelMissing": "Eine Zeile „##“ hat keine Kennung.",
  "oracle.markdown.labelRange": "Eine Kennung ist zu lang oder enthält Steuerzeichen.",
  "oracle.markdown.labelRepeated": "Zwei Teilaufgaben tragen dieselbe Kennung.",
  "oracle.markdown.partTooLong": "Eine Teilaufgabe ist zu lang.",
  "oracle.markdown.tooManyParts": "Das Blatt hat zu viele Teilaufgaben.",
  "oracle.task.title": "Teilaufgabe {label}",
  "oracle.task.show": "Aufgabe zeigen",
  "oracle.task.hide": "Aufgabe einklappen",
  "oracle.task.print": "Print to Canvas",
  "oracle.task.print.title": "Die Teilaufgabe als Text und bearbeitbare Formeln auf den Canvas setzen",
  "oracle.task.printing": "Wird gesetzt …",
  "oracle.task.printed": "Gesetzt, mit {formulas} Formel(n).",
  "oracle.task.printedBroken":
    "Gesetzt. {broken} Formel(n) ließen sich nicht zeichnen und stehen als markierter Text da.",
  "oracle.task.printFailed": "Das Setzen hat nicht geklappt.",
  "oracle.tutor.notConfigured": "Der Tutor ist auf dem Host noch nicht eingerichtet (ElevenLabs-Schlüssel oder Agent-ID).",
  "oracle.tutor.keyRejected": "ElevenLabs hat den Schlüssel des Hosts abgelehnt.",
  "oracle.tutor.unreachable": "ElevenLabs ist gerade nicht erreichbar. Versuch es gleich noch einmal.",
  "oracle.tutor.failed": "Der Tutor ließ sich nicht verbinden.",
  "oracle.tutor.hostOutdated":
    "Der Host ist älter als diese Seite: Sein Tutor-Zugang nennt die Grenzen der Sprache noch nicht. Den Host in seiner aktuellen Fassung neu starten.",
} as const;

/** Schluessel der Oberflaechentexte. Deutsch ist die Referenz. */
export type StringKey = keyof typeof GERMAN;

const ENGLISH: Record<StringKey, string> = {
  "language.label": "Language",

  "tool.math.title": "Insert formula — then click on the canvas (Esc cancels)",
  "tool.math.label": "Insert formula",

  "placing.text": "Click on the canvas to place the formula",
  "placing.cancel": "cancels",

  "editor.commit": "confirms",
  "editor.cancel": "cancels",
  "editor.buttonCancel": "Cancel",
  "editor.buttonInsert": "Insert",
  "editor.buttonReplace": "Replace",
  "editor.emptyHint": "\\text{Enter a formula}",

  "quick.fraction": "Fraction",
  "quick.root": "Root",
  "quick.power": "Power",
  "quick.sum": "Sum",
  "quick.integral": "Integral",
  "quick.abs": "Absolute value",
  "quick.index": "Subscript",
  "quick.rootN": "nth root",
  "quick.product": "Product",
  "quick.limit": "Limit",
  "quick.derivative": "Derivative",
  "quick.partial": "Partial derivative",
  "quick.log": "Logarithm",
  "quick.binom": "Binomial coefficient",
  "quick.vector": "Vector",
  "quick.mean": "Mean",
  "quick.norm": "Norm",
  "quick.matrix": "Matrix",
  "quick.cases": "Piecewise definition",
  "quick.pq": "pq formula",
  "quick.intIndef": "Indefinite integral",
  "quick.intDouble": "Double integral",
  "quick.derivative2": "Second derivative",
  "quick.exp": "Exponential function",
  "quick.ln": "Natural logarithm",
  "quick.sin": "Sine",
  "quick.hat": "Hat",
  "quick.overline": "Overline",
  "quick.underbrace": "Underbrace",
  "quick.numberSet": "Number set",
  "quick.elementOf": "Element of",
  "quick.mapsto": "Maps to",
  "quick.implies": "Implies",
  "quick.bigCup": "Union",
  "quick.columnVector": "Column vector",
  "quick.determinant": "Determinant",
  "quick.bracketMatrix": "Bracket matrix",
  "quick.aligned": "Aligned equations",

  "palette.base": "Basic symbols",
  "palette.group.notation": "Notation",
  "palette.group.stages": "By level",
  "palette.offline.title": "Quick building blocks",
  "palette.offline.note":
    "Not connected to TIHS yet. Only the quick building blocks are here; the symbol catalog with its explanations comes with “Connect to TIHS”.",
  "palette.offline.explanation":
    "Explanations come from the host's symbol catalog. It is loaded by “Connect to TIHS”.",
  "palette.task": "For this exercise",
  "palette.stock": "All symbols",
  "palette.noExercise": "No exercise is open. Every symbol is in the list below.",
  "palette.all": "Whole topics",
  "palette.all.on": "Show every symbol of this exercise's topics — without the level filter",
  "palette.all.off": "Narrow it back down to the symbols of the level",
  "palette.class.count": "{count} symbols",
  "palette.inspect": "Explain a symbol",
  "palette.inspect.prompt": "Now pick the symbol you want explained.",
  "palette.inspect.idle": "A tap inserts. For an explanation, press i first.",
  "palette.explanation.insert": "Insert",
  "palette.explanation.close": "Close",
  "palette.symbols": "Symbols",
  "palette.hide": "Hide the symbols",
  "palette.show": "Show the symbols",
  "palette.info.none": "There is no explanation for this symbol.",
  "palette.info.otherLanguage": "not translated yet — shown in:",
  "palette.empty":
    "No symbol is on file for this exercise and level. “Whole topics” shows every symbol of this exercise's topics; the list below has everything anyway.",

  "eye.label": "What the tutor sees here",
  "eye.tab.text": "Text",
  "eye.tab.math": "Math",
  "eye.handwriting":
    "Handwriting — the tutor sees that something is written here but cannot read the content.",
  "eye.empty": "(empty)",

  "eye.ocr.pending": "Preparing OCR …",
  "eye.ocr.detected": "Region detected — will be translated.",
  "eye.ocr.stale": "Source changed — run OCR again.",
  "eye.ocr.failed": "OCR failed — the region can be retried.",

  "legend.text": "Tools marked with an eye are visible to the tutor.",

  "eye.seen.seen": "Seen — the tutor has this state.",
  "eye.seen.unseen": "Not seen — send a message so the tutor gets a canvas update.",
  "eye.seen.seen.short": "seen",
  "eye.seen.unseen.short": "not seen",

  "ocr.run": "Run OCR",
  "ocr.running": "OCR running …",
  "ocr.status.never": "Not run yet.",
  "ocr.status.idle": "No new or changed handwriting — nothing sent.",
  "ocr.status.done": "{regions} region(s) sent, {detections} detected.",
  "ocr.status.failed": "Failed ({code}).",


  "ocr.inspector.open": "Sent",
  "ocr.inspector.title": "Sent to the service",
  "ocr.inspector.close": "Close",
  "ocr.inspector.empty": "Nothing sent yet.",
  "ocr.inspector.counters": "{runs} runs · {requests} requests · {regions} regions",
  "ocr.inspector.strokes": "{count} freehand stroke(s)",
  "ocr.inspector.clean": "Ink only: no UI, no typed text, no formula images.",
  "ocr.inspector.dirty": "Warning: {count} foreign element(s) in this region.",
  "ocr.simulate": "Simulate failure",
  "ocr.simulate.none": "off",
  "ocr.simulate.error": "service error",
  "ocr.simulate.timeout": "timeout",

  "textToMath.label": "Write a formula instead of text",
  "mathToText.label": "Write text instead of a formula",
  "mathToText.hint": "Text tool is ready — click where the text should start",

  "crash.title": "The canvas crashed",
  "crash.text":
    "The error is shown below and in the browser console. The formulas from this session are lost — the prototype does not save anything.",
  "crash.reload": "Reload",

  "ocr.reducedToolbar": "Reduced toolbar (test)",
  "ocr.reducedToolbar.hint":
    "Hides Excalidraw tools except selection, pan, pen, text, math, and eraser. Display only — the scene stays fully intact.",

  "chat.surface.ariaLabel": "Tutor chat",
  "chat.open": "Open tutor",
  "chat.open.speaking": "Open tutor — answering now",
  "chat.separator.width": "Adjust the width of the tutor panel",
  "chat.separator.height": "Adjust the height of the tutor panel",
  "chat.rail.label": "Tutor",
  "chat.rail.answering": "answering …",

  "chat.header.title": "Tutor",
  "chat.header.speaking": "Tutor is speaking",
  "chat.header.connect": "Connect",
  "chat.header.disconnect": "Disconnect",
  "chat.header.collapse": "Collapse",
  "chat.header.backToWorkspace": "Back to workspace",

  "chat.status.disconnected": "Not connected",
  "chat.status.connecting": "Connecting …",
  "chat.status.connected": "Connected",
  "chat.status.reconnecting": "Reconnecting …",
  "chat.status.error": "Connection error",

  "chat.context.ready": "Workspace state ready",
  "chat.context.readyWithRevision": "Workspace state ready · revision {revision}",
  "chat.context.refreshing": "Updating workspace state …",
  "chat.context.stale": "Workspace state not yet current",
  "chat.context.unavailable": "Workspace state unavailable",

  "chat.voice.start": "Speak",
  "chat.voice.start.title": "Talk to the tutor — the browser asks for the microphone the first time",
  "chat.voice.end": "End call",
  "chat.voice.end.title": "End voice and go back to writing",
  "chat.voice.switchingToVoice": "Setting up voice …",
  "chat.voice.switchingToText": "Back to text …",
  "chat.voice.mode": "Voice",
  "chat.voice.micDenied": "The microphone was not allowed. The tutor stays in text mode.",
  "chat.voice.failed": "The voice connection did not work. The tutor stays in text mode.",
  "chat.voice.endedSilence": "Voice ended after {seconds} s without a turn — continuing in text.",
  "chat.voice.languageNotApplied":
    "The tutor's language could not be set; it speaks in its default language.",
  "chat.readAloud.play": "Read aloud",
  "chat.readAloud.play.title": "Have this reply read aloud",
  "chat.readAloud.loading": "Loading …",
  "chat.readAloud.stop": "Stop",
  "chat.readAloud.stop.title": "Stop reading aloud",
  "chat.readAloud.failed": "Reading aloud did not work.",

  "chat.role.user": "You",
  "chat.role.assistant": "Tutor",
  "chat.role.system": "Note",
  "chat.failed.assistant": "Answer interrupted — connection lost.",
  "chat.failed.user": "Not sent — no connection to the tutor.",
  "chat.streaming.ariaLabel": "Tutor is answering now",

  "chat.empty.title": "No messages yet",
  "chat.empty.hint": "Connect and ask your first question about the exercise.",
  "chat.scrollToBottom": "Jump to the end",

  "chat.composer.label": "Message to the tutor",
  "chat.composer.placeholder": "Ask the tutor …",
  "chat.composer.hint.connected": "Enter sends · Shift+Enter for a new line",
  "chat.composer.hint.disconnected": "Not connected — sending reconnects first",
  "chat.composer.send": "Send",

  "chat.greeting":
    "Hi! I'm your tutor. Write to me once you have a question about the exercise — I'll take a look at what's on your canvas.",
  "oracle.upload": "Upload a worksheet",
  "oracle.upload.again": "Upload another sheet",
  "oracle.upload.title": "Hand the tutor a photo or a PDF of the sheet",
  "oracle.upload.hint": "The tutor only reads a sheet when you upload it here.",
  "oracle.uploading": "Reading the sheet …",
  "oracle.exercise.title": "Exercise",
  "oracle.exercise.empty": "No sheet uploaded yet.",
  "oracle.subexercises.hint": "Which part do you want to work on?",
  "oracle.rejected.empty": "That file is empty.",
  "oracle.rejected.type": "The tutor cannot read this kind of file.",
  "oracle.rejected.size": "That file is too large for the tutor.",
  "oracle.rejected.mismatch": "The content of that file does not match its extension.",
  "oracle.rejected.pdfProtected": "This PDF is protected, the tutor cannot open it.",
  "oracle.rejected.pdfPages": "The tutor cannot count the pages of this PDF.",
  "oracle.rejected.pdfTooManyPages": "This PDF has too many pages.",
  "oracle.error.tooLarge": "That file is too large for the tutor.",
  "oracle.error.notFound": "The tutor does not have this sheet.",
  "oracle.error.rejected": "The tutor did not accept this file.",
  "oracle.error.unavailable": "The tutor is not reachable right now. Please try again in a moment.",
  "oracle.error.network": "No connection to the tutor.",
  "oracle.error.generic": "The upload did not work.",
  "oracle.retry": "Try again",
  "oracle.previous": "Open a previous sheet",
  "oracle.previous.title": "Pick a sheet the tutor already has — no new upload",
  "oracle.previous.heading": "Previous sheets",
  "oracle.previous.loading": "Loading your previous sheets …",
  "oracle.previous.empty": "No sheets yet.",
  "oracle.previous.failed": "Your previous sheets could not be loaded.",
  "oracle.previous.parts": "{count} part(s)",
  "oracle.opening": "Opening the sheet …",

  /* The client flow — order 55. No word about a solution, as for every `oracle.` text. */
  "oracle.host.connect": "Connect to TIHS",
  "oracle.host.connect.title": "Check that the Tutor Intelligence Host is running and open the choice of a sheet",
  "oracle.host.checking": "Connecting to TIHS …",
  "oracle.host.connected": "Connected: {label}",
  "oracle.host.retry": "Try again",
  "oracle.host.unreachable": "The host cannot be reached. Is it running?",
  "oracle.host.notReady": "The host is running but not ready yet.",
  "oracle.host.notTihs": "Something responds at this address, but it is not the tutor's host.",
  "oracle.host.failed": "Connecting to the host did not work.",
  "oracle.host.catalog":
    "The host responds, but its symbol catalog cannot be loaded. This has to be fixed on the host.",
  "oracle.host.blocked":
    "The host is running, but the browser blocks its reply. Open the page at http://localhost:5173, or add {origin} to TIH_CORS_ALLOW_ORIGINS on the host.",
  "oracle.choice.previous": "Existing sheets",
  "oracle.choice.reload": "Reload",
  "oracle.choice.file": "From a file",
  "oracle.choice.markdown": "From Markdown",
  "oracle.choice.sheet": "Sheet: {name}",
  "oracle.upload.cost": "A model reads a file once — that run costs money.",
  "oracle.markdown.label": "Markdown of the sheet",
  "oracle.markdown.placeholder": "## a)\nSolve $2x + 6 = 14$ for $x$.\n\n## b)\n…",
  "oracle.markdown.format":
    "Each part starts with a line “## <label>”, for example “## a)”. Nothing may stand before the first such line; without one, the whole text is one part. Formulas in $…$ or $$…$$.",
  "oracle.markdown.file": "Load a .md file",
  "oracle.markdown.fileLoaded": "Loaded: {name}",
  "oracle.markdown.submit": "Create sheet",
  "oracle.markdown.free": "No model reads it — this costs nothing.",
  "oracle.creating": "Creating the sheet …",
  "oracle.markdown.tooLarge": "The text is too long for the host.",
  "oracle.markdown.notUtf8": "The file is not UTF-8 text.",
  "oracle.markdown.empty": "The text is empty.",
  "oracle.markdown.refused": "The host did not accept the format.",
  "oracle.markdown.textBefore": "There is text before the first line “## <label>”. Nothing may stand there.",
  "oracle.markdown.emptyPart": "A part has no text.",
  "oracle.markdown.labelMissing": "A “##” line has no label.",
  "oracle.markdown.labelRange": "A label is too long or contains control characters.",
  "oracle.markdown.labelRepeated": "Two parts carry the same label.",
  "oracle.markdown.partTooLong": "A part is too long.",
  "oracle.markdown.tooManyParts": "The sheet has too many parts.",
  "oracle.task.title": "Part {label}",
  "oracle.task.show": "Show the task",
  "oracle.task.hide": "Hide the task",
  "oracle.task.print": "Print to Canvas",
  "oracle.task.print.title": "Put this part on the canvas as text and editable formulas",
  "oracle.task.printing": "Printing …",
  "oracle.task.printed": "Printed, with {formulas} formula(s).",
  "oracle.task.printedBroken":
    "Printed. {broken} formula(s) could not be drawn and stand as marked text.",
  "oracle.task.printFailed": "Printing did not work.",
  "oracle.tutor.notConfigured": "The tutor is not set up on the host yet (ElevenLabs key or agent ID).",
  "oracle.tutor.keyRejected": "ElevenLabs refused the host's key.",
  "oracle.tutor.unreachable": "ElevenLabs cannot be reached right now. Please try again in a moment.",
  "oracle.tutor.failed": "The tutor could not be connected.",
  "oracle.tutor.hostOutdated":
    "The host is older than this page: its tutor access does not name the limits of the voice mode. Restart the host with its current version.",

};

const STRINGS: Record<Language, Record<StringKey, string>> = {
  de: GERMAN,
  en: ENGLISH,
};

/**
 * Werte fuer Platzhalter der Form `{name}`.
 *
 * Bewusst minimal: kein Pluralsystem, keine Formatierung. Sobald eine Sprache
 * mit echten Pluralregeln dazukommt, gehoert an diese Stelle `Intl.PluralRules`
 * statt einer weiteren Handregel.
 */
export type TranslateValues = Record<string, string | number>;

export type Translate = (key: StringKey, values?: TranslateValues) => string;

/** Ersetzt `{name}` durch den passenden Wert. Unbekannte Platzhalter bleiben stehen. */
export function interpolate(template: string, values?: TranslateValues): string {
  if (!values) return template;
  return template.replace(/\{(\w+)\}/g, (match, key: string) =>
    key in values ? String(values[key]) : match,
  );
}

export { STRINGS };
