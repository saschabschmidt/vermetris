import asyncio
import os
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Request
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.openapi.docs import get_redoc_html, get_swagger_ui_html, get_swagger_ui_oauth2_redirect_html
from fastapi.responses import JSONResponse
from app import betrieb, security
from app.http_middleware import LoginSchutzMiddleware, WartungstorMiddleware
from app.db import SessionLocal
from sqlalchemy.exc import IntegrityError

import logging

from app.db import assert_database_at_head
from app.services.dokumente import ablage_pruefen
from app.zugriff import explizite_regel_pruefen, nur_admin, oeffentlich

# Das Schema wird ausschließlich über Alembic verwaltet (`alembic upgrade head`).
# Die App legt keine Tabellen an, sondern bricht mit klarer Meldung ab,
# wenn die Datenbank nicht auf dem aktuellen Migrationsstand ist.
async def on_startup() -> None:
    security.config_validieren()
    betrieb.start_pruefen(sicheres_cookie=security.cookie_secure())
    assert_database_at_head()
    # Datensicherung: nach einem Neustart können keine Läufe mehr aktiv sein.
    from app.services import basiszins, benutzer, sicherung
    with SessionLocal() as db:
        benutzer.bootstrap(db)
        sicherung.abgebrochene_markieren(db)
        basiszins.ergaenzen(db)
    # Dokumentenablage prüfen: Fehlt sie, läuft die App trotzdem, Dokumente antworten mit 503.
    status = ablage_pruefen()
    if status.verfuegbar:
        logging.getLogger("vermetris").info("Dokumentenablage: %s", status.pfad)
    else:
        logging.getLogger("vermetris").error("Dokumentenablage nicht verfügbar: %s", status.meldung)


async def _planer() -> None:
    """Prüft jede Minute, ob eine geplante Datensicherung fällig ist (ein Prozess, siehe Dockerfile)."""
    from app.services import sicherung
    while True:
        await asyncio.sleep(60)
        def schritt() -> None:
            from app.services import vpi_genesis
            with SessionLocal() as db:
                sicherung.planer_schritt(db)
            with SessionLocal() as db:
                vpi_genesis.planer_schritt(db)
        try:
            await asyncio.to_thread(schritt)
        except Exception:  # noqa: BLE001 – der Planer darf nicht sterben
            logging.getLogger("vermetris").exception("Planer der Datensicherung")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    _app.state.oeffentlicher_start_geprueft = False
    await on_startup()
    _app.state.oeffentlicher_start_geprueft = not betrieb.lan_modus()
    planer = asyncio.create_task(_planer()) if os.environ.get("VERMETRIS_PLANER", "an") != "aus" else None
    try:
        yield
    finally:
        _app.state.oeffentlicher_start_geprueft = False
        if planer is not None:
            planer.cancel()


app = FastAPI(
    title="Vermetris API",
    description="Selbst gehostete Immobilienverwaltung",
    lifespan=lifespan,
    dependencies=[Depends(explizite_regel_pruefen)],
    openapi_url=None,
    docs_url=None,
    redoc_url=None,
)


# Aussen zuerst Login/CSRF, innen das Wartungstor (gleiche Reihenfolge wie bisher).
# Pure ASGI vermeidet das Response-Wrapping von BaseHTTPMiddleware.
app.add_middleware(WartungstorMiddleware)
app.add_middleware(LoginSchutzMiddleware)


@app.exception_handler(IntegrityError)
async def integrity_error_handler(request: Request, exc: IntegrityError) -> JSONResponse:
    """Verletzte Fremdschlüssel/Pflichtfelder ergeben 409 statt 500."""
    if request.method == "DELETE":
        detail = "Löschen nicht möglich: Es gibt abhängige Datensätze. Bitte zuerst diese entfernen."
    else:
        detail = "Die Änderung verletzt die Datenintegrität, zum Beispiel weil ein verknüpfter Datensatz fehlt."
    return JSONResponse(status_code=409, content={"detail": detail})


@app.exception_handler(RequestValidationError)
async def validation_error_handler(request: Request, exc: RequestValidationError):
    pfad = request.url.path
    if pfad.startswith("/auth/") or pfad == "/benutzer" or pfad.startswith("/benutzer/") or pfad == "/einstellungen/sicherung/notfallblatt":
        # Validierungsfehler dieser Routen dürfen keine Passwörter oder Tokens spiegeln.
        return JSONResponse(status_code=422, content={"detail": "Ungültige Eingabe."})
    return await request_validation_exception_handler(request, exc)


