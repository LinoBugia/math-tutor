"""Betreiberwerkzeug fuer die SQLite-Datenbank des Hosts (Auftrag 27).

Anlegen, migrieren, Prompts und Symbol-Stammdaten einspielen, Konfiguration
lesen und setzen, Transkripte ansehen. **Der einzige Ort, der die Datenbank
schreibend anfasst, ausser dem Transkriptschreiber.**

Getrennt von `tools/oracle_dev/`, weil es etwas anderes tut: Der Dev-Flow faehrt
das Oracle, dieses Werkzeug pflegt seinen Untergrund. Die AST-Zusagen des
Dev-Flows (keine eigene Eingabeklasse, nur Vertragsmodelle) gelten dort und
haetten hier keinen Sinn — hier gibt es keine Eingabe von aussen, nur Dateien,
die wir selbst geschrieben haben.
"""
