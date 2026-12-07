"""ASGI-Middlewares ohne BaseHTTPMiddleware-Response-Wrapping.

Reine ASGI-Middlewares leiten http.response.body unveraendert weiter.
Damit haengen wir bei PATCH/POST nicht von BaseHTTPMiddleware und dessen
internem Streaming-/Task-Mechanismus ab.
"""
from __future__ import annotations

from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app import betrieb, security
from app.db import SessionLocal
from app.services.audit import akteur_benutzer_id
from app.zugriff import OHNE_SITZUNG


class WartungstorMiddleware:
    """Aendernde Anfragen waehrend einer Sicherungsmomentaufnahme ablehnen."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["method"] in security.SAFE_METHODS:
            await self.app(scope, receive, send)
            return

        from app.services.sicherung import TOR

        if not TOR.betreten():
            antwort = JSONResponse(
                status_code=503,
                content={
                    "detail": (
                        "Die Datensicherung erstellt gerade einen Stand (wenige Sekunden). "
                        "Bitte gleich noch einmal versuchen."
                    )
                },
                headers={"Retry-After": "5", "Cache-Control": "no-store"},
            )
            await antwort(scope, receive, send)
            return

        try:
            # Die Schreibsperre bleibt bis zum vollstaendigen ASGI-Response-Ende
            # aktiv, auch bei Ausnahmen/Client-Abbruch.
            await self.app(scope, receive, send)
        finally:
            TOR.verlassen()


def _sitzungsakteur(factory, token: str, aktualisieren: bool) -> tuple[int, frozenset[str], security.Sitzungsfristen | None] | None:
    with factory() as db:
        ergebnis = security.sitzung_lesen(db, token)
        if ergebnis is None:
            return None
        sitzung, konto = ergebnis
        benutzer_id = konto.id
        rollen = security.aktive_rollen(db, benutzer_id)
        if not rollen:
            return None
        fristen = security.sitzung_aktualisieren(db, sitzung) if aktualisieren else None
        if aktualisieren and fristen is None:
            return None
        return benutzer_id, rollen, fristen


class LoginSchutzMiddleware:
    """Session, Origin und CSRF vor dem Router pruefen, ohne Body-Buffering."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        request = Request(scope, receive)
        oeffentlich = not betrieb.lan_modus()
        if oeffentlich:
            if not getattr(request.app.state, "oeffentlicher_start_geprueft", False):
                await JSONResponse(
                    status_code=503, content={"detail": "Die Startprüfung für den öffentlichen Betrieb fehlt."},
                    headers={"Cache-Control": "no-store"},
                )(scope, receive, send)
                return
            if not (betrieb.interner_healthcheck(request) or betrieb.oeffentlicher_transport_gueltig(request)):
                await JSONResponse(
                    status_code=403, content={"detail": "Der öffentliche Zugriff erfordert den konfigurierten HTTPS-Proxy."},
                    headers={"Cache-Control": "no-store"},
                )(scope, receive, send)
                return

        aendernd = request.method not in security.SAFE_METHODS
        if aendernd and (not security.origin_gueltig(request)
                         or (oeffentlich and not betrieb.oeffentliche_origin_gueltig(request))):
            await JSONResponse(
                status_code=403, content={"detail": "Ungültige Anfrage-Origin."},
                headers={"Cache-Control": "no-store"},
            )(scope, receive, send)
            return

        benutzer_id = None
        fristen = None
        if security.index_token_zugelassen(request):
            request.state.index_token = True
        elif (request.method, request.url.path) not in OHNE_SITZUNG:
            token = request.cookies.get(security.COOKIE_NAME)
            factory = getattr(request.app.state, "auth_session_factory", SessionLocal)
            csrf_ok = not aendernd or (token is not None and security.request_csrf_gueltig(request, token))
            akteur = await run_in_threadpool(_sitzungsakteur, factory, token, csrf_ok) if token else None
            if akteur is None:
                await JSONResponse(
                    status_code=401, content={"detail": "Anmeldung erforderlich."},
                    headers={"Cache-Control": "no-store"},
                )(scope, receive, send)
                return
            if not csrf_ok:
                await JSONResponse(
                    status_code=403, content={"detail": "Ungültiger CSRF-Schutz."},
                    headers={"Cache-Control": "no-store"},
                )(scope, receive, send)
                return

            benutzer_id, request.state.benutzer_rollen, fristen = akteur
            request.state.benutzer_id = benutzer_id

        async def antwort_header(message: Message) -> None:
            if message["type"] == "http.response.start":
                header = MutableHeaders(scope=message)
                header["Cache-Control"] = "no-store"
                if fristen is not None and 200 <= message["status"] < 300:
                    for name, wert in fristen.header().items():
                        # Eine Route mit Session-Rotation setzt die neuen Fristen selbst.
                        header.setdefault(name, wert)
            await send(message)

        kontext = akteur_benutzer_id.set(benutzer_id)
        try:
            await self.app(scope, receive, antwort_header)
        finally:
            akteur_benutzer_id.reset(kontext)
