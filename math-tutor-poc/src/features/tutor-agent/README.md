# M4a — ElevenLabs-Agent mit Dirty-Canvas-Marker

Stand: Folgeauftrag `11-m4a-dirty-context-marker-protocol.md`.
Vorgänger: `07-m4a-agent-context-refresh-spike.md` (jeder Turn rief das Tool) und
`10-m4a-chat-agent-integration-contract.md` (Anschluss an die Chat-Surface).

Beweist die Mechanik, nicht das Produkt: WebRTC, serverseitiger Token, ein interner
Marker im Userturn, ein blockierendes Client Tool, das **nur wartet**.

**Kein OCR, kein Oracle, keine Persistenz.** Der Canvas wird nicht angefasst.

## Starting it (since order 55)

Two processes — the Tutor Intelligence Host and the client's dev server — and
your browser:

```bash
# in tutor-intelligence-host/ — see its docs/betrieb.md, §4.1 and §10
python -m app.server                 # the host, http://127.0.0.1:8080
# in math-tutor-poc/
npm run dev                          # Vite, http://localhost:5173
```

Then open `http://localhost:5173/agent-demo.html`.

**The access to a conversation comes from the host** (`GET /api/tutor/token`,
with `?mode=text` a signed WebSocket URL, with `?mode=voice` a WebRTC conversation
token — order 54c). The local token service of this tree (`npm run agent:token`,
port 5373, with its own `tutor-agent-server/.env`) was removed in order 55: the
ElevenLabs key and the agent id are set once, per instance, in the host's admin
console (`tutor-intelligence-host/docs/betrieb.md` §10.2) and never reach the
browser. Without them the host refuses the access with `503
provider_not_configured`, and the chat says the tutor is not set up yet — it
never shows a key or a name.

**Two modes since order 56** (`voiceMode.ts`): the session starts as **text**
(WebSocket, `textOnly`); *Speak* ends it and builds a **voice** session (WebRTC);
*End call* and silence (`voiceIdleSeconds`, the host's row) come back to text.
Every change is one `turnPipeline.reopen()`: close first, then open — never two
sessions, counted at the SDK fake in `tests/voice-mode.test.ts`. The chat
travels as `chat_history` on every open (bounded, `chat-history.ts`). Every
start also carries the page's language as the override `agent.language`.

**The silence is the learner's** (order 56a): the timer counts only time without
a turn of the learner, rests while the tutor speaks, and runs on with what was
left when the tutor stops. It starts over only when a voice session connects and
at a turn of the learner — the tutor asking "Are you still there?" gives no time
back. Held on a clock of the tests' own in `tests/voice-mode.test.ts`, section 4.

**And it counts only on the learner's turn** (order 56b). `voiceMode.ts` knows
three states of a voice session: the learner's turn (the count runs), the tutor
speaks (it rests), the learner waits (it rests, too). A turn of the learner
fills the count and starts the waiting; the **beginning** of the tutor's next
speech ends it; when that speech is over, the count runs. The waiting has a
bound, and the bound is the host's: `voiceReplyWaitSeconds` in the access
answer, the sum of the two rows that bound how long the agent waits for a tool
(the order calls the field `voiceAnswerWaitSeconds`; that name trips the guards
of invariant S, so it was renamed). Past the bound the count runs again with
the full limit. The hook only hands the events on — a turn, typed or spoken,
once each; `isSpeaking`; connect and disconnect — and records the two numbers
at every start. Held in `tests/voice-mode.test.ts`, section 5: the controller
against a model of the three states, on the same clock.

**Audio tags never reach the transcript** (order 56a): a voice reply carries
stage directions of its speech model (`[happy]`, `[slow]`). `readIncomingMessage()`
in `contract.ts` — the one gate for text of the platform, called once in the
hook's `onMessage` — takes them out of a tutor message; the chat, `chat_history`
and the text for `POST /api/tutor/tts` read the transcript and strip nothing
themselves. The rule is narrow and leaves mathematics alone (`[a,b]`, `[0,1)`,
`[x]`, `\left[`, everything inside `$…$`, links); what it is and where its edge
runs stands in `audio-tags.ts`, held by `tests/audio-tags.test.ts`.

`VITE_ORACLE_BASE_URL` is the one switch for the host's address (default
`http://127.0.0.1:8080`).

