"""**The admin realm** — the third realm, and what it lets an operator see (order 43).

```text
127.0.0.1:8080   client and agent realm   — browser, tools, /health
127.0.0.1:8081   agent realm only         — the tunnel
127.0.0.1:8082   admin realm only         — the console
```

## Why a third realm

The console shows solutions, raw model answers and the configuration. It belongs
to **neither** of the two realms there were: the client realm never carries
solution content, and the agent realm is what the open net reaches.

> **Invariante S gilt dem Schülerbrowser.** Kein Feld mit Lösungsbezug verlässt
> den Client-Realm. Der Admin-Realm ist ein dritter Realm mit eigener Tür,
> eigenem Schlüssel und eigenem Listener — und aus dem Client-Realm und dem
> Agent-Realm **nicht erreichbar**.
>
> — order 43 §2 (`43-admin-konsole-sehen.md`), quoted, not translated

## Where what stands

| File | What it holds |
|---|---|
| `router.py` | every admin route, and `PURPOSES`: the one purpose each route carries |
| `views.py` | what the routes show — read with **the same functions as the command line** |
| `workshop.py` | order 44: the manual's probes, their raw answers, the verdict from them |
| `setting.py` | order 45: what the console **sets** — configuration rows, prompt versions, keys |
| `lamps.py` | the seven checks of `docs/betrieb.md` §6, in order, the first red one ends the list |
| `gate.py` | `AdminGate`: the ASGI shell of the third listener, and the mark it leaves |
| `console.py` | the console document: three static files, served as one |
| `static/` | HTML, CSS, JavaScript. No build step, no framework, nothing from the net |

The door itself — key, mark, rejection — is enforced in
`app/core/middleware.AdminRealmMiddleware`, next to the agent realm's, by the
same `Pfadmuster` and therefore by the same path normal form. The start check
over the three realms is `app/aussen.pruefe_realmgrenze()`.

## What this realm does, and what it does not — in this order

**It reads — except at the routes named in `router.WRITING_ROUTES`.** Order 44
built the workshop: it runs what the manual runs. Three routes leave rows
behind (a real solve, a real reconsult, a single module run); they are a list
with a reason and their tables per entry, each answers to `POST` alone, and the
two that can cost money need the subexercise named a second time.
`tests/integration/test_admin_reads_only.py` fingerprints the database around
**every other** registered route, and reports an entry of the list that changes
nothing.

**Since order 45 it sets.** Six more routes write — configuration rows, prompt
versions, keys — and they stand in a **second list by kind**
(`router.SETTING_ROUTES`), because what holds them narrow is different: their
tables, exactly the expected change row by row, and *a refused value changes
nothing* (`tests/integration/test_admin_setting.py`). Every one of them ends in
the function the command line ends in (`setting.py`); `init` is not among them,
and no key is ever shown again after it was entered. Curated content comes with
order 46.
"""
