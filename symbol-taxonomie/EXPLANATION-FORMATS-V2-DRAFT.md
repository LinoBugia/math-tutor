# Entwurf: fünf Formen einer Symbolerklärung

**Status:** Entwurf aus Auftrag 48a. Diese Datei steht neben
`ERKLAERUNGSFORM.md` und ersetzt sie nicht. Erst Linos Urteil entscheidet, ob
aus dem Entwurf eine Vorgabe wird.

## 1. Drei unabhängige Achsen

Eine Erklärung hat drei verschiedene Einordnungen:

1. **Thema:** alle Blattklassen mit `art: fach` aus den unveränderten
   `class_ids` des Symbols;
2. **Stufe:** die eine Klasse mit `axis: stufe` aus denselben `class_ids`;
3. **Form:** das redaktionell gewählte `explanation_kind`.

Thema und Stufe werden nicht in einem Erklärungseintrag gespeichert. Der
Renderer liest sie aus `symbole-v3.json` und `klassen-v2.json`. Dadurch kann
weder ein frei getippter Themenname noch eine zweite Stufenangabe von der
Klassifikation wegdriften. Die Form folgt ebenfalls nicht automatisch aus
Thema oder Stufe: Ein bestimmtes Integral ist `structure`, fachlich
Integralrechnung und auf `stufe-oberstufe`.

Die erste Aussage setzt nur das Vorwissen der abgeleiteten Stufe voraus. Es
gibt weiterhin keine Stufenvarianten je Symbol.

## 2. Gemeinsamer sichtbarer Kern

Jede Sprache hat genau zwei gemeinsame sichtbare Pflichtteile:

- `summary`: ein ruhiger Einstieg, der die zentrale Bedeutung nennt;
- `example_latex`: ein kleines, gerendertes Beispiel.

Danach folgt genau ein typabhängiger Block. Es gibt kein allgemeines
`detail`-Feld und keine Pflicht, jede Karte auf dieselbe Länge zu bringen.
Optionale Quereigenschaften dürfen als `notes` mit den genau benannten Feldern
`ambiguity`, `variants`, `confusion` oder `later_use` hinzukommen. Sie ändern
den Primärtyp nicht.

## 3. Die fünf Verträge

### `operator` — Was kommt hinein, was geschieht, was kommt heraus?

Pflichtblock `operator`:

- `inputs`: die Eingaben und ihre Rollen;
- `operation`: die ausgeführte Handlung;
- `output`: das Ergebnis und seine Rolle.

Der Vertrag eignet sich für eine Rechenhandlung oder Funktion. Er ist falsch,
wenn der Ausdruck hauptsächlich eine prüfbare Behauptung zwischen zwei Seiten
formuliert.

### `relation` — Was wird behauptet, und wann stimmt es?

Pflichtblock `relation`:

- `left_role`: was links stehen darf;
- `right_role`: was rechts stehen darf;
- `claim`: die Behauptung zwischen beiden Seiten;
- `truth_condition`: die Bedingung, unter der die Aussage wahr ist.

Der Vertrag liefert keinen neuen Ergebniswert. Er erklärt eine Aussage, die
wahr oder falsch sein kann.

### `structure` — Welche Teile und Plätze bilden den Ausdruck?

Pflichtblock `structure`:

- `layout`: die räumliche Gesamtanordnung;
- `parts`: zwei bis acht benannte Teile mit `slot`, sichtbarem `marker` und
  `role`;
- `composition`: wie die Teile gemeinsam die Bedeutung des Ganzen bestimmen.

Dieser Vertrag ist für einen mehrteiligen Ausdruck. Beim bestimmten Integral
sind untere Grenze, obere Grenze, Integrand und Differential nicht bloß
Beispiele, sondern die Anatomie des Ausdrucks.

### `modifier` — Wo sitzt die Schreibweise, und was verändert sie?

Pflichtblock `modifier`:

- `position`: die Lage relativ zum Grundausdruck;
- `base`: der unveränderte Grundausdruck;
- `effect`: die durch den Modifikator bewirkte Unterscheidung oder Änderung.

