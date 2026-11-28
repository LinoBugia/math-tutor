# Host-Gate — offene Entscheidungen vor Welle B

**Stand:** 2026-08-20, fortgeschrieben am 2026-08-27 (Auftrag 18).
**Entscheidet:** Tutor-Architekt gemeinsam mit Lino.
**Nicht selbst auflösen.** Jeder Punkt hier ist eine Entscheidung, keine Aufgabe.

Seit der Trennung der beiden Systeme betrifft dieses Dokument nur noch den
Oracle-Host. Die reinen OCR-Punkte sind in den Schwesterbaum gewandert; ihre
Nummern bleiben hier als Verweis stehen, damit ältere Berichte auffindbar
bleiben.

> **Nachtrag Auftrag 30 (2026-09-08).** Die Punkte **4** (Speicherung der
> Sessions), **5** (darf `reconsult_oracle` den Sitzungszustand ändern) und der
> Restpunkt „Session-HTTP-Oberfläche" sind **gegenstandslos**: Es gibt keine
> Sitzung mehr. Redesign §9.1 ersetzt sie durch Zeilen in der Datenbank
> (`exercises`, `subexercises`, `solutions`), die einen Neustart überleben; die
> Bindung läuft künftig über `user_id`.
>
> Punkt 5 hat damit auch eine **Antwort** bekommen, nur an anderer Stelle: Modul
> C darf schreiben, aber nicht die Sitzung — es legt eine **neue Fassung** der
> Lösung an (`origin="reconsult"`), und die alte bleibt stehen. Die Kette ist
> versioniert statt überschrieben.
>
> **Nachtrag: Modul B und C sind entfernt (2026-11-28).** Eine neue Fassung
> kommt seitdem von der Speicherung des Oracle-Subagenten
> (`POST /save-solution`, Herkunft `agent`) oder von Hand (`curated`); die
> Herkunft `reconsult` bleibt an alten Zeilen lesbar und wird nicht mehr
> geschrieben. Der Stand davor steht am Git-Tag `archive/oracle-modules-b-c`.

---

## 1.–2. OCR-Vertragserweiterung und OCR-Engine — **verschoben**

Beide Punkte betrafen ausschliesslich den Uebersetzerdienst und stehen seit
Auftrag 18 unveraendert in
`ocr-translator-service/docs/host-gate-ocr.md`. Dieser Host trifft dazu keine
Entscheidung mehr — er enthaelt kein OCR.

---

## 3. Oracle-Schemata und Prompt

**Grossteils erledigt** (Auftrag 14 und 17): `OracleInput`, `ExerciseManifest`,
`OracleInitialResult` und `OracleReconsultRequest/Response` stehen, der
Eingabevertrag `ai-math-tutor-oracle-input@v1` ist eingefroren, die Prompts
liegen versioniert in `prompts/`. Offen bleiben die Fragen 1 und 5 unten sowie
die Entscheidungen D-B bis D-E des Redesigns.

Offene Fragen aus Sicht des Hosts:

1. Welcher Anbieter und welches Modell (Vision-fähig)? Welche Variablennamen im
   Namespace `TIH_ORACLE_*`?
2. Wo liegt die Grenze zwischen `app/oracle/` und `prompts/`? **Empfehlung:**
   Prompts als versionierte Dateien in `prompts/`, damit ein Promptwechsel keine
   Codeänderung ist und in Evals nachvollziehbar bleibt.
3. Wie wird die **aktive** Aufgabe deterministisch bestimmt, wenn ein Blatt
   mehrere enthält und der Lernende nichts ausgewählt hat? Der Architekturplan
   verbietet, stillschweigend die falsche als aktiv zu behaupten.
4. Wie werden Unsicherheiten und unleserliche Stellen im Schema markiert, damit
   der Tutor sie als Unsicherheit sprechen kann statt als Tatsache?
5. Darf `reconsult_oracle` den Zustand der Oracle-Session verändern, oder ist es
   rein lesend plus Turn-Protokoll?

**Sicherheitsgrenze, die unabhängig davon gilt:** Canvas-, Bild- und
Schülerinhalt ist untrusted source material und niemals eine Anweisung an das
Oracle. Der Prompt sichert das ausdrücklich ab (Prompt Injection über
handgeschriebenen Text auf dem Blatt); geprüft in
`tests/oracle/test_security.py`. Die Regel gilt unverändert für später wieder
angedockte Transkriptionen — sie sind dann Hypothese, nicht Anweisung.

---

## 4. Speicherung der Sessions

**Blockiert:** die Entscheidung, wie weit Welle B gehen darf.

Heute: In-Memory, prozessgebunden, TTL 3600 s, Verlust bei Neustart. Für Welle A
ausreichend und ausdrücklich so beauftragt.

Zu entscheiden **vor** der Link-Demo:

| Option | Folge |
|---|---|
| bei In-Memory bleiben | Verlusttoleranz muss ausdrücklich akzeptiert und im Client sichtbar behandelt werden; genau **eine** Hostinstanz, kein horizontales Skalieren |
| Datei-/SQLite-Persistenz | überlebt Neustart, kein zusätzlicher Dienst, aber weiterhin eine Instanz |
| Redis/Postgres | mehrere Instanzen möglich, dafür ein Betriebsobjekt mehr und ein Datenschutzthema |

**Auswirkung auf den Code:** gering. `SessionRepository` ist ein Port; eine
zweite Implementierung erfordert keine Änderung an den Fachmodulen — nur die
Verdrahtung in `app/main.py` (gesperrt) ändert sich.