## Wie der Kontext zum Tutor kommt

Zwei Wege, und der häufigere kostet nichts:

```text
Canvas unverändert
  Du fragst etwas
  → nur die Frage geht raus
  → kein Marker, keine Pipeline, kein Tool, keine Zusatzlatenz

Canvas verändert
  Du fragst etwas
  → beim Senden startet die vorbereitende Pipeline (läuft parallel weiter)
  → in EINEM Turn geht raus:   Revision 2:\n<deine Frage>
  → LLM-Condition erkennt den Marker
  → Client Tool refresh_canvas_context   (Wait for response — blockiert)
  → Handler wartet nur auf die schon laufende Pipeline
  → canvas_markdown + context_revision aktualisiert
  → derselbe Turn beantwortet deine Frage
```

Der Handler ist absichtlich langweilig: warten, `JSON.stringify`, fertig. Er startet
nichts. Gemessen: 0,1 ms, wenn die Pipeline schon fertig war; bei einer künstlich auf
1 s verlangsamten Pipeline und 600 ms Vorlauf wartete er noch 399 ms — genau die
Differenz, die der parallele Start einspart.

## Sichtbarer und interner Text

```text
Sichtbare Chat-Bubble:   Wie löse ich den nächsten Schritt?
An ElevenLabs gesendet:  Revision 2:
                         Wie löse ich den nächsten Schritt?
```

Die markierte Fassung ist eine lokale Konstante in `sendText` und geht direkt ins SDK.
Transcript, Port und Debug-Panel sehen ausschließlich die Frage — der Marker kann die
Chat-Surface nicht erreichen.

Spiegelt das SDK die Usernachricht über `onMessage` zurück, streift `stripContextMarker`
den Marker ab und ein Outbox-Abgleich quittiert den bereits vorhandenen lokalen Eintrag,
statt eine zweite Bubble anzulegen. Spiegelt es nicht, verfällt der Eintrag folgenlos.

Since order 56a the hook no longer calls `stripContextMarker` itself: `onMessage` calls
`readIncomingMessage()`, the one gate for text of the platform, which strips the marker
and, from a tutor message, the audio tags.

## Dateien

| Datei | Zweck |
| --- | --- |
| `../../lib/tutor-context-cache.ts` | **Der Austauschpunkt.** Dirty-Marke, vorbereitende Pipeline, Mock-Canvas |
| `contract.ts` | Werkzeugname, Marker-Protokoll, Debug-Typen; `readIncomingMessage()`, the one gate for platform text (order 56a) |
| `audio-tags.ts` | the rule that takes the voice model's audio tags out of a tutor message, and what it leaves alone (order 56a) |
| `useTutorAgent.ts` | die eine Übergabe an `startSession()` (zwei Transporte), Marker beim Senden, Client Tool, Debug-Zähler |
| `tutorSession.ts` | Connect: prepare → access for the mode → start, and the waiting (order 55) |
| `turnPipeline.ts` | order of turns, one session, `close()` and `reopen()` (orders 12, 55, 56) |
| `voiceMode.ts` | text by default, voice as an option, the silence timer (order 56; the learner's silence, order 56a; only on the learner's turn, order 56b) |
| `readAloud.ts`, `readAloudPlayer.ts` | one tutor reply as audio, one playback at a time; the Audio element apart (order 56) |
| `chat-history.ts` | `chat_history`: format and bound |
| `../tutor-chat/elevenLabsTutorPort.ts` | **Anschluss an die Chat-Surface** — erfüllt `TutorChatPort` |
| `TutorAgentDemo.tsx` | Minimale Bedienung nach §5, kein Produkt-Chat |
| `main.tsx` | Einstieg für `agent-demo.html` |

## Den Agenten im Dashboard einrichten

Beschrieben ist, **was gelten muss** — die Beschriftungen im Dashboard können anders
lauten als hier.

