"""Konfiguration über echte Umgebungsvariablen.

Diese Datei existiert wegen eines gefundenen Fehlers, nicht aus Vollständigkeit.

Alle übrigen Tests konstruieren `Settings(...)` direkt mit Python-Werten. Der
Container tut das nicht — er setzt Umgebungsvariablen. Dazwischen liegt eine
Schicht, die pydantic-settings selbst mitbringt: Felder mit komplexem Typ werden
als JSON gelesen, **bevor** ein Validator läuft. `TIH_CORS_ALLOW_ORIGINS=http://…`
war deshalb ein Startabbruch, obwohl 178 Tests grün waren und `.env.example`
genau diese Schreibweise vorschlug.

Deshalb wird hier der Weg geprüft, den der Betrieb wirklich geht.
"""

from __future__ import annotations

import pathlib

import pytest

from app.core.config import OracleProviderSettings, Settings

ENV_BEISPIEL = pathlib.Path(__file__).parent.parent.parent / ".env.example"


def lies_env_beispiel() -> dict[str, str]:
    """Liest die ausgelieferte Vorlage so, wie eine Shell sie lesen würde."""
    werte: dict[str, str] = {}
    for zeile in ENV_BEISPIEL.read_text(encoding="utf-8").splitlines():
        blank = zeile.strip()
        if not blank or blank.startswith("#") or "=" not in blank:
            continue
        name, _, wert = blank.partition("=")
        werte[name.strip()] = wert.strip()
    return werte


def test_env_beispiel_startet_den_host_wirklich(monkeypatch: pytest.MonkeyPatch) -> None:
    """Der Pflichttest dieser Datei: die Vorlage muss funktionieren.

    Eine `.env.example`, die beim Kopieren einen Startabbruch erzeugt, ist
    schlimmer als keine — sie wird geglaubt.
    """
    for name, wert in lies_env_beispiel().items():
        monkeypatch.setenv(name, wert)

    settings = Settings()

    assert settings.environment == "development"
    assert settings.cors_allow_origins == ["http://localhost:5173"]
    assert settings.max_request_bytes == 12 * 1024 * 1024
    assert settings.oracle.provider is None
    # Die Vorlage schaltet niemanden scharf: Wer sie kopiert, gibt kein Geld aus.
    assert settings.oracle.branch == "replay"
    assert settings.check_provider_branch() == []


def test_env_beispiel_nennt_alle_bekannten_variablen() -> None:
    """Eine Vorlage mit vergessener Variable führt zu Konfiguration per Zufall."""
    beispiel = lies_env_beispiel()
    auskommentiert = {
        zeile.strip().lstrip("# ").split("=")[0]
        for zeile in ENV_BEISPIEL.read_text(encoding="utf-8").splitlines()
        if zeile.strip().startswith("# TIH_")
    }
    genannt = set(beispiel) | auskommentiert

    hostfelder = (name for name in Settings.model_fields if name != "oracle")
    erwartet = {f"TIH_{name.upper()}" for name in hostfelder}
    # Aus `model_fields` abgeleitet und nicht mehr von Hand aufgezaehlt: Die
    # Handliste war selbst die Luecke, die dieser Test schliessen soll — ein
    # neues Providerfeld (Auftrag 25a: `branch`) waere darin nicht aufgetaucht.
    erwartet |= {
        f"TIH_ORACLE_{name.upper()}" for name in OracleProviderSettings.model_fields
    }

    assert erwartet <= genannt, f"fehlt in .env.example: {sorted(erwartet - genannt)}"


def test_env_beispiel_enthaelt_keine_echten_werte() -> None:
    """Kein Schlüssel, keine Anbieter-URL — nur Namen und sichere Platzhalter."""
    inhalt = ENV_BEISPIEL.read_text(encoding="utf-8")

    for verdaechtig in ("sk-", "sk_", "xi-api", "Bearer ", "AKIA", "https://api."):
        assert verdaechtig not in inhalt

    # Ein Schluesselname darf hoechstens auskommentiert vorkommen. Steht er
    # unkommentiert in der Vorlage, traegt er einen Wert — und sei es einen
    # ausgedachten, den jemand fuer echt haelt.
    for name in lies_env_beispiel():
        assert not name.endswith(("API_KEY", "TOKEN", "SECRET")), (
            f"{name} steht mit Wert in der Vorlage"
        )


