# Die 34 heutigen Klassen — was aus jeder wird

**Erzeugt** von `build.py` aus `classes.py`, nicht von Hand gepflegt.
Grundlage: `themenklassen.json`, Block `altklassen`. `pruefe.py` prueft die
Tabelle gegen `../klassen.json` (P13) und dass `../klassen.json` und
`../symbole.json` dabei unveraendert geblieben sind (P12).

**Dieser Entwurf aendert `../klassen.json` nicht.** Die Tabelle sagt, was bei
einer Uebernahme geschehen wuerde — die Entscheidung darueber trifft Lino.

Jede der 34 Klassen bekommt genau eine Entscheidung:

| Entscheidung | Bedeutung |
|---|---|
| `bleibt` | id und Gegenstand gelten unveraendert weiter |
| `umbenannt` | eine Nachfolgerin unter anderer id |
| `aufgeteilt` | mehrere Nachfolgerinnen |
| `verschmolzen` | eine Nachfolgerin, die eine zweite Altklasse ebenfalls speist |
| `entfaellt` | keine Nachfolgerin auf der Themenachse |

Die Spalte **Symbole** ist der heutige Bestand aus `../symbole.json`; sie steht
hier, weil sie zeigt, wo Notationsvorrat und Unterrichtsvorkommen am weitesten
auseinanderliegen.


## Fachachse — 29 Klassen