**1. Agent und Zugangsdaten.** Neuen Agenten anlegen, Textbetrieb genügt (kein
Mikrofon). Agent-ID und API-Key **in die Konsole des Hosts** (since order 55; the
file `tutor-agent-server/.env` is no longer read). Am Agenten die
Authentifizierung einschalten und die erlaubte Herkunft auf `localhost` begrenzen —
sonst kann jeder mit der Agent-ID reden und der Tokenweg wäre wirkungslos.

**Since order 55 the client starts a text session** (`textOnly: true`). The SDK
sends it as the override `text_only`, and ElevenLabs accepts that override only
if the agent allows it: *Security → Conversation Overrides*, the text-only
override switched on. **Since order 56 the client also sends the page's language
as `agent.language`** — the language override must be allowed too. Both
settings are Lino's, like everything in the dashboard. Measured on 2026-10-02
and 2026-10-04 (report 56): text over the WebRTC token dies after 10 s, hence
the signed URL for text; voice over WebRTC and both overrides are accepted.

**2. Client Tool.** Name **exakt** `refresh_canvas_context` (steht im Code nur in
`contract.ts`). Auf Antwort warten: **an**. Timeout großzügig, ~10 s — der Mock
braucht 40 ms, echtes OCR später ein bis drei Sekunden. Parameter sind nicht nötig;
ein optionales `revision` (String) liest der Handler und prüft es gegen die
vorbereitete Pipeline — sowohl die blanke Zahl aus dem Marker (`2`) als auch die
interne Form (`r2`) treffen dabei denselben Stand. Beschreibung fürs Modell: „Holt den aktuellen Stand der
Arbeitsfläche. Nur aufrufen, wenn die Nachricht mit `Revision <Zahl>:` beginnt."

**3. Mapping.** Siehe unten — das ist die Stelle, an der es meistens schiefgeht.

**4. Condition.** Nur bei Marker dispatchen, Wortlaut siehe unten.

**5. Systemprompt.** Zum Übernehmen:

```text
Du bist ein Mathe-Tutor. Antworte auf Deutsch, kurz und in Schritten.
Du löst nicht vor, sondern führst zum nächsten Schritt.

Aufgabe:            {{subexercise_md}}
Auf dem Blatt:      {{canvas_markdown}}
Stand:              {{context_revision}} / {{context_status}}
Teilaufgabe:        {{subexercise_id}}

Regeln:
1. Beginnt eine Nachricht mit `Revision <Zahl>:`, ist das ein internes Steuerzeichen:
   refresh_canvas_context ausführen, Ergebnis abwarten, dann die verbleibende
   Frage im selben Turn beantworten.
2. Erwähne das Steuerzeichen nie und wiederhole es nicht.
3. Ist canvas_markdown leer oder context_status nicht "ready": sag offen, dass du
   das Blatt gerade nicht sehen kannst, und frag nach. Erfinde keine Aufgabe und
   keine Lösung.
4. Beziehe dich immer auf den zuletzt erhaltenen Stand, nie auf einen früheren.
```

Regel 3 ist der Sicherheitsnachweis des Auftrags: ohne sie erfindet der Tutor bei
`failed` eine Aufgabe.

> **Die Musterlösung steht hier nicht mehr — und darf nie zurückkehren.**
> Sie war bis Auftrag 19 als `{{solution_markdown}}` vorgesehen und ist mit
> Auftrag 23 vollständig ausgebaut (Invariante S,
> `REDESIGN-2026-08-28-ORACLE-PIPELINE.md` §2). Der Grund ist eine
> Plattformgrenze, keine Vorsicht: Conversation-Initiation-Webhooks laufen für
> Widget-/SDK-WebRTC-Sitzungen nicht, also kommt **jede**
> Session-Start-Dynamic-Variable aus dem Browser. Eine geheime
> Session-Start-Variable kann es deshalb nicht geben.
>
> Die Lösung erreicht den Agenten ausschließlich server-zu-server über das
> authentifizierte Webhook-Tool `get_solution` (`execution_mode: "async"`), das
> `{{subexercise_id}}` als Schlüssel benutzt. Seit Auftrag 29 löst Modul B
> **lazy**: Der erste `get_solution`-Aufruf des Agenten stößt den Solve selbst
> an, und der Client stößt gar nichts mehr an — er erfährt über eine Lösung
> nicht einmal, **ob** es sie gibt. Workflow, Tool und Subagent-Prompts sind
> Auftrag 24 und gehören Lino.
>
> *Since order 55 the client does start it again — on Connect, through
> `POST /api/subexercises/{id}/prepare`, whose reply is the same constant in
> every state and is not read. It still learns nothing about a solution; it
> only lets the solve begin before the agent's first question.*

