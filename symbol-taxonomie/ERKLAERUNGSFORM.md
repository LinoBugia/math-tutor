# Die Form einer Symbolerklärung

**Festgelegt am 2026-09-21** von Lino (didaktisch) und dem Architekten (Form).
Sie gilt für alle Symbole und wird in Auftrag 48 umgesetzt. **Sie hinterher zu
ändern kostet 320 Texte** — deshalb steht sie hier und nicht im Auftrag.

Heutiger Stand, gemessen: Median **100 Zeichen**, längste **168**. Ein bis zwei
Sätze, keine Sprechweise, kein gerendertes Beispiel. Das Popup rendert seit
Auftrag 40 Markdown und hat Platz.

---

## Der Grundsatz

> **Die Erklärung beginnt auf dem Niveau des Symbols und reicht nach oben —
> nie umgekehrt.**

Ein Zeichen aus der Unterstufe wird einfach erklärt **und** zeigt am Ende, wo
es einem in der höheren Mathematik wieder begegnet. Ein Zeichen aus der
höheren Mathematik bekommt trotzdem eine **erste Zeile, die ein Schüler
versteht** — die Tiefe steht im Absatz darunter, nicht in der ersten Zeile.

Daraus folgt die Regel, die am häufigsten gebrochen wird:

> **Kein Symbol wird mit sich selbst erklärt.** „Das Integral ist ein Integral
> über…" ist keine erste Zeile. Wer den Namen des Symbols braucht, um es zu
> erklären, hat es nicht erklärt.

Und ausdrücklich **keine Varianten je Schülerstufe**. Nicht aus Sparsamkeit:
Es gibt keinen Mechanismus, der eine Stufe auswählt — der Host kennt kein
Schülerprofil, die Stufenangabe hängt am *Symbol*, nicht am Lernenden. Fünf
Texte je Symbol wären 1600 Texte ohne Abnehmer. **Die Schichtung erledigt die
Stufenarbeit: Der Leser hört auf, wenn er genug hat.**

## Die Teile

| # | Teil | Pflicht? |
|---|---|---|
| 1 | **Die eine Zeile**, fett | immer |
| 2 | **Gesprochen** | **immer** |
| 3 | **Das Beispiel**, gerendert | immer |
| 4 | **Der Absatz** | immer |
| 5 | **Weiter oben** | wo es etwas gibt |
| 6 | **Nicht verwechseln mit** | **nur wo es wirklich eine Verwechslung gibt** |
| 7 | **Kommt vor in** | immer (aus den Themenklassen) |

### 1 — Die eine Zeile

Was das Zeichen ist, in der einfachsten wahren Fassung. Kein Fachwort, das
nicht im selben Satz miterklärt wird. Sie steht für den, der schnell
nachsieht und weiterschreiben will.

### 2 — Gesprochen · der wichtigste neue Teil

**Wie ein Lehrer es vorliest — im Zusammenhang, nicht als Zeichenname.**

Nicht „Integralzeichen", sondern **„Integral von a bis b über f von x d x"**.
Nicht „Indexzeichen", sondern **„x Index i"**.

Der Grund ist nicht Vollständigkeit, sondern dein Produkt: **Der Tutor redet.**
Ein Zeichen, dessen Sprechweise nirgends festliegt, wird jedes Mal anders
vorgelesen — und der Schüler kann es nicht zurücksagen. Zwei verschiedene
Wörter für dasselbe Zeichen brechen das Gespräch.

Gibt es mehrere übliche Sprechweisen, steht die **gebräuchlichste zuerst**, die
andere dahinter: *„a durch b", auch „a geteilt durch b"*. Der Tutor benutzt die
erste; der Schüler darf die zweite sagen, ohne korrigiert zu werden.

### 3 — Das Beispiel

Eine **echte, gerenderte Formel**, keine Prosa. So klein wie möglich, damit man
das Zeichen *in Benutzung* sieht und nicht allein.

### 4 — Der Absatz

Hier ist der Platz. Warum das Zeichen so aussieht, was es wirklich tut, worauf
man achten muss. Herkunft ist erlaubt und oft das Beste daran — „ein
langgezogenes S für Summe" bleibt hängen, „das Integralzeichen" nicht.

### 5 — Weiter oben

Bei einfachen Zeichen die Leiter nach oben: wo dir **dasselbe Zeichen** später
wieder begegnet und was dann gleich bleibt. Das ist die Antwort auf Linos
Punkt — die Erklärung von `+` soll auch für jemanden taugen, der Vektoren
addiert.

