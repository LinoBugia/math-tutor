# UX prototype

A clickable prototype of the target user interface of Math Tutor: sign-in, exercise menu, session list, workspace, text chat, dictation, voice mode, the volume control in voice mode and the preparation of a part. It exists so the target picture can be reviewed and approved before the chat and the navigation pages are rebuilt.

It is a picture, not a product. There is no sign-in, no host, no tutor session, no microphone and no sound. **All data is invented**: sheets, exercises, the account name, sessions and conversations. The tutor in the examples asks questions and gives hints; no text gives away the result of an exercise.

## Open it

Open `ux-prototype/index.html` in a browser, straight from the file system. No server, no build, no install. The prototype is plain HTML, CSS and JavaScript, loads nothing from the network (a content security policy in `index.html` forbids it) and has no dependency. Formulas are MathML, which current browsers typeset on their own.

The canvas is a placeholder with a grid and sample strokes; the real canvas, the formula editor and the typesetting of the product are not part of the prototype.

## Files

| File | What it is |
| --- | --- |
| `index.html` | The page |
| `states.js` | The state list: id, page (S1 to S9), a short sentence, the address with `#`, and what the state needs beyond today's client port or host |
| `data.js` | The invented sample data |
| `render.js` | Pure functions from a state id to HTML; no DOM access |
| `ui.js` | Routing by address, the prototype bar, the controls |
| `styles.css` | Layout for desktop, tablet and phone |
| `check.mjs` | The check script |

## Prototype bar

The striped bar at the top belongs to the prototype, not to the product. Collapsed, it shows the current state and the chosen variants; for a state that ends by itself in the product (for example "Tutor is thinking"), it offers **Next state**. **Prototype ▾** opens it: the sentence of the current state, what it needs beyond today's port or host, the two variant switches, and the list of all states grouped by page. Every entry jumps to its state. Escape closes the bar.

Every state has its own address, for example `index.html#s5-thinking`. The address opens exactly that state, also after a reload. The variants travel in the address as well: `#s4-workspace?layout=header&volume=mute`. Without parameters, the defaults apply (V-T, V-A).

Inside the product surface, the controls move between states: sign in, open a sheet, an exercise, a part, send a message, switch read-aloud, start and end voice mode, switch parts. A few things stay on the page without changing the state: collapsing the task or the chat, the tabs in V-T, and the explanation of a palette symbol, which opens in place, so voice mode and the read-aloud switch stay as they are. In the prototype a tap on a symbol opens its explanation; today's client inserts the symbol on a tap and explains it through a separate button.

What the learner types stays in the input field of its part across every change of state, tab, variant and mode; each part keeps its own draft. Dictation adds the dictated words at the caret. A sent message appears in the history as typed.

## Variants

Two questions are still open. The prototype shows both answers; the switches sit in the prototype bar.

- **Layout on tablet and phone (S4).**
  - **V-T:** tabs Task / Canvas / Chat. The chat tab carries a status dot. In voice mode, a small voice bar stays on the task and canvas tabs.
  - **V-K:** canvas on top, chat below, the task as a header line in the chat.
  - The desktop layout is the same in both: task on top, canvas, chat on the right.
- **Volume in voice mode (S8).**
  - **V-A:** the read-aloud switch shows "On" and is locked, with a note.
  - **V-B:** the switch becomes a mute switch for the tutor's voice; the captions go on.

## Sizes

The prototype is laid out for 1440 × 900 (desktop), 834 × 1112 (tablet) and 390 × 844 (phone). In the product surface, measured in all three sizes, every control is at least 44 px, everything can be reached with the keyboard, and the keyboard focus shows a 3 px ring. The prototype bar is not part of the product and is exempt; its buttons are smaller. On the phone in V-K, the symbol palette is a single row that scrolls sideways. Push-to-talk works with the pointer and with Space or Enter held on the microphone button; Escape discards a recording.

## Check script

```bash
node ux-prototype/check.mjs
```

Node's standard library only. The script checks three things and exits with 1 if any fails:

1. Every page S1 to S9 has at least one state, and every entry of the list is complete. An empty list fails.
2. Every state is reachable: it renders as itself in every variant, its address leads back to it, and every link and button inside it leads to a known state.
3. No file of the prototype, and no file name, carries one of the word stems the client's name guards reject (checked after Unicode normalisation to NFC), no file loads from the network (web addresses, network calls, remote `url()` in styles), and `index.html` carries its content security policy with `default-src 'none'`.