**6. Testlauf.** The host running (with key and agent id), `npm run dev`, dann
`chat-demo.html?tutor=elevenlabs`:

| Schritt | Erwartung im Trace |
| --- | --- |
| Frage stellen, Canvas unberührt | **kein** Tool-Call |
| „Auf dem Blatt weiterrechnen", dann fragen | ein markierter Turn, **ein** Tool-Call, Antwort nennt den neuen Stand |
| Chat-Bubble ansehen | nur die Frage, kein `Revision N:` |
| „Tool-Antwort um 1 s verzögern", dirty fragen | Antwort kommt erst nach dem Tool |
| „Arbeitsstand veralten lassen", dann fragen | Tutor sagt, dass er nichts sieht |

Für Latenzen ist `agent-demo.html` besser: dort stehen Userturns gegen Tool-Aufrufe,
Wartezeit und Pipelinelaufzeit einzeln.

## Drei Dinge, die beim Einrichten im Dashboard zählen

**Der Tool-Rückgabewert ist ein JSON-String, kein Objekt.** Das SDK typisiert ihn als
`string | number | void` (`ClientToolsConfig` in `@elevenlabs/client` 1.12.4) — ein
Objekt ist dort nicht vorgesehen. Das Mapping muss also aus dem JSON heraus erfolgen:

```json
{"canvas_markdown":"…","context_revision":"r2","context_status":"ready"}
```

**Nur drei Felder, und nur diese.** `subexercise_id` und `subexercise_md`
gehören dem Sessionstart; beide setzt die Wahl einer Teilaufgabe nach dem Upload.
Der Canvas-Refresh überschreibt sie nie — deshalb stehen sie auch nicht im
Rückgabewert. Ein Lösungsfeld gibt es in keiner Richtung.

**`Wait for response` muss aktiv sein**, und die Condition dispatcht **nur bei
Marker**:

```text
Wenn eine Usernachricht exakt mit `Revision <Zahl>:` beginnt:
1. refresh_canvas_context ausführen und auf das Resultat warten.
2. canvas_markdown und context_revision aus dem JSON übernehmen.
3. Die verbleibende Userfrage im selben Turn beantworten.
4. Den Marker niemals erwähnen.
```

Ohne Marker kein Tool-Dispatch — das ist der ganze Latenzgewinn.

## Die fünf Initialisierungswerte — was das Dashboard können muss

Seit Auftrag 12 startet der Browser eine Conversation **lazy**: eine beendete
ElevenLabs-Conversation beendet nicht die Unterhaltung. Erst der nächste User-Send
baut eine neue auf — und übergibt ihr fünf Dynamic Variables:

```text
canvas_markdown      der zuletzt ZUGESTELLTE Arbeitsstand (nicht der aktuelle)
subexercise_md       Text der gewählten Teilaufgabe (leer bis zur Wahl)
subexercise_id       opake Kennung der Teilaufgabe, Schlüssel für get_solution
context_revision     Revision des zugestellten Standes
chat_history         der bisherige sichtbare Verlauf
```

**Alle fünf müssen im Dashboard als Dynamic Variable existieren**, sonst kommt die
Sitzung nicht zustande. Es sind vier Sessionwerte plus `chat_history` — und
`solution_markdown` ist keiner davon (siehe den Kasten oben). `subexercise_id`
darf ausdrücklich im Browser liegen: ohne das Agent-Secret aus Auftrag 22 öffnet
sie nichts, sie ist hochentropisch und trägt keine ableitbare Bedeutung.

> **Die beiden Namen haben mit Auftrag 32b gewechselt** (Redesign §9.2):
> `subexercise_id` und `subexercise_md` statt `oracle_session_id` und
> `exercise_markdown`. Es wechseln die Namen, nicht die Grenze — Refresh besitzt
> drei Felder, Sessionstart zwei. **Wer das Dashboard nicht nachzieht, bekommt
> keine Sitzung**, weil eine unbekannte Dynamic Variable den Start verweigert.

