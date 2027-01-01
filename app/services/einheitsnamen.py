"""Namen einer Einheit je nach Empfänger.

Intern (App, eigene Berichte, Bank, Steuer) gilt die eigene Nummerierung (`bezeichnung`).
In Schreiben an Mieter und Verwaltung erscheint sie nicht; dort steht die Nummer im Haus
(Hausverwaltung, Klingel, Briefkasten) oder, wenn keine erfasst ist, nur der Typ.
"""


def adressen(einheiten) -> str:
    """Verschiedene Adressen der Einheiten in ihrer Reihenfolge, z. B. „Weg 1, 12345 Ort; Weg 3, 12345 Ort“."""
    return "; ".join(dict.fromkeys(e.anschrift for e in einheiten if e.anschrift))


def intern(einheit) -> str:
    return einheit.bezeichnung or einheit.typ or f"Einheit {einheit.id}"


def extern(einheit) -> str:
    nummer = (getattr(einheit, "nummer_im_haus", None) or "").strip()
    return nummer or einheit.typ or "Einheit"
