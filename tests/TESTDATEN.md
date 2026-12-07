# Testdaten-Konvention

Alle Testdaten in `tests/`, `tests/fixtures/`, `docs/testdaten/` und `frontend/e2e/`
sind synthetisch:

- **Personen- und Firmennamen** tragen das Präfix `TEST-`, z. B. `TEST-Becker`,
  `TEST-Hausverwaltung`, `TEST-Bank`. Ausnahme sind Platzhalter wie
  `Beispiel Hausverwaltung` in den Bankdateien unter `docs/testdaten/`.
- **IBANs** dürfen nur aus der folgenden Liste dokumentierter Beispiel-IBANs
  stammen (alle mit gültiger Prüfziffer nach ISO 13616 / mod-97):

  | IBAN (mit Leerzeichen) | IBAN (ohne Leerzeichen) |
  | --- | --- |
  | DE89 3704 0044 0532 0130 00 | DE89370400440532013000 |
  | DE02 1203 0000 0000 2020 51 | DE02120300000000202051 |
  | DE44 5001 0517 5407 3249 31 | DE44500105175407324931 |

- **Beträge** in Golden-Dateien (`tests/fixtures/q5_golden/`) dürfen bei
  Namensänderungen nicht verändert werden; nur Namen werden mit `TEST-`
  präfixiert und die Golden-Dateien neu erzeugt.

Der Test `tests/test_testdaten_konvention.py` prüft die IBAN-Regel automatisch.
