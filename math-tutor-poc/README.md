# AI Math Tutor — the client

The learner's side of the AI Math Tutor: an Excalidraw canvas to work on, with
typed formulas (MathLive, LaTeX kept at every element), a step-by-step way to a
task, and a tutor chat next to it.

The client opens as **a canvas and nothing else**. Everything beyond it comes
from the **Tutor Intelligence Host (TIHS)** in `../tutor-intelligence-host/`,
step by step, and each step appears only when the one before has succeeded
(order 55):

1. **Canvas.** The canvas with its tools. No task bar, no chat.
2. **Connect to TIHS** (bottom left). Checks `GET /health/ready`, reads the
   instance name (`GET /api/instance`) and loads the host's **symbol catalog**
   (`GET /api/symbol-catalog`, order 49b). On success the name stands there, the
   choice of a sheet opens and the palette shows the catalog; on failure a
   message says what went wrong, the canvas stays usable, and you can try again.
3. **Choose a sheet — three ways.**
   - *Existing sheets* — the sheets the host already has (`GET /api/exercise-list`).
     Curated sheets stand there like any other, without a mark.
   - *From a file* — a photo or PDF; the host's module A reads it in **one paid
     vision run**. The note about the cost is always visible.
   - *From Markdown* — typed, or loaded from a `.md` file. Every part starts with
     a line `## <label>`; nothing may stand before the first. No model reads it;
     it costs nothing.

   After each way the state is the same: the sheet is loaded, its parts can be
   chosen.
4. **The view of the chosen part** (at the top): its label and its text,
   rendered — and **Print to Canvas**, which puts the part on the canvas as text
   and editable formulas, at the top left of what you see, covering nothing.
5. **The chat** (right) opens once a part is chosen, and not before. It has its
   own **Connect**.
6. **Connect** tells the host the part is about to be discussed
   (`POST …/prepare` — the reply is not read), fetches the access for the mode
   (`GET /api/tutor/token?mode=text` → a signed URL) and starts the tutor as a
   **text session** over a WebSocket. From there on: turns, tools, the
   `Revision N:` marker protocol, as before. Choosing another part ends the
   running session first; there are never two.