@app.api_route("/openapi.json", methods=["GET", "HEAD"], include_in_schema=False, dependencies=[nur_admin])
async def openapi_json():
    return JSONResponse(app.openapi())


@app.api_route("/docs", methods=["GET", "HEAD"], include_in_schema=False, dependencies=[nur_admin])
async def swagger(request: Request):
    root_path = request.scope.get("root_path", "").rstrip("/")
    return get_swagger_ui_html(
        openapi_url=root_path + "/openapi.json",
        title=app.title + " - Swagger UI",
        oauth2_redirect_url=root_path + "/docs/oauth2-redirect",
    )


@app.api_route("/docs/oauth2-redirect", methods=["GET", "HEAD"], include_in_schema=False, dependencies=[nur_admin])
async def swagger_oauth_redirect():
    return get_swagger_ui_oauth2_redirect_html()


@app.api_route("/redoc", methods=["GET", "HEAD"], include_in_schema=False, dependencies=[nur_admin])
async def redoc(request: Request):
    root_path = request.scope.get("root_path", "").rstrip("/")
    return get_redoc_html(openapi_url=root_path + "/openapi.json", title=app.title + " - ReDoc")


@app.get("/health", dependencies=[oeffentlich])
async def health():
    return {"status": "ok"}


# Router registrieren
from app.api import eigentum, audit, auth, benutzer
app.include_router(eigentum.router)
app.include_router(audit.router)
app.include_router(auth.router)
app.include_router(benutzer.router)


from app.api import immobilien, objektaenderungen, suche
app.include_router(immobilien.router)
app.include_router(objektaenderungen.router)
app.include_router(suche.router)

from app.api import reports
app.include_router(reports.router)

from app.api import betriebskosten, empfangskonten, miete, mietzugriff
app.include_router(betriebskosten.router)
app.include_router(miete.router)
app.include_router(mietzugriff.router)
app.include_router(empfangskonten.router)

from app.api import uebergaben
app.include_router(uebergaben.router)

from app.api import einheiten
app.include_router(einheiten.router)

from app.api import grundrisse
app.include_router(grundrisse.router)

from app.api import finanzierung
app.include_router(finanzierung.router)

from app.api import darlehensgruppen
app.include_router(darlehensgruppen.router)

from app.api import tilgungsersatz
app.include_router(tilgungsersatz.router)

from app.api import dokumente
app.include_router(dokumente.router)

from app.api import anschaffungspruefung, erwerbe, kaufpreisaufteilung
app.include_router(erwerbe.router)
app.include_router(kaufpreisaufteilung.router)
app.include_router(anschaffungspruefung.router)

from app.api import ausgaben, ausgabengruppen
app.include_router(ausgaben.router)
app.include_router(ausgabengruppen.router)

from app.api import bewirtschaftung
from app.api import ruecklagen
from app.api import steuer
from app.api import bewertungen, mietwert
from app.api import darlehensplan
from app.api import kennzahlen
app.include_router(bewirtschaftung.router)
app.include_router(ruecklagen.router)
from app.api import weg
app.include_router(weg.router)
app.include_router(steuer.router)
from app.api import steuer_q5
app.include_router(steuer_q5.router)
app.include_router(bewertungen.router)
app.include_router(mietwert.router)
app.include_router(darlehensplan.router)
app.include_router(kennzahlen.router)

from app.api import bank, banktabellen, bankzugriff, datev
app.include_router(bankzugriff.router)
app.include_router(bank.router)
app.include_router(datev.router)
app.include_router(banktabellen.router)

from app.api import darlehenszahlungen
app.include_router(darlehenszahlungen.router)

from app.api import anmietungen
app.include_router(anmietungen.router)

from app.api import indexmiete
app.include_router(indexmiete.router)

from app.api import einstellungen
app.include_router(einstellungen.router)

from app.api import analytics
app.include_router(analytics.router)

from app.api import szenarien
app.include_router(szenarien.router)

from app.api import konto
app.include_router(konto.router)

from app.api import basiszins, mahnwesen

app.include_router(basiszins.router)
app.include_router(mahnwesen.router)
