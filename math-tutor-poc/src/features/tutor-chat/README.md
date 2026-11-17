# Tutor Chat Surface (Stream A)

Produktnahe, responsive Chat-Oberfläche für den Mathe-Tutor — gebaut **vor** der
ElevenLabs-Integration und bewusst ohne jede Kenntnis davon.

Diese Surface kennt: Nachrichten, Verbindungszustand, einen Kontext-Indikator und
Panel-Modi. Sie kennt **nicht**: Agent-IDs, Tokens, WebRTC, Dynamic Variables,
Tool-Calls, Canvas-Inhalte, OCR-Ergebnisse.

## Demo starten

```bash
npm run dev
# danach im Browser:  http://localhost:5173/chat-demo.html
```

`chat-demo.html` ist ein eigenständiger Vite-Einstieg neben `index.html`; die
Canvas-App wird davon nicht berührt. Der Production-Build enthält beide Seiten
(`dist/index.html`, `dist/chat-demo.html`), prüfbar mit `npm run preview`.

Reproduzierbare Zustände per Query-Parameter — nützlich für Screenshots und
Nachweise ohne Klickpfad:

| Parameter | Werte | Wirkung |
| --- | --- | --- |
| `tutor` | `mock` (Vorgabe), `elevenlabs` | Welcher Tutor am Port hängt |
| `view` | `desktop`, `tablet`, `mobile` | Breite der Demo-Bühne (steuert den Breakpoint) |
| `mode` | `docked`, `minimized` | Startmodus des Panels |

Beispiel: `chat-demo.html?view=tablet&mode=minimized`

The ElevenLabs mode also needs the host, with an ElevenLabs key and an agent
id set in its console (since order 55 the token comes from
`GET /api/tutor/token`; the local token service and its `.env` are gone). If it
is not there, the surface shows a safe error — the demo stays usable, and the
mock mode works independently of it.

**Since order 55 the surface can be closed entirely** (`chatOpen={false}`):
nothing of the chat is in the DOM then, not even an empty frame. The main app
opens it once a subexercise is chosen; the demos leave it open.

## Der Integrationsvertrag

`contract.ts` ist die **einzige** Schnittstelle zwischen dieser Surface und dem
späteren Agent-Adapter:

```ts
type TutorChatPort = {
  status: TutorConnectionStatus;
  isTutorSpeaking: boolean;
  messages: readonly TutorChatMessage[];
  context: TutorContextIndicator;
  errorMessage?: string;
  connect(): Promise<void>;
  disconnect(): Promise<void>;
  sendText(text: string): Promise<void>;
  // order 56: voice as an option, read-aloud per reply
  mode: "text" | "voice";
  switching: "text" | "voice" | null;
  startVoice(): Promise<void>;
  endVoice(): Promise<void>;
  readAloud: { activeId: string | null; phase: "loading" | "playing" | null; failed: boolean; speak(id): Promise<void>; stop(): void };
};
```

Die Surface bekommt einen `port` und rendert ihn. Wer den Port erfüllt, ist ihr
egal — aktuell `mockTutorTransport.ts`, später der ElevenLabs-Adapter.

**Order 56 added five members, and the surface only shows them:** the header
offers *Speak* in text and *End call* in voice (never both), shows a small
indicator while `switching` names a target, and tags the status with the mode;
the thread puts a *Read aloud* button under every finished tutor reply — a *Stop*
button while that reply loads or plays — and **none in a voice session**
(`tests/read-aloud.test.ts`, `tests/voice-controls.test.ts`). How a session is
built or changed is not the surface's business (`../tutor-agent/voiceMode.ts`).

## Anschluss an M4a — erledigt

Der Agent hängt seit dem Integrationsauftrag 10 am Port. Dafür kam genau **eine**
Datei dazu:

```text
src/features/tutor-chat/elevenLabsTutorPort.ts
```

Sie ist die einzige Stelle, an der beide Welten sich berühren:

```ts
export function useElevenLabsTutorPort(): TutorChatPort {
  const agent = useTutorAgent();   // WebRTC, Token, Client Tool, Context-Cache
  return { status, isTutorSpeaking, messages, context, connect, disconnect, sendText };
}
```

Danach nur noch `<TutorChatSurface port={useElevenLabsTutorPort()} />`. **Die
Chat-Surface selbst wurde dafür nicht geändert** — die Komponenten dieses Ordners
sind byteweise dieselben wie vor der Integration.

Was ausdrücklich im Adapter bleibt und nie in die Surface wandert: Token-Beschaffung,
WebRTC-Verbindung, der interne Marker `Revision N:`, das Client Tool
`refresh_canvas_context`, die Dynamic Variables und der lokale Context-Cache. Der
Kontext-Indikator der Surface zeigt nur `revision` + `status` — nie den Arbeitsstand
selbst, und niemals den Marker: der sichtbare Nachrichtentext ist immer die reine
Frage.

