"""Notfallblatt der Datensicherung (B-3/B-4, 23.11.2026): Passwort und Wiederherstellung zum Ausdrucken.

Ohne das Sicherungspasswort lässt sich keine Sicherung wiederherstellen – auch nicht von Vermetris selbst.
"""
from __future__ import annotations

import io
from xml.sax.saxutils import escape

from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, Preformatted, SimpleDocTemplate, Spacer

from app import zeitbasis
from app.reports import stil
from app.models_extensions import SicherungZiel
from app.services.sicherung import ziel_anzeige


def notfallblatt(passwort: str, ziele: list[SicherungZiel]) -> bytes:
    puffer = io.BytesIO()
    doc = SimpleDocTemplate(puffer, pagesize=A4, leftMargin=20 * mm, rightMargin=20 * mm, topMargin=18 * mm, bottomMargin=18 * mm,
                            title="Vermetris – Notfallblatt Datensicherung")
    st = getSampleStyleSheet()
    # Passwort und Befehle in Festbreite; Liberation Mono statt Courier, das nur Windows-1252 kennt
    gross = ParagraphStyle("pw", parent=st["Code"], fontName=stil.SCHRIFT_MONO, fontSize=15, leading=20, spaceBefore=4, spaceAfter=4)
    code = ParagraphStyle("code", parent=st["Code"], fontName=stil.SCHRIFT_MONO, fontSize=8.5, leading=11)
    s: list = [
        Paragraph("Vermetris – Notfallblatt Datensicherung", st["Title"]),
        Paragraph(f"Erstellt am {zeitbasis.ortszeit():%d.%m.%Y %H:%M}. Ausdrucken und sicher aufbewahren, getrennt vom Rechner mit Vermetris "
                  "und nicht zusammen mit den Sicherungsdatenträgern.", st["Normal"]),
        Spacer(1, 6 * mm),
        Paragraph("Sicherungspasswort (restic)", st["Heading2"]),
        Preformatted(passwort, gross),
        Paragraph("Ohne dieses Passwort ist keine Wiederherstellung möglich. Groß- und Kleinschreibung beachten, "
                  "die Bindestriche gehören dazu.", st["Normal"]),
        Spacer(1, 4 * mm),
        Paragraph("Sicherungsziele", st["Heading2"]),
    ]
    if not ziele:
        s.append(Paragraph("Noch kein Ziel eingerichtet.", st["Normal"]))
    for z in ziele:
        if z.art == "lokal":
            art = "Lokaler Ordner (Pfad aus Sicht des Backends)"
        elif z.art == "webdav":
            art = f"WebDAV ({z.anbieter or 'other'})"
        else:
            art = "Netzwerkfreigabe (SMB/NAS)"
        # ziel_anzeige enthält bei SMB alle Angaben für die Wiederherstellung (Server, Port, Freigabe, Unterordner, Benutzer, Domäne), nie das Passwort.
        s.append(Paragraph(f"<b>{escape(z.name)}</b>: {escape(art)}<br/>{escape(ziel_anzeige(z))}", st["Normal"]))
        s.append(Spacer(1, 2 * mm))
    s += [
        Spacer(1, 4 * mm),
        Paragraph("Wiederherstellen (Kurzfassung)", st["Heading2"]),
        Paragraph("Ausführlich in docs/backup-restore.md. Nur bei gestopptem Vermetris und in einen leeren Ordner "
                  "(Beispiel für Docker; ohne Docker denselben Python-Befehl im Projektordner ausführen):", st["Normal"]),
        Preformatted(
            "docker compose stop backend\n"
            "mv data data-vor-restore-$(date +%Y%m%d%H%M%S) && mkdir data\n"
            "docker compose run --rm --no-deps backend \\\n"
            "  python -m scripts.sicherung_restic restore --repo /sicherung/vermetris --target /app/data\n"
            "# WebDAV statt --repo: --webdav-url <Adresse> --webdav-benutzer <Name> --webdav-ordner <Ordner>\n"
            "# SMB/NAS statt --repo: --smb-server <Server> --smb-freigabe <Freigabe> --smb-ordner <Unterordner> --smb-benutzer <Name>\n"
            "# (Angaben wie oben pro Ziel; das Skript fragt nach diesem Passwort, bei WebDAV/SMB auch nach dem Ziel-Passwort).\n"
            "docker compose up -d", code),
        Paragraph("Direkt mit restic (ohne Vermetris), lokales Ziel:", st["Normal"]),
        Preformatted("restic -r /pfad/zum/ziel/vermetris restore latest --target /tmp/vermetris-wiederhergestellt", code),
        Paragraph("Der wiederhergestellte Stand enthält database.sqlite3 (wird zu vermetris.db), den Ordner documents "
                  "(wird zu dokumente) und manifest.json mit Prüfsummen.", st["Normal"]),
        Spacer(1, 4 * mm),
        Paragraph("Nicht in der Sicherung enthalten: die .env (Login, Sitzungsgeheimnis, Schlüssel der Geheimnisablage). "
                  "Nach Verlust des Rechners neu erzeugen.", st["Normal"]),
    ]
    doc.build(s)
    return puffer.getvalue()