7. **Speak** (order 56) ends the text session and builds a **voice session**
   (`?mode=voice` → a conversation token, WebRTC). The browser asks for the
   microphone the first time. The chat stays — what was said and typed is one
   list, and the tutor gets it as `chat_history`. **End call** returns to a text
   session; so does **silence**: after `voiceIdleSeconds` (a row of the host,
   default 10) without a turn of yours, voice ends by itself and a line in the
   chat says so. It is **your** silence that counts (order 56a): the timer rests
   while the tutor speaks and runs on with what was left afterwards — the tutor
   asking "Are you still there?" does not start it over; only a turn of yours
   does. And it counts only **while it is your turn** (order 56b): after you
   have said or typed something, you are waiting for the tutor, and that is not
   silence — the timer rests until the tutor begins to reply, however long the
   tutor thinks or waits for a tool. For how long at most, the host says
   (`voiceReplyWaitSeconds`, the longest its agent waits for a tool; 255 s with
   the host's default rows); past that the timer runs again, so that a voice
   session does not hang for ever.
8. **Read aloud** at every tutor reply (`POST /api/tutor/tts`): plays the reply
   with the host's voice; while it plays, the button is *Stop*. One playback at
   a time. In a voice session the button is not there — the tutor speaks anyway.

Every start carries the page's language (the switch at the top) as the override
`agent.language`, so a change of mode never changes the tutor's language.

## Before you start: the host

The client needs a running host. How to set one up and start it:
`../tutor-intelligence-host/docs/betrieb.md` (§1 database, §4.1 start, §10 the
client flow). Three things concern the client directly:

| What | Where |
| --- | --- |
| The host's address | `VITE_ORACLE_BASE_URL` for the client — **the one switch**; default `http://127.0.0.1:8080` |
| The client's origin allowed by the host | `TIH_CORS_ALLOW_ORIGINS` on the host; its default is `http://localhost:5173`, the dev server's address |
| The tutor: ElevenLabs key and agent id | in the host's admin console, per instance (`betrieb.md` §10.2) — never in this tree |

**The agent must allow two overrides.** The client starts a text session
(`textOnly`), which the SDK sends as the override `text_only`, and it sends the
page's language as `agent.language`. In the ElevenLabs dashboard: *Security →
Conversation Overrides*, text only and language allowed. The dashboard is Lino's.
When the language override is refused, the client says so and starts once more
without it (not measured against the platform — the override is allowed there).

**Voice costs by the minute, text by the message, read-aloud by the character.**
The host pays; nothing in this tree holds a key.

Without key or agent id on the host, *Connect* in the chat says so ("The tutor is
not set up on the host yet"); everything before it works without them.

There is **no token service in this tree any more** (`npm run agent:token` and
`tutor-agent-server/convai-token-service.ts` were removed in order 55). A
leftover `tutor-agent-server/.env` is read by nothing; its key belongs in the
host's console.

## Start

```bash
npm install
npm run dev          # → http://localhost:5173
```

`npm run dev` runs the `predev` hook that copies the MathLive fonts.

Against another host: `VITE_ORACLE_BASE_URL=http://127.0.0.1:9000 npm run dev`.

Without a host, `npm run oracle:fake` serves a local fake of the client realm on
`127.0.0.1:8080`: it answers *Connect to TIHS*, keeps sheets in memory, accepts
Markdown, and **refuses the tutor token** — it has no ElevenLabs. Its symbol
catalog is built at start from `../symbol-taxonomie/`, the files the host
imports; `ORACLE_FAKE_STAGE_RULE` and `ORACLE_FAKE_BASE_SYMBOLS` stand in for the
host's two rows.

| Command | What it does |
| --- | --- |
| `npm run dev` | Dev server on port 5173 |
| `npm run build` | Typecheck and production build into `dist/` |
| `npm run typecheck` | TypeScript only (app, dev tools, tests) |
| `npm run lint` | oxlint |
| `npm test` | Unit, contract and DOM tests (`node --test`, no extra package) |
| `npm run verify:solution-free` | No solution field and no agent route in the source tree **and** in the built `dist`, with a counter-probe that must go red |
| `npm run verify:catalog-free` | No text and no id of the symbol catalog in the source tree **and** in the built `dist` — the client builds none in (order 49b); with a counter-probe that must go red |
| `npm run verify:ocr-free` | The standard build contains no OCR; the build with the flag does |
| `npm run oracle:fake` | Local fake of the host's client realm (port 8080) |
| `npm run ocr:service` | Local fake OCR service (port 5273) — **paused**, see below |
| `npm run dev:all` | Dev server and OCR fake together (only with `VITE_OCR_ENABLED=1`) |

### Three entries

| Page | Purpose |
| --- | --- |
| `/` | **The app**: canvas, the flow over it, and the tutor chat |
| `/chat-demo.html` | The chat surface alone, switchable between a mock tutor and the real agent (the real one needs the host) |
| `/agent-demo.html` | Diagnostics of the tool protocol: calls, durations, revisions (needs the host) |

Each is its own Vite entry and never shares a document with another, so there is
never a second session.

## What holds, and where

| Boundary | Where it is held |
| --- | --- |
| **The solution never reaches the browser** (invariant S). No solution field, no agent route, no state word about a solution — not even whether one exists. `prepare` is sent, its reply is not read. | `tests/solution-free.test.ts`, `npm run verify:solution-free`, `scripts/spuren.ts` |
| **One tutor session at a time** — over every transition: another part, text → voice, voice → text, silence, End call, a refused microphone, the agent hanging up. Counted at the SDK fake as open sessions, never read from a state. | `src/features/tutor-agent/turnPipeline.ts` (`reopen`), `tutorSession.ts`, `voiceMode.ts`; `tests/tutor-session.test.ts`, `tests/voice-mode.test.ts` |
| **The chat is the same before and after every change of mode**, for you and for the tutor: the visible list stays, the new session gets it as `chat_history` — bounded to 12 000 characters, the oldest entries dropped whole and counted in the first line | `src/features/tutor-agent/chat-history.ts`; `tests/chat-history.test.ts` |
| **Both limits of the voice mode are the host's**, read from the access answer at every start — no constant in the client: the silence limit (`voiceIdleSeconds`, a row) and the longest waiting for the tutor (`voiceReplyWaitSeconds`, derived by the host from two rows; order 56b). A host that does not name one of them gets no connection: the chat says the host is older than the page, and no number is made up | `src/features/oracle/oracle-client.ts` (`fetchTutorAccess`), `src/features/tutor-agent/voiceMode.ts`; `tests/client-flow-contract.test.ts`, `tests/voice-mode.test.ts` |
| **Voice ends after `voiceIdleSeconds` of the learner's own silence**, however often the tutor asks in between: the tutor's speaking uses none of that time and gives none back (order 56a) | `src/features/tutor-agent/voiceMode.ts`; `tests/voice-mode.test.ts`, section 4 — on a clock of the tests' own |
| **Silence counts only while it is the learner's turn** (order 56b): from a turn of the learner to the beginning of the tutor's next speech the count rests — for at most `voiceReplyWaitSeconds` — and a check-in of the tutor that no turn went before starts no such waiting | `src/features/tutor-agent/voiceMode.ts`; `tests/voice-mode.test.ts`, section 5 — a model of the three states against the controller, to the millisecond |
| **No audio tag of the voice model (`[happy]`, `[slow]`) in the chat, in `chat_history` or in the read-aloud request** — taken out at the one gate where platform text enters; mathematical brackets (`[a,b]`, `[0,1)`, `[x]`, `\left[`, everything in `$…$`, links) are never touched (order 56a) | `src/features/tutor-agent/contract.ts` (`readIncomingMessage`), `audio-tags.ts`; `tests/audio-tags.test.ts` |
| **Each step of the flow only after the one before**, as a property of the DOM | `src/lib/flow-steps.ts`; `tests/client-flow.test.ts` |
| **The text of a part is untrusted.** It is rendered by `TutorMarkdown` in its `sheet` variant (no raw HTML, no links, no images) — never by `CatalogMarkdown`, which is reserved for our own master data | `src/features/oracle/TaskView.tsx`; `tests/task-view.test.ts`, `tests/oracle-upload.test.ts` (the named call sites) |
| **What the tutor sees of the canvas** is decided in one place | `src/lib/tutorVisibility.ts` |
| **Host texts are never shown.** Errors are shown in the client's own words, from `code` and `reason` | `src/features/oracle/fehlertext.ts` |
| **OCR is paused** and not in the standard build | `src/features/ocr-paused/PAUSIERT.md`, `npm run verify:ocr-free` |
| **No symbol catalog is built in.** Classes, symbols, labels and explanations come from the host at runtime; a text changed in the host's console is on the page at the next *Connect to TIHS*, without a new build | `src/lib/symbols/catalog.ts`; `tests/symbol-catalog-guard.test.ts`, `npm run verify:catalog-free`, `scripts/catalog-traces.ts` |
| **The explanation renderer takes no text.** `CatalogMarkdown` gets a symbol id and resolves the card from the loaded catalog itself; model text has no parameter to travel through | `src/components/catalog-markdown.ts`; `tests/symbol-explanation.test.ts` |

The contract with the host is `src/features/oracle/contract.ts`; every path in it
is held against the host's own constant (`tests/client-flow-contract.test.ts`).

## The canvas

- **A formula** — *ƒ(x)* in the toolbar, then click into the canvas. Type
  (`sum` → ∑, `int` → ∫, `sqrt` → √, `/` makes a fraction), **Enter** commits,
  **Esc** cancels. The formula lands as an image; its LaTeX stays at the element.
- **Edit a formula** — double click it.
- **From text into a formula** — while Excalidraw's text field is open, a small
  *ƒ(x)* appears under it.
- **What the tutor sees** — hover an element and open the **eye**. Open means the
  tutor has this state already; closed means not yet.
- **Symbols** — the palette in the formula field. **Before *Connect to TIHS***
  it shows the 38 quick building blocks and says that the catalog is not loaded
  yet; there are no explanations then. **After it** the palette is the host's
  catalog, in three places: on top the **basic symbols**, always there whatever
  the part's classes say; below them the recommendation for the chosen part —
  the symbols of its classes up to its level (the level rule, cumulative or
  exact, is the host's and comes with the catalog); at the bottom the whole
  stock, every class under the heading of its area. The `i` shows the card of a
  symbol as the host composed it.
- **Language** — top right. English is the product language; German stays
  available.

The tutor gets the canvas only when it changed in a way that matters to it
(`src/lib/tutor-scene.ts`), with the next message (`Revision N:`), through the
client tool `refresh_canvas_context`. Setting up the agent's tools:
`src/features/tutor-agent/README.md`.

## Structure

```text
src/
  main.tsx                     entry of the app
  TutorWorkspace.tsx           the seam: one ConversationProvider, the chat frame, the canvas inside
  App.tsx                      the canvas, the formula editor, the eye — and the flow over them
  features/
    oracle/                    the client realm of the host
      contract.ts              paths and shapes, the host's constants
      oracle-client.ts         every call to the host (the access per mode, read-aloud and the opaque probe included)
      hostConnection.ts        Connect to TIHS
      uploadSession.ts         the three ways to a sheet, and the choice of a part
      exerciseList.ts          existing sheets
      fehlertext.ts            host errors → the client's own sentences
      FlowOverlay.tsx          which step is on the page
      HostConnect.tsx, ExerciseChoice.tsx, TaskView.tsx
    tutor-agent/               the ElevenLabs connection: session, turns, marker, tool
      tutorSession.ts          Connect: prepare → access for the mode → start, and the waiting
      turnPipeline.ts          the order of turns, one session, close and reopen
      voiceMode.ts             text by default, voice as an option, the silence timer
      audio-tags.ts            the voice model's audio tags out of a tutor message — and what stays
      readAloud.ts             one tutor reply as audio, one playback at a time (readAloudPlayer.ts: the Audio element)
      chat-history.ts          chat_history: the format, and its bound
    tutor-chat/                the chat surface (also the demo's), TutorMarkdown
    ocr-paused/                the paused OCR path, only behind VITE_OCR_ENABLED
  components/                  canvas pieces: editor, eye, palette, catalog renderer
  lib/
    symbols/                   the palette's data and rules
      catalog.ts               reads the answer of the catalog route, holds the catalog of the page
      palette.ts, stock.ts     the recommendation (the rule), the stock (every class)
      palette-keys.ts          one key shape: catalog symbols, or the quick building blocks before connecting
    flow-steps.ts              the rule of the steps over the canvas, and the chat's gate
    print-layout.ts            Print to Canvas: what becomes a formula, where it goes
    printToCanvas.ts           Print to Canvas: measuring, rasterizing, adding
    insertMathToCanvas.ts      formulas as images with their LaTeX
    tutorVisibility.ts         what the tutor sees
    tutor-scene.ts             the canvas as the tutor reads it
    tutor-context-cache.ts     dirty mark, preparation, the session start fields
    i18n.ts                    all texts, English and German
tests/                         node --test — see below
dev-server/                    local fakes: the host's client realm (with the catalog route), the paused OCR service
scripts/                       fonts, the three verify checks, the trace lists (solution, catalog)
```

## Tests

`npm test` runs `node --test` over `tests/*.test.ts` with no extra package.
`tests/register-hooks.mjs` resolves the tree's extensionless imports and, since
order 55, loads `.tsx` (transpiled by the TypeScript compiler that is already a
devDependency) and replaces stylesheets by stubs. So the tests render **real
components** with `react-dom/server` — the chat frame, the flow, the view of a
part — and ask the DOM (`tests/dom.ts`). Excalidraw itself does not load in
Node; the canvas is checked in the browser.

The three `verify` scripts build the app and look into `dist/`; each carries a
counter-probe that must go red, so a green run means something.

The tests have no catalog of their own either: `tests/catalog-support.ts` builds
the answer of the catalog route from `../symbol-taxonomie/` the way the host
does, and `tests/symbol-catalog-contract.test.ts` holds that answer against the
host's own models, member for member.

## Known limits

- **No persistence in the browser.** A reload starts at the canvas again; sheets
  and solutions live in the host. The symbol catalog is held in memory and is
  loaded anew with every *Connect to TIHS* (1.5 MB, no conditional request — the
  host offers none before stage W).
- **Print to Canvas reads `$` simply**: `$$…$$` on its own row, `$…$` inside a
  line, `\$` a dollar. Text stays text, including Markdown marks like `**`. A
  formula KaTeX cannot draw lands as red text with a ⚠ and its source.
- **The chat's history survives a change of part** and goes with the next
  connection, as it did before order 55. Whether a new part should start a new
  history is a product decision, not made here.
- **A refused language override is handled but not measured** (see above); the
  words the SDK reports for it are taken from its error message.
- **Read-aloud speaks formulas as the host rewrites them** (order 54 §4: the
  catalog's name for a known symbol, else the LaTeX without backslashes).
- **The silence timer counts a typed message as a turn too**, not only speech:
  a learner who writes in a voice session is not silent.
- **What the silence timer cannot see** (order 56b). It is told two things of a
  voice session: a turn of the learner once the platform has transcribed it,
  and whether the tutor's voice is the one that is heard (`isSpeaking`). What
  follows from that is read off the SDK, not observed with a person at the
  microphone: (1) a learner who **speaks** for longer than `voiceIdleSeconds`
  in one go counts as silent until the turn is complete — the SDK reports no
  turn before; (2) the waiting ends at the **beginning** of the tutor's next
  speech, so a short filler before a slow tool ("one moment …") ends it, and
  the time of the tool counts again afterwards; (3) a turn the tutor never
  replies to keeps the session on until the tutor next speaks (its check-in),
  or else for `voiceReplyWaitSeconds`.
- **The audio-tag rule goes by shape, and it is narrow.** A tag is one to four
  lower-case words in square brackets, the first with at least four letters.
  Shorter ones stay visible (`[sad]`, `[woo]`) because `[sin]`, `[max]` and
  `[kg]` have the same shape; so do capitalized ones (`[Laughs]`). The other
  way round, a bracketed lower-case word the tutor means as text ("fill in
  [blank]") has the shape of a tag and goes. The edge is two constants in
  `src/features/tutor-agent/audio-tags.ts`.
- **Formulas are raster images**; the lossless source is their LaTeX.
- Toolbar portal and a few eye placements depend on Excalidraw class names; an
  update can break them visually.
