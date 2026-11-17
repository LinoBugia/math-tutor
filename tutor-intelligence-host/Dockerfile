# Tutor Intelligence Host — persistenter Container
#
# Zwei Stufen. Die erste baut die virtuelle Umgebung aus dem Lockfile, die zweite
# enthaelt nur Laufzeit und Anwendungscode: kein uv, kein Compiler, kein Cache.
#
# Reproduzierbar heisst hier `--frozen`: der Build scheitert, wenn `uv.lock` nicht
# zu `pyproject.toml` passt, statt still eine andere Version aufzuloesen.

# --- Stufe 1: Abhaengigkeiten ---------------------------------------------------

FROM python:3.12-slim AS builder

# uv aus dem offiziellen Image, auf eine Version festgenagelt. Ein "latest" waere
# hier die eine Stelle, an der ein Build morgen anders ausfaellt als heute.
COPY --from=ghcr.io/astral-sh/uv:0.12.5 /uv /usr/local/bin/uv

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never

WORKDIR /srv

# Erst nur die Manifeste: solange sich Lockfile und pyproject nicht aendern,
# bleibt diese Schicht im Cache und ein Codewechsel baut in Sekunden.
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

# Dann der Code und die Installation des Projekts selbst.
COPY app ./app

# Die versionierten Prompts. Ohne sie scheitert im Container **jeder** Modullauf
# mit `service_not_ready` / `prompt_unavailable`: `app/oracle/prompts.py` laedt
# sie zur Laufzeit aus `<Anwendungswurzel>/prompts/` und kennt keinen Ersatztext.
# Gemeldet in Bericht 21 §10.6, behoben in Auftrag 22 §2.6.
COPY prompts ./prompts

RUN uv sync --frozen --no-dev --no-editable

# --- Stufe 2: Laufzeit ----------------------------------------------------------

FROM python:3.12-slim AS runtime

# Nicht-Root. Feste UID/GID, damit ein spaeter gemountetes Volume vorhersagbare
# Rechte hat; ohne Login-Shell und ohne Heimatverzeichnis, weil beides niemand
# braucht und beides Angriffsflaeche waere.
RUN groupadd --system --gid 10001 tutor \
 && useradd --system --uid 10001 --gid tutor --no-create-home --shell /usr/sbin/nologin tutor

# PYTHONPATH ist hier **nicht** Kosmetik, sondern die zweite Haelfte der
# Promptbehebung. Das Projekt wird mit `--no-editable` installiert, `import app`
# faende also die Kopie in `site-packages`. `PROMPT_ROOT` rechnet von
# `app/oracle/prompts.py` drei Ebenen hoch und zeigte dann auf
# `<venv>/lib/pythonX.Y/site-packages/prompts` — ein Ordner, den niemand fuellt.
#
# Mit `/srv` auf dem Suchpfad gewinnt `/srv/app` (PYTHONPATH liegt vor
# site-packages), und `PROMPT_ROOT` zeigt auf `/srv/prompts`. Gemessen: ohne
# diese Zeile scheitert `PromptLoader.exercise()` im Containerlayout mit
# „Promptdatei nicht lesbar", mit ihr laedt sie den Prompt.
#
# Die Alternative waere, `prompts/` in das site-packages-Verzeichnis zu kopieren.
# Das hartkodierte die Python-Nebenversion im Pfad: ein Wechsel auf
# `python:3.13-slim` legte die Prompts still an einer Stelle ab, die niemand
# liest, und der Fehler zeigte sich erst zur Laufzeit.
ENV PATH="/srv/.venv/bin:$PATH" \
    PYTHONPATH="/srv" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    TIH_ENVIRONMENT=production \
    TIH_HOST=0.0.0.0 \
    TIH_PORT=8080

WORKDIR /srv

COPY --from=builder --chown=root:root /srv/.venv /srv/.venv

# Der Code gehoert root und ist fuer den Dienstnutzer nur lesbar: ein
# kompromittierter Prozess kann seine eigene Anwendung nicht ueberschreiben.
COPY --chown=root:root app ./app

# Dasselbe fuer die Prompts. Sie tragen die gesamte Vertrauens- und
# Sicherheitsgrenze des Oracle; ein Prozess, der sie ueberschreiben koennte,
# koennte seine eigenen Regeln umschreiben.
COPY --from=builder --chown=root:root /srv/prompts ./prompts

USER tutor

EXPOSE 8080

# Healthcheck ohne curl: das slim-Image hat keins, und es nachzuinstallieren
# waere ein weiteres Paket im Laufzeitbild. Python ist ohnehin da.
HEALTHCHECK --interval=30s --timeout=3s --start-period=5s --retries=3 \
    CMD ["python", "-c", "import urllib.request,sys;\
sys.exit(0) if urllib.request.urlopen('http://127.0.0.1:8080/health/live', timeout=2).status == 200 else sys.exit(1)"]

CMD ["tutor-host"]