Der Vertrag gilt, wenn ein angehängtes, aufgesetztes oder untergesetztes
Zeichen einen Grundausdruck modifiziert. Er ist kein verkürzter
`structure`-Vertrag: Er braucht genau eine erkennbare Basis und eine daran
angebrachte Änderung.

### `named_symbol` — Was bezeichnet das Schriftbild?

Pflichtblock `named_symbol`:

- `identity`: Name oder Identität des Schriftbilds;
- `meaning_rule`: ob die Bedeutung feststeht oder aus dem Kontext kommt;
- `contexts`: ein bis fünf Beispiele mit `context` und `meaning`. Bei einer
  festen Bedeutung genügt ein Kontext; weitere werden nicht erfunden.

Dieser Vertrag beschreibt ein benanntes Zeichen oder Objekt, das selbst weder
rechnet noch eine Relation behauptet. Bei Zeta ist der Name fest, seine
mathematische Bedeutung jedoch kontextabhängig.

## 4. Prüffähiger Entscheidungsweg

Die Fragen werden in dieser Reihenfolge gestellt:

Zuerst ist der Gegenstand festzulegen: das isolierte Zeichen, eine Anfügung
an eine Basis oder das vollständige Ausdrucksschema. Maßgeblich sind das
vorhandene `latex` und die Symbol-ID, nicht ein beliebig gewählter Ausschnitt
des Beispiels. Sonst würde das Gleichheitszeichen im Beispiel `3+4=7` aus Plus
irrtümlich eine Relation machen.

1. Ist der Gegenstand ein vollständiges Schema mit mehreren eigenständigen
   Plätzen, deren Belegung man kennen muss, um es zu benutzen? Dann `structure`.
   Ein bloßer Grundausdruck mit **einer** angefügten Kennung zählt nicht dazu.
2. Ist der Gegenstand genau eine Anfügung an eine erkennbare Basis, und trägt
   ihre relative Position die Änderung? Dann `modifier`.
3. Formuliert das Zeichen zwischen Rollen eine Aussage, die wahr oder falsch
   sein kann? Dann `relation`.
4. Nimmt es Eingaben, führt eine Handlung aus und liefert ein Ergebnis? Dann
   `operator`.
5. Bezeichnet das Schriftbild vor allem ein benanntes Objekt oder einen
   kontextabhängigen Namen? Dann `named_symbol`.

Die Vorrangregel trennt die typischen Grenzfälle:

- Ein einzelner Index an `x` ist `modifier`; Grenzen, Integrand und
  Differential eines Integrals bilden gemeinsam eine `structure`. Das
  vollständige Integralschema hat Vorrang vor der ebenfalls möglichen
  Beschreibung seiner Rechenwirkung.
- `a+b` erzeugt durch eine Operation einen Wert; `a\in M` behauptet eine
  Zugehörigkeit und hat einen Wahrheitswert.

Im Zweifel muss ein Autor alle Pflichtfelder des bevorzugten Typs ohne
Erfindung ausfüllen können und die Wahl in `format_reason` begründen. Bleiben
zwei Typen gleich stark, wird der Eintrag redaktionell angehalten. Es werden
keine Mehrfachtypen vergeben; optionale Notizen fangen Varianten und
Verwechslungen auf.

## 5. Der getrennte Sprachvertrag

`speech` liegt neben dem sichtbaren Inhalt. Eine Oberfläche darf ihn für den
Tutor oder eine Aussprachehilfe verwenden, muss ihn aber nicht als Absatz auf
jeder Karte anzeigen. Jede Sprache hat genau einen der folgenden vier Modi.

### `name`

Für einen stabilen Zeichennamen wie „Zeta“. Pflicht sind `primary`, getrennte
`alternatives` und ein `test` aus LaTeX und erwarteter Aussprache. Ein Name
enthält keine Rollenplatzhalter.

### `pattern`

