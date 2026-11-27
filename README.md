# Math Tutor

An AI math tutor that guides learners through an exercise instead of handing them the answer.

## Concept

A learner works on a math exercise on a canvas: they draw and write by hand, type formulas with a math keyboard and pick symbols from a palette. Next to the canvas, a tutor agent chats or talks with them. The tutor sees the exercise and the learner's sheet and knows a reference solution, so it can ask the right questions and spot mistakes without giving the result away.

The reference solution comes from an oracle that solves the exercise before the tutor starts. The host stores it and hands it to the tutor server to server. It never reaches the browser. Today the oracle runs inside the host; wave 1 moves it to its own agent on the voice platform.

## Components

| Part | What it is |
| --- | --- |
| [`math-tutor-poc/`](math-tutor-poc/) | Client: React, Vite, TypeScript. Canvas (Excalidraw), formula input (MathLive), text and voice chat through the ElevenLabs SDK. The interface is in English and German. |
| [`tutor-intelligence-host/`](tutor-intelligence-host/) | Host: Python 3.12, FastAPI, SQLite. Runs the oracle and stores exercises, reference solutions, configuration and the symbol catalog. Three realms: one for the browser, one for the voice platform (behind a secret) and an admin console on its own listener, bound to localhost. |
| [`symbol-taxonomie/`](symbol-taxonomie/) | Master data for math symbols and classes, with build and check scripts. The host imports it into its symbol catalog. |
| [`ux-prototype/`](ux-prototype/) | Clickable prototype of the target user interface: plain HTML, CSS and JavaScript with invented data, opened straight from the file. It is the design the chat rework builds. |
| Voice platform | The tutor agent on ElevenLabs, from wave 1 also the oracle agent. Their configuration lives on the platform, not in this repository. |

## Status

The first prototype is built and tested. Its code now lives in this repository and is being rebuilt.

| Wave | Topic | Status |
|---|---|---|
| 0 | Groundwork: move the code into this repository, checks and CI, oracle sub-agent spike, UI target design | done |
| 1 | Oracle as a sub-agent on the voice platform; the host stores its solution | planned |
| 2 | Chat rework: volume switch, dictation microphone, separate voice mode | planned |
| 3 | User accounts: sign in, pick an exercise, resume an earlier session | planned |
| later | Public deployment, renaming the code to English, handwriting recognition | planned |

Wave 0 is done: the code has moved in, CI checks every push, the oracle spike is done and the UI target design is approved. Wave 1 is next. The [plan diagram](umsetzung/Codeplan_Ablauf.md) shows how the work packages fit together. The host's operating guide lives in [tutor-intelligence-host/docs/](tutor-intelligence-host/docs/) (in German). Parts of the code are still German; new code is English.

Conventions and check commands are in [CLAUDE.md](CLAUDE.md).