Wo es keine Leiter gibt, entfällt der Teil. Nichts erfinden, damit ein Feld
voll wird.

### 6 — Nicht verwechseln mit

**Nur, wo es wirklich eine Verwechslung gibt** — ∈ gegen ⊂, ≡ gegen =, `dx`
als Zeichen gegen `dx` als Faktor. Diese Zeile ist der Teil, der am meisten
Unterricht spart, und genau deshalb verliert sie ihren Wert, wenn sie überall
steht. Kein Pflichtfeld, keine Quote.

**Nachgehalten wird sie trotzdem:** Der Bericht zu 48 nennt, bei wie vielen der
320 sie steht. Fünf wäre zu zaghaft, dreihundert wäre erzwungen. Die Zahl ist
kein Kriterium, sondern etwas, das man ansieht.

### 7 — Kommt vor in

Die Themenklassen aus Auftrag 42, nicht frei getippt.

---

## Zwei ausgeschriebene Beispiele

### Ein einfaches Zeichen — das nach oben reicht

> ### Pluszeichen
> **Verbindet zwei Zahlen zu ihrer Summe.**
>
> *Gesprochen:* „plus", im Satz „drei plus vier"
>
> $$3 + 4 = 7$$
>
> Es steht für das Zusammenzählen. Vor einer einzelnen Zahl heißt es, dass sie
> positiv ist — meistens schreibt man das nicht hin, weil es ohnehin gilt.
>
> **Weiter oben:** Dasselbe Zeichen steht später zwischen Dingen, die keine
> Zahlen mehr sind — zwischen Vektoren, Matrizen oder Funktionen. Es bedeutet
> dort immer noch dasselbe: *nimm zwei Dinge derselben Art und lege sie
> zusammen.* Was sich ändert, ist nur, was „zusammenlegen" für diese Art
> bedeutet.
>
> *Kommt vor in:* Zahlen und Rechenoperationen

### Ein schweres Zeichen — dessen erste Zeile trotzdem einfach ist

> ### Elementzeichen
> **Sagt, dass ein Ding zu einer Sammlung gehört.**
>
> *Gesprochen:* „ist Element von", im Satz „drei ist Element von N"
>
> $$3 \in \mathbb{N}$$
>
> Links steht ein einzelnes Ding, rechts eine Menge. Das Zeichen ist ein
> stilisiertes griechisches Epsilon — von *estí*, „ist". Es sagt nichts
> darüber, wie viele Dinge in der Menge sind, nur dass dieses eine dabei ist.
>
> **Nicht verwechseln mit** ⊂: Das steht zwischen **zwei Mengen** und heißt,
> dass die eine ganz in der anderen liegt. $3 \in \mathbb{N}$ ist richtig,
> $3 \subset \mathbb{N}$ ist falsch — und $\{3\} \subset \mathbb{N}$ ist wieder
> richtig. Links vom ∈ steht ein Ding, links vom ⊂ steht eine Menge.
>
> *Kommt vor in:* Mengen und Abbildungen

---

## Was mechanisch geprüft wird

Bei 320 Texten ist die Gefahr nicht der Fehler, sondern die **Gleichförmigkeit**.
Jede dieser Prüfungen muss rot werden können, und das wird vorgeführt:

1. **Pflichtteile vorhanden** — 1, 2, 3, 4, 7 in jedem Eintrag, in beiden
   Sprachen.
2. **Keine Zirkelerklärung** — die erste Zeile benutzt den Namen des Symbols
   nicht als sein eigenes Erklärungswort.
3. **Die Sprechweise ist nicht das Label.** „Pluszeichen: gesprochen
   Pluszeichen" ist kein Eintrag.
4. **Das Beispiel parst** — KaTeX liest es ohne Fehler, und es enthält das
   Zeichen, um das es geht.
5. **Ähnlichkeit.** Zwei Erklärungen, die sich nur im Symbolnamen
   unterscheiden, sind ein **Befund**, kein Stilproblem. Das ist die wichtigste
   der sechs.
6. **Jede genannte Themenklasse existiert.**

Dazu Längenrahmen — eine Untergrenze, damit niemand „Ein Bruch." schreibt, und
eine Obergrenze, damit das Popup lesbar bleibt.

## Beide Sprachen

`de` und `en`, wie heute. Das Englische ist **dieselbe Erklärung**, nicht eine
Wort-für-Wort-Übersetzung: Die Sprechweise ist im Englischen eine andere
(„the integral from a to b of f of x d x"), und ein Verwechslungspaar kann dort
ein anderes sein. Die Prüfungen laufen über beide Sprachen.
