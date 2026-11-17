# Fixtures

| Datei | Prüft |
|---|---|
| `openapi_surface.json` | die Vertragsfläche des OpenAPI-Dokuments: Routen, Komponentennamen und die vollständigen Schemata des Fehlerumschlags |

Der Snapshot enthält bewusst **nicht** das gesamte Dokument. Ein vollständiger
Abzug würde bei jedem FastAPI-Update brechen, ohne dass sich am Vertrag etwas
geändert hätte — ein Test, der aus dem falschen Grund rot wird, wird bald
ignoriert.

Neu erzeugen nach einer **bewussten** Vertragsänderung:

```bash
TIH_UPDATE_SNAPSHOT=1 uv run pytest tests/contract/test_openapi_snapshot.py
```

## Was hier nicht mehr steht

Die Golden Fixtures des OCR-Vertrags (`ocr_success_*`, `ocr_partial_*`,
`ocr_contract_mismatch_request.json`, `ocr_recognition_ready_response.json`) und
ihre Dokumentation sind mit Auftrag 18 nach
`ocr-translator-service/tests/fixtures/` gewandert. Dort steht auch der
TypeScript-↔-Python-Rückrechnungsnachweis gegen
`math-tutor-poc/tests/ocr-contract.test.ts`.