Woher `subexercise_id` und `subexercise_md` kommen: aus dem **Upload einer
Datei** über die Leiste auf der Arbeitsfläche (`src/features/oracle/`) und der
anschließenden **Wahl einer Teilaufgabe**. Ein Vision-Lauf je Datei, nie
automatisch bei einer Canvasänderung — jeder Lauf kostet Geld. Vor der ersten
Wahl sind beide in der Haupt-App leer, und das ist die ehrliche Auskunft: es
steht noch keine Teilaufgabe fest.

Warum die vier alten mitgehen, obwohl sie sich nicht geändert haben: die zweite
Conversation ist nicht die erste. Sie wüsste sonst weder, was auf dem Blatt steht,
noch welche Aufgabe läuft — und bei sauberem Canvas gäbe es auch keinen Marker, der
es nachholt. Gelesen wird dafür der zuletzt **zugestellte** Stand aus dem
Kontext-Cache. Ein sauberer Canvas bleibt dadurch sauber: es wird nichts dirty
markiert und kein Tool-Aufruf erzwungen.

`chat_history` ist deterministischer Klartext, chronologisch:

```text
USER: Wie fange ich an?

TUTOR: Schau dir die linke Seite an. Was steht dort?

USER: 2x + 6
```

Drin sind alle finalen sichtbaren Turns. Draußen bleiben: der Marker `Revision N:`,
Tool-Calls und -Returns, technische System-/Fehlermeldungen, gescheiterte Turns und
unvollständige Fragmente. **Keine Kürzung und keine Zusammenfassung** — eine
Komprimierung ist ein eigener Finetuning-Auftrag und braucht echte Verläufe.

Die neue Nachricht steht nicht in der übergebenen History; sie geht danach als
echter neuer Turn hinaus. Format und Filter: `chat-history.ts`, Reihenfolge und
Einmaligkeit: `turnPipeline.ts`.

## Der Weg zur Chat-Surface — erledigt

Der Adapter liegt seit dem Integrationsauftrag 10 in
`src/features/tutor-chat/elevenLabsTutorPort.ts` und importiert die Porttypen aus
`../tutor-chat/contract.ts`. Lokale Kopien des Vertrags gibt es nicht mehr.

Vorführbar über `chat-demo.html` — dort schaltet eine Leiste zwischen Mock-Tutor
und diesem Agenten um, an **derselben** Chat-Surface. `agent-demo.html` bleibt
daneben bestehen: es zeigt das Debug-Panel mit Aufrufzahl, Dauer und Revision,
das im Produkt-Chat nichts zu suchen hat.

Seit Auftrag 12 ist der Produktweg die Haupt-App (`/`): `src/TutorWorkspace.tsx`
hängt dieselbe Surface an denselben Port, mit dem realen Canvas als `children`.

## Was M2b/M2c später einspeist

**Genau eine Funktion:** die Pipeline in `src/lib/tutor-context-cache.ts`.

```ts
tutorContextCache.setCanvasPipeline(async (revision) => {
  // hier laufen OCR, Transkription und Zusammenfassung
  return canvasMarkdown;
});
```

Alles, was dauert, gehört dorthin — **nicht** in den Tool-Handler. Der Handler wartet
nur auf diese Promise, und sie hat beim Senden schon zu laufen begonnen.

Die Regeln bleiben: keine Positionsdaten, keine Bilder, keine früheren Revisionen; im
Fehlerfall leere Werte mit `context_status: "failed"` statt alten Canvas-Inhalts. Beides
prüft `tutor-context-cache.ts` selbst ab, nicht der Aufrufer.

Der Canvas ruft `markCanvasDirty()` seit Auftrag 12 selbst: `useTutorCanvasContext.ts`
vergleicht dafür einen fachlichen Fingerabdruck der Szene. Was M2b/M2c ersetzen, ist
nur noch der Inhalt der Handschrift-Einträge in `tutor-scene.ts` — Reihenfolge,
Format und Fehlerverhalten bleiben.