Für ein allgemeines Lesemuster. `primary` enthält benannte Platzhalter wie
`{left}` und `{right}`. `roles` erklärt genau diese Rollen. Der `test` hält
LaTeX, konkrete Rollenwerte und den daraus gesprochenen Beispielsatz getrennt.
Damit kann „drei plus vier“ nicht versehentlich als allgemeines Muster gelten.

### `contextual`

Für Schreibweisen, deren Lesart vom mathematischen Zusammenhang abhängt.
`readings` enthält mindestens zwei Fälle mit `when`, `primary`, `roles` und
`alternatives`; `tests` belegt jeden Fall. Eine Lesart ohne Rollen verhält sich
wie ein Name, eine mit Rollen wie ein Muster, aber der Datensatz sagt
ausdrücklich, warum die Auswahl kontextabhängig ist.

### `silent`

Für rein typografische Zeichen. `primary` ist `null`, `alternatives` ist leer
und die erwartete Aussprache im `test` ist die leere Zeichenkette. Die
Testfixture `abstand-duenn` belegt diesen Fall; sie ist kein sechster sichtbarer
Probeeintrag. Bei `a\,b` gilt die leere Aussprache ausschließlich für den
Abstand, nicht für die angrenzenden Buchstaben. Ebenso bezieht sich `name`
bei Zeta auf den Buchstaben: Eine vollständige Funktion `ζ(s)` muss zusätzlich
als Funktionsanwendung gelesen werden. Das erfindet keinen zweiten Symbolnamen.

## 6. Sprachstruktur in Kurzform

```json
{
  "mode": "pattern",
  "primary": "{left} plus {right}",
  "alternatives": [],
  "roles": {
    "left": "linker Summand",
    "right": "rechter Summand"
  },
  "test": {
    "latex": "3+4",
    "values": {"left": "drei", "right": "vier"},
    "spoken": "drei plus vier"
  }
}
```

Primäre Lesart, Alternativen, Rollen und Prüfbeispiel sind damit vier getrennte
Aussagen. Für `contextual` stehen entsprechend mehrere Lesarten und Tests; für
`silent` gibt es bewusst keinen auszusprechenden Text.

## 7. Vorläufige Längengrenzen

Es gibt keine globale Mindestlänge. Jedes Pflichtfeld muss lediglich nichtleer
sein. Die folgenden Obergrenzen verhindern versehentlich eingefügte Absätze,
sind aber noch kein endgültiger Vertrag für 320 Symbole:

- `summary`: höchstens 180 Zeichen;
- `example_latex`: höchstens 200 Zeichen;
- einzelne erklärende Textfelder und optionale Notizen: höchstens 320 Zeichen;
- `format_reason`: höchstens 360 Zeichen und ein bis zwei Sätze;
- zwei bis acht Strukturteile, ein bis fünf Kontexte;
- Sprachmuster, Rollenbeschreibungen und Testwerte: je höchstens 240 Zeichen.

Diese Zahlen werden in `BERICHT-48a.md` den tatsächlichen Messwerten der fünf
Einträge gegenübergestellt. Erst eine größere Probe kann sie bestätigen oder
ändern.

Pflichtteilprüfung und exakte Feldmengen laufen in beiden Sprachen, auch in
verschachtelten Teilen. Die vier Plätze der Integralprobe müssen vorhanden
sein; in de/en stehen dieselben `slot`-IDs und Marker. Klartextfelder erlauben
keine HTML- oder Markdownsteuerung. Formeln werden mit dem installierten
KaTeX geprüft. Der Validator beweist Struktur und Renderbarkeit, nicht die
didaktische Richtigkeit eines beliebigen Textes: Diese entscheidet Lino.

## 8. Entwurfsgrenze

`explanation-format-prototype.json` enthält genau die fünf sichtbaren
Probeeinträge. Es ist weder ein Erklärungskatalog noch ein neues Stammdaten-
schema. `sample-48a.html` ist die Entscheidungsoberfläche: links steht die
unveränderte `structured-v1`-Fassung, rechts der jeweilige neue Vertrag. V3 und
`ERKLAERUNGSFORM.md` bleiben bis zu Linos Urteil zeichengleich.
