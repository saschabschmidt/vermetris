"""Namen einer Einheit je nach Empfänger (11.12.2026).

Intern (App, eigene Berichte, Bank, Steuer) gilt die eigene Nummerierung (`bezeichnung`).
In Schreiben an Mieter und Verwaltung erscheint sie nicht; dort steht die Nummer im Haus
(Hausverwaltung, Klingel, Briefkasten) oder, wenn keine erfasst ist, nur der Typ.
"""


def intern(einheit) -> str:
    return einheit.bezeichnung or einheit.typ or f"Einheit {einheit.id}"


def extern(einheit) -> str:
    nummer = (getattr(einheit, "nummer_im_haus", None) or "").strip()
    return nummer or einheit.typ or "Einheit"