@pytest.mark.parametrize(
    ("wert", "erwartet"),
    [
        ("http://localhost:5173", ["http://localhost:5173"]),
        ("http://a.test,http://b.test", ["http://a.test", "http://b.test"]),
        ("http://a.test , http://b.test ", ["http://a.test", "http://b.test"]),
        ('["http://a.test","http://b.test"]', ["http://a.test", "http://b.test"]),
        ("", []),
    ],
)
def test_cors_allowlist_aus_der_umgebung(
    monkeypatch: pytest.MonkeyPatch, wert: str, erwartet: list[str]
) -> None:
    """Kommagetrennt ist der Normalfall; JSON bleibt zusätzlich möglich."""
    monkeypatch.setenv("TIH_CORS_ALLOW_ORIGINS", wert)

    assert Settings().cors_allow_origins == erwartet


def test_zahlen_und_wahrheitswerte_aus_der_umgebung(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TIH_PORT", "9999")
    monkeypatch.setenv("TIH_MAX_REQUEST_BYTES", "2048")
    monkeypatch.setenv("TIH_LOG_JSON", "false")

    settings = Settings()

    assert settings.port == 9999
    assert settings.max_request_bytes == 2048
    assert settings.log_json is False
    # `TIH_SESSION_TTL_SECONDS` stand hier bis Auftrag 30. Es gibt keine Sitzung
    # mehr, deren Lebensdauer er begrenzen koennte (Redesign §9.1) — und ein
    # Test, der ihn weiter setzte, waere gruen, ohne etwas zu pruefen: `Settings`
    # hat `extra="ignore"`.
    assert "session_ttl_seconds" not in Settings.model_fields


def test_der_providernamespace_ist_abgegrenzt(monkeypatch: pytest.MonkeyPatch) -> None:
    """Ein Providerschlüssel entsteht nur aus seinem eigenen Namespace.

    Bis Auftrag 18 stand hier die Trennung `TIH_OCR_*` gegen `TIH_ORACLE_*`. Der
    OCR-Namespace ist mit dem Übersetzerdienst gegangen; geprüft wird dieselbe
    Eigenschaft gegen die verbliebenen Nachbarn: weder eine hostweite noch eine
    fremde Variable darf in den Providernamespace durchschlagen. Sonst könnte
    eine gleichnamige Variable aus einer anderen Anwendung ihn stillschweigend
    konfigurieren.
    """
    monkeypatch.setenv("TIH_API_KEY", "platzhalter-host")
    monkeypatch.setenv("API_KEY", "platzhalter-fremd")
    monkeypatch.setenv("TIH_ORACLE_PROVIDER", "platzhalter-provider")

    settings = Settings()

    assert settings.oracle.provider == "platzhalter-provider"
    assert settings.oracle.api_key is None
    assert settings.oracle.configured is False  # ohne eigenen Schluessel nie


def test_schluessel_erscheint_nicht_in_der_darstellung(monkeypatch: pytest.MonkeyPatch) -> None:
    """`SecretStr` verhindert, dass ein Schlüssel in Log oder Traceback rutscht."""
    monkeypatch.setenv("TIH_ORACLE_API_KEY", "streng-geheim-123")

    settings = Settings()

    assert "streng-geheim-123" not in repr(settings)
    assert "streng-geheim-123" not in str(settings.oracle)
    assert settings.oracle.api_key is not None
    assert settings.oracle.api_key.get_secret_value() == "streng-geheim-123"


def test_ungueltiges_log_level_wird_abgelehnt(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TIH_LOG_LEVEL", "GESPRAECHIG")

    with pytest.raises(ValueError, match="log_level"):
        Settings()
