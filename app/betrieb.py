"""Startvoraussetzungen und Vertrauensgrenze zum Reverse Proxy."""
from __future__ import annotations

import base64
import os
import re
from functools import lru_cache
from ipaddress import IPv4Network, IPv6Network, ip_address, ip_network
from urllib.parse import urlsplit

from starlette.requests import Request

PROXY_ENV = "VERMETRIS_TRUSTED_PROXIES"


def _modus() -> str:
    return os.environ.get("VERMETRIS_OEFFENTLICH", "false").lower()


def lan_modus() -> bool:
    return _modus() == "false"


@lru_cache(maxsize=1)
def _proxys(wert: str) -> tuple[IPv4Network | IPv6Network, ...]:
    if not wert.strip():
        return ()
    try:
        netze = tuple(ip_network(eintrag.strip()) for eintrag in wert.split(","))
        if any(netz.prefixlen == 0 or "%" in str(netz) for netz in netze):
            raise ValueError
    except ValueError:
        raise RuntimeError(f"{PROXY_ENV} muss einzelne IP-Adressen oder begrenzte CIDR-Netze enthalten.") from None
    return netze


def proxy_vertrauenswuerdig(peer: str) -> bool:
    netze = _proxys(os.environ.get(PROXY_ENV, ""))
    if not netze:
        # Bestehender LAN-Betrieb mit isoliertem Backend und überschreibendem nginx.
        return (
            lan_modus()
            and os.environ.get("VERMETRIS_TRUST_NGINX_REAL_IP", "false").lower() == "true"
        )
    try:
        adresse = ip_address(peer)
    except ValueError:
        return False
    return any(adresse in netz for netz in netze)


def _https_origin_pruefen() -> None:
    wert = os.environ.get("VERMETRIS_OEFFENTLICHE_ORIGIN", "")
    try:
        url = urlsplit(wert)
        host = url.hostname
        port = url.port
        if (
            not wert.startswith("https://") or not host or url.path or url.username is not None
            or url.password is not None or any(zeichen.isspace() for zeichen in wert)
            or any(zeichen in wert for zeichen in ("?", "#", "\\", "%"))
            or port == 0
        ):
            raise ValueError
        if ":" in host:
            if ip_address(host).version != 6:
                raise ValueError
            host = f"[{host}]"
        elif len(host) > 253 or any(
            not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label) for label in host.split(".")
        ):
            raise ValueError
        if url.netloc.lower() != (host if port is None else f"{host}:{port}"):
            raise ValueError
    except ValueError:
        raise RuntimeError("VERMETRIS_OEFFENTLICHE_ORIGIN muss eine HTTPS-Origin ohne Pfad angeben.") from None


def _geheimnis_pruefen(name: str) -> str:
    wert = os.environ.get(name, "")
    try:
        roh = base64.b64decode(wert + "=" * (-len(wert) % 4), altchars=b"-_", validate=True)
    except ValueError:
        roh = b""
    if len(roh) < 32 or base64.urlsafe_b64encode(roh).decode("ascii").rstrip("=") != wert:
        raise RuntimeError(f"{name} muss im öffentlichen Modus mindestens 32 zufällige Bytes als Base64url enthalten.")
    return wert


def start_pruefen(*, sicheres_cookie: bool) -> None:
    modus = _modus()
    if modus not in {"true", "false"}:
        raise RuntimeError("VERMETRIS_OEFFENTLICH muss true oder false sein.")
    proxys = _proxys(os.environ.get(PROXY_ENV, ""))
    if modus == "false":
        return
    if not sicheres_cookie:
        raise RuntimeError("Im öffentlichen Modus muss VERMETRIS_COOKIE_SECURE=true gesetzt sein.")
    _https_origin_pruefen()
    if not proxys:
        raise RuntimeError(f"Im öffentlichen Modus ist {PROXY_ENV} erforderlich.")
    if _geheimnis_pruefen("VERMETRIS_SESSION_SECRET") == _geheimnis_pruefen("VERMETRIS_GEHEIM_SCHLUESSEL"):
        raise RuntimeError("Sitzungsschlüssel und Schlüssel der Geheimnisablage müssen verschieden sein.")


def _peer(request: Request) -> str:
    return request.client.host if request.client else ""


def interner_healthcheck(request: Request) -> bool:
    if request.method != "GET" or request.url.path != "/health":
        return False
    try:
        return ip_address(_peer(request)).is_loopback
    except ValueError:
        return False


def oeffentlicher_transport_gueltig(request: Request) -> bool:
    origin = os.environ.get("VERMETRIS_OEFFENTLICHE_ORIGIN", "").lower()
    host = request.headers.getlist("host")
    return (
        proxy_vertrauenswuerdig(_peer(request))
        and request.headers.getlist("x-forwarded-proto") == ["https"]
        and len(host) == 1 and "https://" + host[0].lower() == origin
    )


def oeffentliche_origin_gueltig(request: Request) -> bool:
    werte = request.headers.getlist("origin")
    return not werte or (
        len(werte) == 1 and werte[0].lower() == os.environ.get("VERMETRIS_OEFFENTLICHE_ORIGIN", "").lower()
    )
