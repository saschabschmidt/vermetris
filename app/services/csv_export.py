"""Textfelder für Tabellenexporte sicher ausgeben."""


def csv_text(wert: object) -> str:
    """Freitext schützen, wenn ein Tabellenprogramm ihn als Formel lesen könnte."""
    text = str(wert)
    if text.lstrip(" \t\r\n").startswith(("=", "+", "-", "@")):
        return "'" + text
    return text
