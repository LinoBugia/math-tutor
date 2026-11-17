# Math Tutor

An AI math tutor. A learner works on an exercise on a canvas and talks or chats with a tutor agent. The tutor knows the exercise, the learner's sheet and a reference solution; the reference solution never reaches the browser.

## Where it is heading

- **Oracle as a sub-agent:** an oracle agent on the voice platform solves the exercise and hands the solution to the backend, which passes it on to the tutor.
- **New chat:** a volume switch, a dictation microphone and a separate voice mode.
- **User accounts:** sign in, pick an exercise, resume an earlier session.
- **Later:** public deployment.

## Status

The first prototype is built and tested. Its code is now in this repository and is being rebuilt.

| Step | State |
| --- | --- |
| Move the code into this repository | done |
| Spike: oracle as a sub-agent | in progress |
| Checks and CI | next |
| Oracle as a sub-agent | planned |
| Chat rework | planned |
| User accounts | planned |

## Layout

- `math-tutor-poc/` – client (React, TypeScript, Excalidraw, MathLive)
- `tutor-intelligence-host/` – host (Python, FastAPI, SQLite)
- `symbol-taxonomie/` – master data for math symbols

Conventions and check commands are in [CLAUDE.md](CLAUDE.md).