| heutige id | Symbole | Entscheidung | Nachfolgerin(nen) | Warum |
|---|---:|---|---|---|
| `grundrechenarten` | 11 | **umbenannt** | `zahlen-und-rechenoperationen` (Zahlen und Rechenoperationen) | Keine Quellzeile nennt die vier Grundrechenarten getrennt von den Zahlen, mit denen gerechnet wird; die Lernbereiche heissen 'Zahlen und Operationen'. Die Nachfolgerin traegt beides. |
| `bruchrechnung` | 7 | **umbenannt** | `bruch-und-dezimalzahlen` (Bruch- und Dezimalzahlen) | Die Quellen fuehren Brueche und Dezimalzahlen als einen Gegenstand ('Brueche, Dezimalzahlen und Prozentsaetze', 'Rationale Zahlen'); der alte Name nennt nur die Haelfte. |
| `potenzen-und-wurzeln` | 7 | **bleibt** | `potenzen-und-wurzeln` (Potenzen und Wurzeln) | 36 Quellzeilen tragen genau diesen Gegenstand, unter genau diesem Namen. |
| `prozent-und-einheiten` | 6 | **aufgeteilt** | `prozent-und-zinsrechnung` (Prozent- und Zinsrechnung), `groessen-und-einheiten` (Größen und Einheiten) | In keiner einzigen Quelle stehen Prozent und Einheiten zusammen. Sie sind zwei starke, getrennte Lernbereiche, und die Zusammenlegung war der Grund, warum diese Klasse mit sechs Symbolen zu den duennsten gehoerte. |
| `zahlenmengen` | 12 | **verschmolzen** | `zahlen-und-rechenoperationen` (Zahlen und Rechenoperationen) | Zahlbereiche kommen in den Quellen nicht als eigener Lernbereich vor, sondern als Reichweite des Rechnens ('Natuerliche Zahlen', 'Ganze Zahlen', 'Das reelle Zahlensystem'). |
| `vergleiche-und-relationen` | 18 | **entfaellt** | — | Keine der 1397 Zeilen benennt Vergleichszeichen als Thema. Gleich, kleiner und groesser kommen in jedem Gebiet vor; das ist eine Eigenschaft von Zeichen, nicht von Aufgaben, und gehoert auf die Notationsachse. |
| `algebra-und-gleichungen` | 22 | **aufgeteilt** | `terme-und-umformungen` (Terme und Umformungen), `gleichungen-und-ungleichungen` (Gleichungen und Ungleichungen) | Die Quellen trennen beides durchgaengig ('Terme und Gleichungen', 'M7 1 Terme mit Variablen' gegen 'M8 6 Lineare Gleichungssysteme'), und eine Aufgabe laesst sich eindeutig trennen: steht ein Gleichheitszeichen mit gesuchter Loesungsmenge da oder nicht. |
| `funktionen` | 15 | **aufgeteilt** | `funktionsbegriff-und-darstellung` (Funktionsbegriff und Darstellung), `lineare-und-quadratische-funktionen` (Lineare und quadratische Funktionen), `polynom-und-rationale-funktionen` (Ganzrationale und gebrochenrationale Funktionen) | 144 A-Zeilen stehen hinter den Funktionen; die Lehrplaene fuehren die Funktionsfamilien einzeln und in fester Reihenfolge. Eine Klasse waere hier das groesste Sammelbecken des Bestands. |
| `exponential-und-logarithmus` | 10 | **umbenannt** | `exponential-und-logarithmusfunktionen` (Exponential- und Logarithmusfunktionen) | Gleicher Gegenstand, aber die Quellen nennen durchweg die Funktionen, nicht die Rechenoperation. |
| `trigonometrie` | 17 | **aufgeteilt** | `trigonometrie-und-dreiecksberechnung` (Trigonometrie und Dreiecksberechnung), `trigonometrische-funktionen` (Trigonometrische Funktionen) | Die Quellen fuehren beides getrennt und teils in verschiedenen Jahrgangsstufen ('Trigonometrie' unter Geometrie, 'Trigonometrische Funktionen' unter Functions). Die Trennfrage ist scharf: steht ein Dreieck in der Aufgabe oder ein Funktionsgraph. |
| `grenzwerte` | 13 | **verschmolzen** | `folgen-reihen-und-grenzwerte` (Folgen, Reihen und Grenzwerte) | Keine Quellzeile nennt Grenzwerte ohne Folgen oder Reihen; in Index B heisst der Gegenstand durchgaengig 'Konvergenz, Grenzwerte und Reihen'. |
| `differentialrechnung` | 16 | **bleibt** | `differentialrechnung` (Differentialrechnung) | 54 Zeilen aus allen drei Indizes, unter genau diesem Namen. |
| `integralrechnung` | 13 | **bleibt** | `integralrechnung` (Integralrechnung) | 22 Zeilen aus allen drei Indizes, unter genau diesem Namen. |
| `folgen-und-reihen` | 13 | **umbenannt** | `folgen-reihen-und-grenzwerte` (Folgen, Reihen und Grenzwerte) | Gleicher Gegenstand, erweitert um die Grenzwerte, die in den Quellen nie allein stehen. |
| `mengenlehre` | 31 | **bleibt** | `mengenlehre` (Mengenlehre) | Bleibt als Gegenstand, aber die Evidenz ist duenn: drei Quellzeilen tragen 31 Symbole. Das ist der staerkste Einzelbefund gegen den heutigen Bestand. |
| `logik` | 25 | **umbenannt** | `logik-und-beweise` (Logik und Beweise) | Der Anzeigetext hiess schon 'Logik und Beweise'; die id zieht nach, und die Quellen nennen Beweisverfahren ausdruecklich. |
| `vektorrechnung` | 18 | **aufgeteilt** | `vektoren-und-geometrie-im-raum` (Vektoren und Geometrie im Raum), `vektorraeume-und-lineare-abbildungen` (Vektorräume und lineare Abbildungen) | In der Schule ist der Vektor ein Pfeil im Anschauungsraum (36 A-Zeilen, Geraden und Ebenen), in der Universitaet ein Element eines Vektorraums (10 B-Zeilen, Basis und Dimension). Es sind zwei Gegenstaende mit verschiedenen Aufgaben. |
| `matrizen-und-determinanten` | 26 | **bleibt** | `matrizen-und-determinanten` (Matrizen und Determinanten) | 12 Zeilen aus allen drei Indizes, unter genau diesem Namen. |
| `geometrie` | 25 | **aufgeteilt** | `figuren-koerper-und-lagebeziehungen` (Figuren, Körper und Lagebeziehungen), `umfang-flaeche-und-volumen` (Umfang, Flächeninhalt und Volumen), `kongruenz-aehnlichkeit-und-abbildungen` (Kongruenz, Ähnlichkeit und Abbildungen), `koordinatengeometrie` (Koordinatengeometrie) | 326 Zeilen, ein Viertel der gesamten Evidenz, haengen an der Geometrie. Eine einzige Klasse dafuer reisst die 15-Prozent-Grenze und traegt Aufgaben, die nichts miteinander zu tun haben. |
| `stochastik` | 27 | **aufgeteilt** | `beschreibende-statistik-und-daten` (Beschreibende Statistik und Daten), `wahrscheinlichkeitsrechnung` (Wahrscheinlichkeitsrechnung), `zufallsgroessen-und-verteilungen` (Zufallsgrößen und Verteilungen), `beurteilende-statistik` (Beurteilende Statistik), `stochastische-prozesse-und-simulation` (Stochastische Prozesse und Simulation) | 196 Zeilen, und die Lehrplaene fuehren Daten, Zufall, Verteilungen und Tests als getrennte Lernbereiche mit eigener Notation. |
| `kombinatorik` | 8 | **bleibt** | `kombinatorik` (Kombinatorik) | Neun Quellzeilen tragen genau diesen Gegenstand. |
| `zahlentheorie` | 13 | **bleibt** | `zahlentheorie` (Zahlentheorie) | Bleibt, ist aber mit einer einzigen Quellzeile die schwaechste Klasse des Entwurfs und traegt deshalb schwach_belegt. |
| `komplexe-zahlen` | 10 | **bleibt** | `komplexe-zahlen` (Komplexe Zahlen) | Sieben Zeilen aus allen drei Indizes. Die Funktionentheorie ist davon getrennt, weil die Quellen sie trennen. |
| `vektoranalysis` | 14 | **bleibt** | `vektoranalysis` (Vektoranalysis) | Fuenf Zeilen aus allen drei Indizes, unter genau diesem Namen. |
| `abstrakte-algebra` | 24 | **umbenannt** | `algebraische-strukturen` (Algebraische Strukturen) | Die Quellen nennen den Gegenstand bei seinen Objekten ('Gruppen, Ringe und Koerper', 'Algebraische Strukturen'), nie 'abstrakte Algebra'. |
| `topologie-und-analysis` | 20 | **umbenannt** | `analytische-grundlagen-und-raeume` (Grundlagen der Analysis und Räume) | Was die Quellen tragen, sind Axiome, Vollstaendigkeit, metrische und normierte Raeume. Topologie als eigener Gegenstand kommt in keiner der 1397 Zeilen vor; der Name versprach mehr als die Evidenz hergibt. |
| `numerik` | 19 | **aufgeteilt** | `numerische-verfahren` (Numerische Verfahren), `fehler-und-genauigkeit` (Fehler und Genauigkeit), `algorithmen-und-rechnereinsatz` (Algorithmen und Rechnereinsatz) | Index B und C fuehren Verfahren, Fehlerrechnung und Rechnereinsatz als getrennte Module; die Optimierung kommt als eigene Klasse hinzu, weil Kreyszig sie als eigenes Kapitel fuehrt. |
| `griechische-buchstaben` | 44 | **entfaellt** | — | Benennt kein Thema. Ein griechischer Buchstabe kommt in der Trigonometrie, in der Stochastik und in der Mechanik vor; auf der Themenachse behauptet er ein Gebiet, das er nicht hat. Gehoert auf die Notationsachse. |
| `notation-und-struktur` | 51 | **entfaellt** | — | Dasselbe, und mit 51 Eintraegen der groesste Posten des heutigen Bestands. Klammern und Indizes sind Schreibweise, kein Gegenstand. Gehoert auf die Notationsachse. |

