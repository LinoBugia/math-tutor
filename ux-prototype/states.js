/*
 * State list of the prototype.
 *
 * One entry per state: id, page (S1 to S9), a short sentence, the address with
 * "#", and whether the state needs more than the client port or the host give
 * today ("extension": null means nothing new; otherwise it names what is new).
 * The prototype bar is built from this list, and check.mjs reads it.
 *
 * All data in the prototype is invented.
 */
(function (root) {
  "use strict";

  root.PROTOTYPE_PAGES = {
    S1: "Sign in",
    S2: "Exercise menu",
    S3: "Session list",
    S4: "Workspace",
    S5: "Chat, text",
    S6: "Dictation",
    S7: "Voice mode",
    S8: "Volume in voice mode",
    S9: "Preparation",
  };

  const ACCOUNTS = "learner accounts and sign-in";
  const GROUPING = "parts grouped into exercises (sheet → exercise → part); today a sheet holds its parts directly";
  const HISTORY = "one conversation per part, kept and restored when the learner comes back to it";
  const DICTATION = "dictation through the speech-to-text service, recording only while the button is held";
  const TOKEN = "token route for dictation (approved for the chat rebuild)";
  const TURN = "whose turn it is in voice: listening, thinking, speaking (computed in voiceMode.ts, not in the port)";

  root.PROTOTYPE_STATES = [
    // S1 Sign in
    { id: "s1-sign-in", page: "S1", hash: "#s1-sign-in",
      sentence: "Sign-in form with user name, password and the language choice.",
      extension: { port: null, host: ACCOUNTS } },
    { id: "s1-signing-in", page: "S1", hash: "#s1-signing-in", next: "s2-sheets",
      sentence: "The form is sent; the button says that sign-in is running.",
      extension: { port: null, host: ACCOUNTS } },
    { id: "s1-sign-in-failed", page: "S1", hash: "#s1-sign-in-failed",
      sentence: "Sign-in failed, in the client's own sentence; the user name stays filled.",
      extension: { port: null, host: ACCOUNTS } },

    // S2 Exercise menu
    { id: "s2-sheets", page: "S2", hash: "#s2-sheets",
      sentence: "The learner's sheets, newest first, with the upload of a new sheet.",
      extension: { port: null, host: "sheets per learner account" } },
    { id: "s2-sheets-loading", page: "S2", hash: "#s2-sheets-loading", next: "s2-sheets",
      sentence: "The list of sheets is loading.",
      extension: null },
    { id: "s2-sheets-failed", page: "S2", hash: "#s2-sheets-failed",
      sentence: "The list could not be loaded: own sentence and Try again.",
      extension: null },
    { id: "s2-sheets-empty", page: "S2", hash: "#s2-sheets-empty",
      sentence: "No sheet yet; the page points to the upload.",
      extension: null },
    { id: "s2-sheet", page: "S2", hash: "#s2-sheet",
      sentence: "One sheet with its exercises; Back leads to the sheets.",
      extension: { port: null, host: GROUPING } },
    { id: "s2-exercise", page: "S2", hash: "#s2-exercise",
      sentence: "One exercise with its parts, formulas typeset as in the task display; Back leads to the sheet.",
      extension: { port: null, host: GROUPING } },
    { id: "s2-upload", page: "S2", hash: "#s2-upload",
      sentence: "Upload of a photo or a PDF of a sheet; Back leads to the sheets.",
      extension: null },
    { id: "s2-reading", page: "S2", hash: "#s2-reading", next: "s2-uncertain",
      sentence: "The sheet is being read; the page says so and announces it.",
      extension: null },
    { id: "s2-upload-failed", page: "S2", hash: "#s2-upload-failed",
      sentence: "Reading the sheet failed: own sentence and Try again.",
      extension: null },
    { id: "s2-uncertain", page: "S2", hash: "#s2-uncertain",
      sentence: "Parts were not read reliably: the client's fixed sentence, the affected parts marked.",
      extension: { port: null, host: "the affected parts as data instead of a model text" } },

    // S3 Session list
    { id: "s3-sessions", page: "S3", hash: "#s3-sessions",
      sentence: "Earlier sessions with date, sheet, part, last message and state; Continue.",
      extension: { port: HISTORY, host: "stored sessions per learner and part" } },
    { id: "s3-sessions-empty", page: "S3", hash: "#s3-sessions-empty",
      sentence: "No session yet; the page points to the sheets.",
      extension: { port: null, host: "stored sessions per learner and part" } },

    // S4 Workspace
    { id: "s4-workspace", page: "S4", hash: "#s4-workspace", focus: "canvas",
      sentence: "Task on top, canvas with symbol palette, chat; tablet and phone in the chosen layout variant.",
      extension: null },
    { id: "s4-task-collapsed", page: "S4", hash: "#s4-task-collapsed", focus: "canvas",
      sentence: "The task display is collapsed to one line; the canvas gains the space.",
      extension: null },
    { id: "s4-chat-collapsed", page: "S4", hash: "#s4-chat-collapsed", focus: "canvas",
      sentence: "The chat is collapsed to a rail that still shows its state; the canvas takes the width.",
      extension: null },
    { id: "s4-symbol", page: "S4", hash: "#s4-symbol", focus: "canvas",
      sentence: "A symbol of the palette is explained. Tapping a symbol opens its explanation in place, in any state; it is never read aloud.",
      extension: null },

    // S5 Chat, text
    { id: "s5-connecting", page: "S5", hash: "#s5-connecting", focus: "chat", next: "s5-ready",
      sentence: "The text session is being set up; sending waits until it stands.",
      extension: null },
    { id: "s5-ready", page: "S5", hash: "#s5-ready", focus: "chat",
      sentence: "Text chat ready, read-aloud switch off: new tutor messages are only shown.",
      extension: null },
    { id: "s5-read-aloud-on", page: "S5", hash: "#s5-read-aloud-on", focus: "chat",
      sentence: "Read-aloud switch on: from now on each new tutor message is read aloud; the messages already there are not.",
      extension: null },
    { id: "s5-reading-aloud", page: "S5", hash: "#s5-reading-aloud", focus: "chat",
      sentence: "With the switch on, a new tutor message arrives: it is shown and read aloud; Stop ends it.",
      extension: null },
    { id: "s5-thinking", page: "S5", hash: "#s5-thinking", focus: "chat", next: "s5-replied",
      sentence: "The message is sent; Tutor is thinking until the reply arrives.",
      extension: { port: "a waiting-for-reply state in the text chat (today nothing shows between send and reply)", host: null } },
    { id: "s5-replied", page: "S5", hash: "#s5-replied", focus: "chat",
      sentence: "The reply has arrived: the sent message stands in the history, below it the tutor's answer, a question.",
      extension: null },
    { id: "s5-not-connected", page: "S5", hash: "#s5-not-connected", focus: "chat",
      sentence: "The session has ended; the conversation stays, sending connects again first.",
      extension: null },
    { id: "s5-error", page: "S5", hash: "#s5-error", focus: "chat",
      sentence: "The session could not be set up: own sentence, the unsent message marked, Reconnect.",
      extension: null },
    { id: "s5-unavailable", page: "S5", hash: "#s5-unavailable", focus: "chat",
      sentence: "The tutor is not set up on the host: a sentence for learners instead of the developer text.",
      extension: null },
    { id: "s5-dropped", page: "S5", hash: "#s5-dropped", focus: "chat",
      sentence: "A standing session was cut off: own sentence, conversation kept, Reconnect.",
      extension: { port: "the end of a session with its reason, so a cut-off can be told apart from Disconnect", host: null } },
    { id: "s5-read-aloud-failed", page: "S5", hash: "#s5-read-aloud-failed", focus: "chat",
      sentence: "Reading aloud failed: sentence and Try again at the message, not at the end of the thread.",
      extension: { port: "which message failed to be read aloud (today one flag for the thread)", host: null } },
    { id: "s5-part-new", page: "S5", hash: "#s5-part-new", focus: "chat",
      sentence: "Switched to part b: the running session ends, part b has its own conversation.",
      extension: { port: HISTORY, host: "stored conversation per part" } },
    { id: "s5-part-back", page: "S5", hash: "#s5-part-back", focus: "chat",
      sentence: "Back on part a: its earlier conversation stands there again.",
      extension: { port: HISTORY, host: "stored conversation per part" } },

    // S6 Dictation
    { id: "s6-ready", page: "S6", hash: "#s6-ready", focus: "chat",
      sentence: "Microphone button in the input field; hold it to dictate (push-to-talk).",
      extension: { port: DICTATION, host: TOKEN } },
    { id: "s6-permission", page: "S6", hash: "#s6-permission", focus: "chat", next: "s6-recording",
      sentence: "First press: the browser asks for the microphone, and the field says so.",
      extension: { port: DICTATION, host: TOKEN } },
    { id: "s6-recording", page: "S6", hash: "#s6-recording", focus: "chat", next: "s6-transcribed",
      sentence: "Recording while the button is held, with a level meter; the recording is plain to see.",
      extension: { port: DICTATION + ", with the input level", host: TOKEN } },
    { id: "s6-transcribed", page: "S6", hash: "#s6-transcribed", focus: "chat",
      sentence: "Released: the dictated text stands in the field; nothing is sent until Send.",
      extension: { port: DICTATION, host: TOKEN } },
    { id: "s6-discarded", page: "S6", hash: "#s6-discarded", focus: "chat",
      sentence: "The recording was discarded (Escape, or too short); nothing was sent.",
      extension: { port: DICTATION, host: TOKEN } },
    { id: "s6-denied", page: "S6", hash: "#s6-denied", focus: "chat",
      sentence: "The microphone was refused: own sentence on how to allow it; typing stays possible.",
      extension: { port: DICTATION, host: TOKEN } },
    { id: "s6-no-mic", page: "S6", hash: "#s6-no-mic", focus: "chat",
      sentence: "No microphone found: own sentence; typing stays possible.",
      extension: { port: DICTATION, host: TOKEN } },

    // S7 Voice mode
    { id: "s7-connecting", page: "S7", hash: "#s7-connecting", focus: "chat", next: "s7-listening",
      sentence: "Voice mode was started on purpose with its own button and is being set up.",
      extension: null },
    { id: "s7-listening", page: "S7", hash: "#s7-listening", focus: "chat",
      sentence: "The ball listens; the history is hidden, the spoken words run along as captions.",
      extension: { port: TURN, host: null } },
    { id: "s7-thinking", page: "S7", hash: "#s7-thinking", focus: "chat",
      sentence: "The ball thinks after the learner's turn.",
      extension: { port: TURN, host: null } },
    { id: "s7-speaking", page: "S7", hash: "#s7-speaking", focus: "chat",
      sentence: "The ball speaks; Stop tutor interrupts it.",
      extension: { port: TURN + "; a way to stop the tutor", host: null } },
    { id: "s7-countdown", page: "S7", hash: "#s7-countdown", focus: "chat",
      sentence: "Silence: a countdown to the end of voice mode (8 s, a value from the host).",
      extension: { port: "the remaining silence time (computed in voiceMode.ts, not in the port)", host: null } },
    { id: "s7-ended", page: "S7", hash: "#s7-ended", focus: "chat",
      sentence: "Voice mode ended after silence: the spoken turns stand in the history, with the dictionary's sentence.",
      extension: null },
    { id: "s7-hung-up", page: "S7", hash: "#s7-hung-up", focus: "chat",
      sentence: "Voice mode ended with End voice: back in text, the spoken turns stand in the history.",
      extension: null },
    { id: "s7-dropped", page: "S7", hash: "#s7-dropped", focus: "chat",
      sentence: "The voice connection was cut off: own sentence, back in text, history kept.",
      extension: { port: "the end of a voice session with its reason (today it falls back to text silently)", host: null } },
    { id: "s7-mic-denied", page: "S7", hash: "#s7-mic-denied", focus: "chat",
      sentence: "Voice could not start because the microphone was refused; the tutor stays in text.",
      extension: null },

    // S8 Volume in voice mode
    { id: "s8-volume", page: "S8", hash: "#s8-volume", focus: "chat",
      sentence: "The volume control in voice mode, in the chosen variant: V-A on and locked, V-B mute switch.",
      extension: { port: "V-B only: muting the tutor's voice", host: null } },
    { id: "s8-volume-muted", page: "S8", hash: "#s8-volume-muted", focus: "chat",
      sentence: "V-B: the tutor's voice is muted, captions go on; under V-A the switch stays locked on.",
      extension: { port: "V-B only: muting the tutor's voice", host: null } },

    // S9 Preparation
    { id: "s9-preparing", page: "S9", hash: "#s9-preparing", focus: "task", next: "s5-part-new",
      sentence: "The part is being prepared: task and canvas can be used, the chat waits with its own sentence.",
      extension: null },
    { id: "s9-preparing-failed", page: "S9", hash: "#s9-preparing-failed", focus: "task",
      sentence: "Preparation failed: own sentence, Try again, Back to the parts.",
      extension: null },
  ];
})(typeof window !== "undefined" ? window : globalThis);