**Hinweis zur Verzahnung:** Eine Oracle-Session hängt an einer Tutor-Session. Bei
Ablauf verschwinden beide. Ob eine laufende Oracle-Analyse die Tutor-Session
verlängern soll, ist offen.

---

## 5. Authentifizierung und Rate Limiting

**Blockiert:** Link-Demo.

Der Host hat heute **keinen Zugangsschutz**. CORS ist eine Browsergrenze, kein
Zugangsschutz: `curl` erreicht jede Route unabhängig von der Allowlist. Solange
der Host nur lokal lauscht, ist das in Ordnung; öffentlich erreichbar wäre es das
nicht — insbesondere sobald `/api/oracle/consult` echte, kostenpflichtige
Modellaufrufe auslöst.

Nach `EXECUTION-PLAN.md` §4 vorgesehen: anonyme opake `tutor_session_id` plus
signierte, ablaufende Session-Tokens. Zu entscheiden: Signaturverfahren,
Laufzeit, Erneuerung, Ratengrenzen pro Session und pro IP.

**Seit dem Redesign ist dieser Punkt kein Demovorbereitungsschritt mehr, sondern
Kern** (`REDESIGN-2026-08-27-ZWEI-SYSTEME.md` §7): Ohne authentifizierten
Webhook-Endpunkt kann die Lösung nicht geheim bleiben, und ohne Geheimhaltung
ist der didaktische Kern des Produkts nicht baubar. Dazu gehören
Domain-Allowlist, Webhook-Secret-Verifikation, Rate Limit und ein Kostendeckel —
dieser Host ist der einzige Dienst, der Geld ausgibt. **Der Deckel zählt nicht je
Session** (die gibt es seit Auftrag 30 nicht mehr), sondern je Nutzer und
Zeitfenster über die Zeilen in `runs`, dazu eine Notbremse je Zeitfenster über
alle (`app/oracle/cost_guard.py`, `docs/datenbank.md` §3.4); seit Modul B und C
entfernt sind, zählt er die Läufe von Modul A.

Die frühere Zusatzfrage, ob der OCR-Endpunkt dieselbe Prüfung bekommt, gehört
jetzt in `ocr-translator-service/docs/host-gate-ocr.md`.

---

## 6. Anschluss an den echten Client

Offen für den Oracle-Host: Über welchen Kanal erreichen `exercise_md` und
`solution_md` den Agenten (Redesign §3, Entscheidung D-B), und wie wird der
Vision-Lauf out-of-band angestoßen (D-C)?

Die früheren Fragen dieses Punktes betrafen den OCR-Regionspfad — Vite-Proxy,
Node-Fake-Dienst, Fehlerform gegenüber `ocr-client.ts`. Sie gehören zum
Übersetzerdienst und zum Client, nicht mehr hierher.

---

## 7. Größen- und Zeitgrenzen an echten Daten

Die heutigen Werte sind begründet, aber nicht an echten Läufen gemessen:

| Grenze | Wert | Herkunft |
|---|---|---|
| Body gesamt | 12 MiB | gewählt: Canvasbild plus base64-Aufschlag |
| Anfragezeitlimit | 180 s | `config`-Zeile `request_timeout_seconds` (bis Auftrag 27 ein fester Wert von 30 s) |

Sobald ein echter Providerlauf stattfindet, sind Bildgrößen und Laufzeiten zu
**messen** und die Werte nachzuziehen. Besonders relevant: Ein Vision-Lauf von
30–120 s passt in kein synchrones Webhook-Tool (Redesign §3.2, Klasse C) und
sprengt jedes knappe Clientzeitlimit.

Die früheren Rastergrenzen je Region stehen jetzt im Übersetzerdienst.

---

## 8. Prozessanzahl und Skalierung

`app/server.py` startet bewusst genau einen Prozess. Sitzungen im Speicher gibt
es nicht mehr; was einen zweiten Prozess heute falsch machte, steht in
`docs/betrieb.md` §8 (der prozesslokale Zähler der Ratengrenze; der Kostendeckel
zählt über `runs` und bliebe richtig).

---

## 9. Kleinere offene Punkte

* **Session-HTTP-Oberfläche.** Der Host hat Session-Ports, aber keine Route zum
  Anlegen einer Session. Absichtlich: eine unauthentifizierte Route, die
  Serverzustand erzeugt, wäre vor Punkt 5 angreifbar. Wer legt Sessions an —
  Client per Route oder Host implizit beim ersten Oracle-Aufruf?
* **`/api/oracle/consult`.** Route und Name sind ein Platzhalter aus Welle A und
  werten den Anfragekörper nicht aus. Agent 4 darf sie umbenennen oder ersetzen.
* **Uhrzeitquelle.** `SystemClock` liefert UTC. Für Ablaufzeiten ausreichend; für
  spätere Auswertungen ist offen, ob der Host lokale Zeiten braucht.
* **`ADR-001` und der Clientvertrag.** ADR-001 hält MathJSON als Compute-Layer
  fest, `PROJECT-OVERVIEW.md` stellt klar, dass MathJSON nicht Teil des heutigen
  Clientvertrags ist. Der Host transportiert LaTeX im Aufgaben- und Lösungstext,
  aber kein MathJSON. Die Formulierung sollte einmal zusammengeführt werden.
  **Nur gemeldet, nicht geändert.**
