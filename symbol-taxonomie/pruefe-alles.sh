#!/bin/sh
# Vollstaendige Pruefung der Stammdaten. Kein Providerlauf, keine Netzwerkzugriffe.
set -e
cd "$(dirname "$0")"
echo "=== 1/4  Neubau aus den Quelldateien ==="
node werkzeuge/baue-klassen.mjs
node werkzeuge/baue-symbole.mjs
echo
echo "=== 2/4  Schemapruefung (Python jsonschema, Draft 2020-12) ==="
python3 werkzeuge/pruefe-schema.py
echo
echo "=== 3/4  Sachpruefung (KaTeX, Verweise, Abdeckung, Fallback-Sprache) ==="
node werkzeuge/pruefe.mjs
echo
echo "=== 4/4  Gegenproben 34 §8.2 und §8.3: eine neue Sprache ist eine Datenlieferung ==="
node werkzeuge/pruefe-neue-sprache.mjs