Der Hook braucht einen `<ConversationProvider>` als Vorfahren; `ElevenLabsChatDemo.tsx`
setzt ihn. Der Kontextzustand `refreshing` entsteht dort aus dem laufenden Tool-Aufruf,
`reconnecting` bleibt ungenutzt — das SDK kennt diesen Zustand nicht.

## assistant-ui: Primitive, aber eigene Runtime

Wichtige Abgrenzung, weil `@assistant-ui/react` üblicherweise anders eingesetzt wird:

| Was assistant-ui hier liefert | Was **wir** liefern |
| --- | --- |
| Thread-/Message-/Composer-**Verhalten** | Das gesamte visuelle System (CSS Modules) |
| Viewport mit sanftem Auto-Scroll | Markdown-/KaTeX-Rendering (`TutorMarkdown.tsx`) |
| Tastaturbedienung des Composers | Panel-Modi, Breakpoints, Resize |
| Zustandsverwaltung des Threads | Die Datenquelle (`TutorChatPort`) |

Die Runtime ist über `useExternalStoreRuntime` **unsere eigene**: Der Port ist die
Wahrheitsquelle, `onNew` ruft ausschließlich `port.sendText()`. Es gibt daher
bewusst **kein** AI SDK, keinen Modell-Adapter, keinen `/api/chat`-Endpunkt und
keine Backend-Annahme — assistant-ui wird hier rein als UI-Primitivbibliothek
verwendet. Ebenso kein Tailwind und kein shadcn-Scaffold: `TutorChatSurface.module.css`
ist die einzige Stilquelle (plus das KaTeX-Stylesheet).

## Panel-Modi

```text
Desktop ≥1024 px   rechts gedockt, horizontal resizebar (Start 400 px, 320–560 px)
Tablet  768–1023   unten gedockt, vertikal resizebar
Mobil   <768 px    Fullscreen-Sheet mit „Zurück zur Arbeitsfläche“
alle Größen        einklappbar auf die schmale Tutor-Leiste
```

Die Breakpoints messen die **Containerbreite** der Surface (ResizeObserver), nicht
das Browserfenster. Dadurch ist die Surface auch in einer schmalen Spalte korrekt —
und in der Demo ohne Fenster-Resize vorführbar.

`mode: "floating"` existiert im Typ, damit ein später frei platzierbares Fenster
die öffentliche API nicht bricht. Es rendert derzeit den sicheren Docked-Fallback.
Freies Dragging ist bewusst nicht Scope (Canvas-Overlap, Fokus, Touch, Z-Index,
Persistenz).

Persistiert wird ausschließlich die UI-Präferenz — Modus und Panelgröße in
`localStorage`. **Nie** Chatinhalt, Verlauf oder Tokens.

## Dateien

| Datei | Zweck |
| --- | --- |
| `contract.ts` | Der Integrationsvertrag, sonst nichts |
| `TutorChatSurface.tsx` | Responsive Hülle, Panel-Modi, Resize, Persistenz |
| `TutorChatThread.tsx` | assistant-ui-Runtime + Thread-/Message-Darstellung |
| `TutorChatHeader.tsx` | Verbindungszustand, Kontext-Indikator, Einklappen |
| `TutorChatComposer.tsx` | Eingabe: Enter sendet, Shift+Enter neue Zeile |
| `TutorMarkdown.tsx` | GFM + KaTeX, kein `rehype-raw`, kein rohes HTML |
| `TutorChatSurface.module.css` | Das komplette visuelle System |
| `mockTutorTransport.ts` | Lokaler Mock des Ports (kein Netzwerk, kein Agent) |
| `elevenLabsTutorPort.ts` | Der M4a-Adapter — erfüllt `TutorChatPort`, sonst nichts |
| `TutorChatDemo.tsx` | Demo-Seite am Mock, mit Steuerung aller Zustände |
| `ElevenLabsChatDemo.tsx` | Dieselbe Surface am echten Port |
| `TutorDemoSwitch.tsx` | Umschaltung zwischen beiden Tutoren |
| `chat-demo.tsx` | Mount-Einstieg für `chat-demo.html` |

## Bekannte Grenzen

- Der Mock streamt einen **festen** Beispieltext. Echte Antworten, Barge-in,
  Sprachausgabe und Transkription liefert erst der Adapter aus Stream B.
- `isTutorSpeaking` wird im Mock nur während des Streamings gesetzt; im echten
  Betrieb kommt der Wert aus der Sprachsitzung.
- Der Kontext-Indikator ist reine Darstellung. Der tatsächliche Refresh pro
  Userturn ist Aufgabe des Client Tools in Stream B.
- Kein Branch-/Edit-/Regenerate-Pfad: Die Surface zeigt genau eine lineare
  Konversation, wie sie der Port liefert.
- Nur helles Farbschema.
