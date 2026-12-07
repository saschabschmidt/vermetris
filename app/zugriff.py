"""Explizite Berechtigungen der API-Routen."""

from dataclasses import dataclass

from fastapi import Depends, HTTPException, Request


# Login und Health sind öffentlich. Die Einlösung prüft ihren eigenen Einmalnachweis.
OHNE_SITZUNG = {
    ("GET", "/health"), ("POST", "/auth/login"), ("POST", "/auth/ruecksetzung"),
    ("POST", "/auth/totp/anmeldung-bestaetigen"),
}


@dataclass(frozen=True)
class Zugriffsregel:
    zugang: str

    async def __call__(self, request: Request) -> None:
        rollen = getattr(request.state, "benutzer_rollen", frozenset())
        erlaubt = (
            self.zugang in {"oeffentlich", "ruecksetzung", "totp_vorstufe"}
            and (request.method, request.url.path) in OHNE_SITZUNG
        ) or (
            self.zugang == "eigenes_konto" and bool(rollen)
        ) or (
            self.zugang in {"admin", "index", "bestand_lesen", "eigentuemer_lesen", "eigentuemer_vorschlag"} and "admin" in rollen
        ) or (
            self.zugang in {"bestand_lesen", "eigentuemer_lesen", "eigentuemer_vorschlag"} and "eigentuemer" in rollen
        ) or (
            self.zugang == "index" and getattr(request.state, "index_token", False)
        )
        if not erlaubt:
            raise HTTPException(403, "Für diese Aktion fehlt die Berechtigung.")


oeffentlich = Depends(Zugriffsregel("oeffentlich"))
ruecksetzen_mit_token = Depends(Zugriffsregel("ruecksetzung"))
totp_vorstufe = Depends(Zugriffsregel("totp_vorstufe"))
eigenes_konto = Depends(Zugriffsregel("eigenes_konto"))
nur_admin = Depends(Zugriffsregel("admin"))
bestand_lesen = Depends(Zugriffsregel("bestand_lesen"))
eigentuemer_lesen = Depends(Zugriffsregel("eigentuemer_lesen"))
# Schreibende Eigentümerwege (Vorschlag, Bestätigung, Widerruf). Die Route prüft Beteiligung und Version selbst.
eigentuemer_vorschlag = Depends(Zugriffsregel("eigentuemer_vorschlag"))
admin_oder_index = Depends(Zugriffsregel("index"))


async def explizite_regel_pruefen(request: Request) -> None:
    route = request.scope.get("route")
    regeln = [d for d in getattr(route, "dependencies", ()) if isinstance(d.dependency, Zugriffsregel)]
    if len(regeln) != 1:
        raise HTTPException(403, "Die Route hat keine eindeutige Zugriffsregel.")