## Stufenachse — 5 Klassen

Diese fuenf liegen nicht auf der Themenachse. Auftrag 42 haelt die Stufe als eigene Dimension fest und entscheidet **S-2 nicht**; der Entwurf liefert je Themenklasse nur die Stufenwerte, die in ihren Quellzeilen stehen.

| heutige id | Symbole | Entscheidung | Nachfolgerin(nen) | Warum |
|---|---:|---|---|---|
| `stufe-unterstufe` | 25 | **bleibt** | — | Liegt auf der Stufenachse. Dieser Entwurf ist stufenfrei und entscheidet S-2 nicht; er liefert nur die Stufenwerte je Klasse. |
| `stufe-mittelstufe` | 44 | **bleibt** | — | Liegt auf der Stufenachse, siehe stufe-unterstufe. |
| `stufe-oberstufe` | 94 | **bleibt** | — | Liegt auf der Stufenachse, siehe stufe-unterstufe. |
| `stufe-grundstudium` | 104 | **bleibt** | — | Liegt auf der Stufenachse, siehe stufe-unterstufe. |
| `stufe-hoehere-mathematik` | 53 | **bleibt** | — | Liegt auf der Stufenachse, siehe stufe-unterstufe. |

## Neue Klassen ohne Vorgaengerin — 12

Sie stehen fuer Gegenstaende, die in den Quellen vorkommen und im heutigen Bestand keine Klasse haben.

| id | Label | Belege |
|---|---|---:|
| `differentialgleichungen` | Differentialgleichungen | 16 |
| `eigenwerte-und-normalformen` | Eigenwerte und Normalformen | 6 |
| `finanzmathematik` | Finanzmathematik | 10 |
| `funktionentheorie` | Funktionentheorie | 4 |
| `graphen-und-diskrete-strukturen` | Graphen und diskrete Strukturen | 4 |
| `integraltransformationen` | Integraltransformationen | 4 |
| `lineare-gleichungssysteme` | Lineare Gleichungssysteme | 16 |
| `mechanik-und-bewegung` | Mechanik und Bewegung | 6 |
| `mehrdimensionale-analysis` | Mehrdimensionale Analysis | 4 |
| `optimierung` | Optimierung | 1 |
| `skalarprodukt-und-bilinearformen` | Skalarprodukt und Bilinearformen | 5 |
| `verhaeltnis-und-proportionalitaet` | Verhältnis und Proportionalität | 18 |
