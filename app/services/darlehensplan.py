"""Darlehensplan: monatlicher Plan aus den Konditionen eines Darlehens.

Grundsätze:
- Darlehensarten: Annuität, tilgungsfreie Anlaufmonate, endfällig.
- Zinsmethode 30/360 (Standard), je Darlehen act/365, act/360 oder act/act (taggenau, 365/366).
- Sondertilgungen: Die Rate bleibt, die Laufzeit wird kürzer.
- Ein Tilgungsplan der Bank (Import) dient dem Abgleich; ohne berechenbaren
  Plan wird er als Ersatz verwendet.

Zinsen laufen taggenau zwischen zwei Ereignissen (Auszahlung, Rate,
Sondertilgung) und werden mit der Rate gezahlt; je Rate auf Cent gerundet.
Der Zinssatz gilt je Tag nach den Zinsperioden (Beginn bis Ende einschließlich),
sonst der Zinssatz am Darlehen. Eine Zinsperiode kann eine neue Rate festlegen.
"""
from __future__ import annotations

import calendar
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP
from typing import Optional

from app.geld import auf_cent
from app.models import Darlehen, Tilgungsplan

NULL = Decimal("0.00")
CENT = Decimal("0.01")
MAX_MONATE = 600  # 50 Jahre


def _r(d: Decimal) -> Decimal:
    return d.quantize(CENT, rounding=ROUND_HALF_UP)


def plus_monate(d: date, n: int, tag: Optional[int] = None) -> date:
    m = d.month - 1 + n
    jahr, monat = d.year + m // 12, m % 12 + 1
    return date(jahr, monat, min(tag or d.day, calendar.monthrange(jahr, monat)[1]))


def monatsletzter(d: date) -> date:
    return date(d.year, d.month, calendar.monthrange(d.year, d.month)[1])


def ratentermin(d, erste: date, k: int) -> date:
    """k-ter Ratentermin: am Tag der ersten Rate oder, bei ratentag = monatsende, am Monatsletzten."""
    if getattr(d, "ratentag", None) == "monatsende":
        return monatsletzter(plus_monate(erste, k, 1))
    return plus_monate(erste, k, erste.day)


def naechster_ratentermin(d, termin: date, erste: date) -> date:
    if getattr(d, "ratentag", None) == "monatsende":
        return monatsletzter(plus_monate(termin, 1, 1))
    return plus_monate(termin, 1, erste.day)


def zuschlagstag(d: date, methode: str) -> date:
    """Tag des Zinszuschlags im Monat von d: Monatsletzter, bei 30/360 höchstens der 30."""
    letzter = monatsletzter(d)
    return letzter.replace(day=min(letzter.day, 30)) if methode == "30/360" else letzter


def _tag360(d: date) -> int:
    letzter = calendar.monthrange(d.year, d.month)[1]
    return 30 if d.day == 31 or (d.month == 2 and d.day == letzter) else d.day


# Reihenfolge taggleicher Ereignisse (Sortierschlüssel)
BELASTUNG, SONDERTILGUNG, AUSZAHLUNG = 0, 1, 2


def tage_und_basis(von: date, bis: date, methode: str) -> tuple[int, int]:
    """Zinstage zwischen von (ausschließlich) und bis (einschließlich) und Tage je Jahr."""
    if bis <= von:
        return 0, 360
    if methode == "act/365":
        return (bis - von).days, 365
    if methode == "act/360":
        return (bis - von).days, 360
    if methode == "act/act":
        # Taggenau mit 365 bzw. 366 Tagen im Jahr von bis; Zeiträume über einen Jahreswechsel
        # teilt die Zinsberechnung am 31.12.
        return (bis - von).days, 366 if calendar.isleap(bis.year) else 365
    return (bis.year - von.year) * 360 + (bis.month - von.month) * 30 + (_tag360(bis) - _tag360(von)), 360


def zinsfaktor(von: date, bis: date, methode: str) -> Decimal:
    if methode == "act/act" and von.year < bis.year:
        grenzen = [von, *(date(j, 12, 31) for j in range(von.year, bis.year)), bis]
        teile = (tage_und_basis(a, b, methode) for a, b in zip(grenzen, grenzen[1:]))
        return sum((Decimal(t) / Decimal(j) for t, j in teile), Decimal(0))
    tage, basis = tage_und_basis(von, bis, methode)
    return Decimal(tage) / Decimal(basis)


def auszahlungen_von(d: Darlehen) -> list:
    return sorted(getattr(d, "auszahlungen", None) or [], key=lambda a: (a.datum, a.id or 0))


def effektiver_beginn(d: Darlehen) -> Optional[date]:
    """Planbeginn: laufzeit_beginn, sonst früheste Valuta (T4a); None, wenn keins von beidem gepflegt ist."""
    if d.laufzeit_beginn:
        return d.laufzeit_beginn
    az = auszahlungen_von(d)
    return az[0].datum if az else None


def anfangssaldo(d: Darlehen) -> Decimal:
    """Startwert der Restschuld-Fortschreibung: 0 bei gepflegten Tranchen, sonst ursprungsbetrag."""
    return NULL if auszahlungen_von(d) else auf_cent(d.ursprungsbetrag)


@dataclass
class PlanZeile:
    datum: date
    art: str  # rate | sondertilgung | auszahlung | belastung | bank | aussetzung (Ratenaussetzung)
    zinssatz: Optional[float]
    zinsen: Decimal
    tilgung: Decimal
    zahlung: Decimal
    restschuld: Optional[Decimal]  # None = unbekannt (Bankzeile ohne Restschuldwert)
    aussetzung: Optional[str] = None  # tilgungsaussetzung | ratenaussetzung an diesem Termin


@dataclass
class Plan:
    darlehen_id: int
    berechnet: bool
    quelle: str  # plan | bank | keiner
    zeilen: list[PlanZeile] = field(default_factory=list)
    hinweise: list[str] = field(default_factory=list)
    rate: Optional[Decimal] = None
    abgeloest_am: Optional[date] = None
    zinssatz_fehlt_am: Optional[date] = None  # Plan endet hier, weil kein Zinssatz bekannt ist
    # Zinsbelastung zum Monatsende: Saldo nach jedem Zinszuschlag (Monatsletzter, Tagesende).
    # Keine Planzeilen, damit Zins- und Zahlungssummen der Verbraucher unverändert bleiben.
    zuschlaege: list[tuple[date, Decimal]] = field(default_factory=list)

    def restschuld_zum(self, stichtag: date, ursprung: Decimal, beginn: Optional[date]) -> Optional[Decimal]:
        if self.abgeloest_am is not None and stichtag >= self.abgeloest_am:
            return NULL
        if beginn and stichtag < beginn:
            return NULL
        rest = ursprung
        punkte = [(z.datum, 0, z.restschuld) for z in self.zeilen]
        if self.zuschlaege:
            # Zuschläge am Tagesende, also nach den Planzeilen desselben Tages (stabile Sortierung)
            punkte = sorted(punkte + [(t, 1, s) for t, s in self.zuschlaege], key=lambda p: (p[0], p[1]))
        for datum, _, wert in punkte:
            if datum > stichtag:
                break
            rest = wert
        return rest


def fehlende_angaben(d: Darlehen) -> list[str]:
    fehlt = []
    if d.art not in ("annuitaet", "endfaellig"):
        fehlt.append("Darlehensart")
    if not d.laufzeit_beginn and not auszahlungen_von(d):
        fehlt.append("Auszahlung (Laufzeitbeginn)")
    if not d.ursprungsbetrag:
        fehlt.append("Darlehensbetrag")
    if d.art == "annuitaet" and d.rate is None and d.anfaengliche_tilgung is None:
        fehlt.append("Rate oder anfängliche Tilgung")
    return fehlt


def berechnen(d: Darlehen, bis: Optional[date] = None, *, anschlusszins: Optional[Decimal] = None,
              prognose: bool = False, zusatz=None) -> Plan:
    """Begrenzt den Plan ab einer bestätigten Ablösung, ohne eine Zahlung zu erzeugen.

    `zusatz`: eine nicht gespeicherte Ratenänderung (Vorschau), wird wie eine gepflegte mitberechnet.
    """
    abgeloest_am = d.abgeloest_am
    if abgeloest_am is None:
        return _berechnen(d, bis, anschlusszins=anschlusszins, prognose=prognose, zusatz=zusatz)
    letzter_plantag = abgeloest_am - timedelta(days=1) if abgeloest_am > date.min else date.min
    ende = min(bis, letzter_plantag) if bis is not None else letzter_plantag
    plan = _berechnen(d, ende, anschlusszins=anschlusszins, prognose=prognose, zusatz=zusatz)
    plan.abgeloest_am = abgeloest_am
    plan.zeilen = [z for z in plan.zeilen if z.datum < abgeloest_am]
    if bis is None or bis >= abgeloest_am:
        plan.rate = None
        plan.hinweise.append(f"Ablösung am {abgeloest_am:%d.%m.%Y} bestätigt.")
    return plan


def _berechnen(d: Darlehen, bis: Optional[date] = None, *, anschlusszins: Optional[Decimal] = None,
              prognose: bool = False, zusatz=None) -> Plan:
    """Plan eines Darlehens; ohne vollständige Konditionen der importierte Bankplan.

    Nur im Prognosemodus: Anschlusszins nach Bindungsende, bekannte Zinsperioden
    haben Vorrang. Bestehende Planaufrufe behalten ihre bisherige Methodik.
    """
    fehlt = fehlende_angaben(d)
    if fehlt:
        bank = bankplan(d)
        if bank:
            return Plan(d.id, False, "bank", bank, ["Kein berechneter Plan (es fehlen: " + ", ".join(fehlt) + "); verwendet wird der Tilgungsplan der Bank."])
        return Plan(d.id, False, "keiner", [], ["Kein Plan: Es fehlen " + ", ".join(fehlt) + ". Bis dahin gilt die gepflegte Restschuld."])

    methode = d.zinsmethode or "30/360"
    perioden = sorted(getattr(d, "zinsperioden", []) or [], key=lambda z: z.beginn)
    aenderungen = sorted(list(getattr(d, "ratenaenderungen", []) or []) + ([zusatz] if zusatz is not None else []),
                         key=lambda r: (r.ab, r.id or 0))
    aussetzungen = [a for a in aenderungen if a.art in ("tilgungsaussetzung", "ratenaussetzung")]
    # Rate einer Ratenänderung gilt ab dem ersten Ratentermin >= ab; die Rate einer Aussetzung danach
    # (erster Termin nach bis). Wirksamkeitsdatum für den Vorrang gegen Zinsperioden-Raten.
    rate_kandidaten = [(a.ab, 1, auf_cent(a.rate)) for a in aenderungen if a.art == "rate" and a.rate is not None]
    rate_kandidaten += [(a.bis + timedelta(days=1), 1, auf_cent(a.rate)) for a in aussetzungen
                         if a.bis is not None and a.rate is not None]
    sondertilgungen = sorted(getattr(d, "sondertilgungen", []) or [], key=lambda s: (s.datum, s.id or 0))
    belastungen = sorted(getattr(d, "belastungen", []) or [], key=lambda b: (b.datum, b.id or 0))
    auszahlungen = auszahlungen_von(d)
    plan = Plan(d.id, True, "plan")
    beginn = effektiver_beginn(d)
    erste = d.erste_rate_am or plus_monate(beginn, 1)
    ende = min(filter(None, [d.laufzeitende, bis])) if (d.laufzeitende or bis) else None

    def hat_folgerate(datum: date) -> bool:
        """Folgt auf datum ein Ratentermin innerhalb des realen Horizonts (laufzeitende)?

        Maßgeblich ist der tatsächliche Zahlungsablauf, nicht die Abfragegrenze bis,
        die nur die Ausgabe begrenzt.
        """
        k, termin = 0, ratentermin(d, erste, 0)
        while termin <= datum and k < MAX_MONATE:
            k += 1
            termin = ratentermin(d, erste, k)
        if d.laufzeitende is None:
            return k < MAX_MONATE
        return termin <= d.laufzeitende
    if auszahlungen and d.ursprungsbetrag is not None:
        summe = sum((auf_cent(a.betrag) for a in auszahlungen), NULL)
        if summe < auf_cent(d.ursprungsbetrag):
            plan.hinweise.append(f"Ausgezahlt {summe} von {auf_cent(d.ursprungsbetrag)} € – Kreditlinie nicht voll ausgeschöpft (T2a).")

    def satz_am(t: date) -> Optional[Decimal]:
        for z in perioden:
            if z.beginn <= t <= z.ende:
                return Decimal(str(z.zinssatz))
        if prognose and d.end_zinsbindung and t > d.end_zinsbindung:
            if anschlusszins is not None:
                return anschlusszins
            return satz_am(d.end_zinsbindung)
        return Decimal(str(d.zinssatz)) if d.zinssatz is not None else None

    hat_tranchen = bool(auszahlungen)

    def zinsen(saldo: Decimal, a: date, b: date) -> Optional[Decimal]:
        if saldo == 0 and hat_tranchen:
            return Decimal(0)  # Nullsaldo: Nullzins auch über mehrere Zinstage, ohne Zinssatz (nur Tranchenpfad)
        schnitte = {z.beginn - timedelta(days=1) for z in perioden if a < z.beginn - timedelta(days=1) < b}
        if methode == "act/act":
            schnitte.update(date(j, 12, 31) for j in range(a.year, b.year + 1) if a < date(j, 12, 31) < b)
        if prognose:
            schnitte.update(z.ende for z in perioden if a < z.ende < b)
            if d.end_zinsbindung and a < d.end_zinsbindung < b:
                schnitte.add(d.end_zinsbindung)
        schnitte = sorted(schnitte)
        summe, s = Decimal(0), a
        for c in [*schnitte, b]:
            tage, basis = tage_und_basis(s, c, methode)
            if tage == 0 and hat_tranchen:
                s = c  # Abschnitt ohne Zinstage: Nullzins ohne Zinssatz (nur Tranchenpfad; Bestandsmodus unverändert)
                continue
            satz = satz_am(s + timedelta(days=1))
            if satz is None:
                return None
            summe += saldo * satz * tage / (100 * basis)  # erst zuletzt teilen, damit nichts abgeschnitten wird
            s = c
        return summe

    rate: Optional[Decimal] = auf_cent(d.rate) if d.rate is not None else None
    saldo = anfangssaldo(d)
    letzte, aufgelaufen = beginn, Decimal(0)
    # Ereignisse chronologisch; am selben Tag Belastung vor Sondertilgung vor Auszahlung.
    # Am Ratentag stehen alle nach der Rate: Rate → Belastung → Sondertilgung → Auszahlung.
    ereignisse = sorted(
        [(b.datum, BELASTUNG, b) for b in belastungen] + [(s.datum, SONDERTILGUNG, s) for s in sondertilgungen]
        + [(a.datum, AUSZAHLUNG, a) for a in auszahlungen],
        key=lambda e: (e[0], e[1], e[2].id or 0),
    )
    ev_index = 0
    freie = d.tilgungsfreie_monate or 0
    rate_hinweis = False
    # Zinsbelastung zum Monatsende: Zinsen werden am Monatsletzten (bei 30/360 am 30.)
    # dem Saldo zugeschlagen und mit der nächsten Rate bezahlt; bis dahin verzinsen sie sich mit. Der
    # Ratentag zählt dadurch noch mit dem Saldo vor der Rate (Zeitraum letzte < Tag <= Termin). Fällt
    # die Rate auf den Zuschlagstag, wird zuerst zugeschlagen; die Rate bezahlt dann die Zinsen des
    # laufenden Monats (wie ohne die Einstellung).
    zum_monatsende = d.zinsbelastung == "monatsende"
    zugeschlagen = Decimal(0)
    naechstes_monatsende = zuschlagstag(beginn, methode) if zum_monatsende and beginn else None
    if naechstes_monatsende is not None and naechstes_monatsende < beginn:
        naechstes_monatsende = zuschlagstag(plus_monate(beginn, 1, 1), methode)

    def zuschlagen_vor(datum: date, einschliesslich: bool = False) -> bool:
        """Zinszuschläge aller Zuschlagstage vor datum (am Ratentermin: bis einschließlich); False,
        wenn ein Zinssatz fehlt."""
        nonlocal saldo, letzte, aufgelaufen, zugeschlagen, naechstes_monatsende
        while naechstes_monatsende is not None and (
                naechstes_monatsende < datum or (einschliesslich and naechstes_monatsende == datum)):
            m = naechstes_monatsende
            naechstes_monatsende = zuschlagstag(plus_monate(m, 1, 1), methode)
            z = zinsen(saldo, letzte, m)
            if z is None:
                plan.zinssatz_fehlt_am = m
                plan.hinweise.append(f"Für den {m:%d.%m.%Y} ist kein Zinssatz bekannt; der Plan endet dort.")
                return False
            aufgelaufen += z
            letzte = max(letzte, m)
            betrag = _r(aufgelaufen)
            aufgelaufen = Decimal(0)
            if betrag:
                saldo += betrag
                zugeschlagen += betrag
                plan.zuschlaege.append((m, saldo))
        return True

    def naechstes_ereignis_im_horizont() -> bool:
        return ev_index < len(ereignisse) and (ende is None or ereignisse[ev_index][0] <= ende)

    def az_ausstehend() -> bool:
        """Nur Tranchen halten einen Nullsaldo offen; eine auf 0 begrenzte Sondertilgung nicht."""
        return any(e[1] == AUSZAHLUNG and (ende is None or e[0] <= ende) for e in ereignisse[ev_index:])

    def verarbeite_ereignis(ev) -> bool:
        """False, wenn der Plan wegen fehlenden Zinssatzes endet."""
        nonlocal saldo, letzte, aufgelaufen, zugeschlagen
        datum, typ, obj = ev
        if beginn and datum < beginn:
            if typ != AUSZAHLUNG:
                # Altbestand vor der Validierung beim Anlegen: nicht still übergehen.
                vorgang = "Sondertilgung" if typ == SONDERTILGUNG else "Belastung"
                plan.hinweise.append(
                    f"Die {vorgang} am {datum:%d.%m.%Y} liegt vor dem Darlehensbeginn ({beginn:%d.%m.%Y}) "
                    "und bleibt im Plan unberücksichtigt. Bitte Datum prüfen."
                )
            return True
        if not zuschlagen_vor(datum):
            return False
        z = zinsen(saldo, letzte, datum)
        if z is None:
            plan.zinssatz_fehlt_am = datum
            plan.hinweise.append(f"Für den {datum:%d.%m.%Y} ist kein Zinssatz bekannt; der Plan endet dort.")
            return False
        aufgelaufen += z
        letzte = max(letzte, datum)
        if typ == BELASTUNG:  # Belastung am Darlehenskonto (z. B. Bereitstellungszinsen): erhöht die Restschuld,
            # wird ab dem Folgetag mitverzinst; keine Zahlung des Darlehensnehmers.
            betrag = auf_cent(obj.betrag)
            saldo += betrag
            plan.zeilen.append(PlanZeile(datum, "belastung", None, NULL, -betrag, NULL, saldo))
        elif typ == SONDERTILGUNG:  # Sondertilgung: auf den Saldo begrenzt
            erfasst = auf_cent(obj.betrag)
            betrag = min(erfasst, saldo)
            if betrag < erfasst:
                # Eine gezahlte Sondertilgung darf nicht still aus Plan und Cashflow verschwinden.
                plan.hinweise.append(
                    f"Die Sondertilgung am {datum:%d.%m.%Y} über {erfasst:.2f} € übersteigt die Restschuld von "
                    f"{betrag:.2f} € und wird nur in dieser Höhe berücksichtigt. Bitte Betrag und Datum prüfen."
                )
            saldo -= betrag
            if zum_monatsende:
                # Was über das Kapital hinausgeht, begleicht zugeschlagene Zinsen
                zugeschlagen = max(NULL, min(zugeschlagen, saldo))
            if hat_tranchen and not hat_folgerate(datum):
                # Ohne Folgerate im realen Horizont: aufgelaufene Zinsen in der Zeile sichtbar ausgleichen,
                # sonst verschwänden sie aus dem Plan – unabhängig von bis
                zins_st = _r(aufgelaufen) + zugeschlagen
                aufgelaufen = Decimal(0)
                saldo -= zugeschlagen
                zugeschlagen = Decimal(0)
                plan.zeilen.append(PlanZeile(datum, "sondertilgung", None, zins_st, betrag, betrag + zins_st, saldo))
            else:
                plan.zeilen.append(PlanZeile(datum, "sondertilgung", None, NULL, betrag, betrag, saldo))
        else:  # Auszahlung: nicht auf den Saldo begrenzt; Tranche verzinst ab Folgetag
            betrag = auf_cent(obj.betrag)
            saldo += betrag
            plan.zeilen.append(PlanZeile(datum, "auszahlung", None, NULL, -betrag, -betrag, saldo))
        return True

    horizont_erreicht = False
    for k in range(MAX_MONATE):
        termin = ratentermin(d, erste, k)
        if ende and termin > ende:
            horizont_erreicht = True
            break
        # Ereignisse strikt vor dem Ratentermin, chronologisch
        while ev_index < len(ereignisse) and ereignisse[ev_index][0] < termin:
            ev = ereignisse[ev_index]
            ev_index += 1
            if not verarbeite_ereignis(ev):
                return plan
        # Nullsaldo-Ausnahme: Ist der Saldo vor der Rate 0 und valutiert
        # am selben Tag eine Auszahlung, steht die Auszahlung VOR der Rate, damit die Rate tilgen kann
        # (sonst waere die Rate am Valutatag wirkungslos). Zinsen laufen unveraendert auf dem Saldo der
        # abgelaufenen Periode (hier 0 Zinstage); die Tranche verzinst weiterhin ab Folgetag.
        # Sondertilgungen desselben Tages folgen wie an jedem Ratentag nach der Rate, also
        # Auszahlung → Rate → Sondertilgung (Variante a). Vorher trafen sie
        # auf den Saldo 0 und wurden auf 0 € begrenzt.
        if hat_tranchen and saldo == 0:
            tag_ende = ev_index
            while tag_ende < len(ereignisse) and ereignisse[tag_ende][0] == termin:
                tag_ende += 1
            tagesereignisse = ereignisse[ev_index:tag_ende]
            tagesauszahlungen = [e for e in tagesereignisse if e[1] == AUSZAHLUNG]
            if tagesauszahlungen:
                # Auszahlung → Rate → Belastung → Sondertilgung
                ereignisse[ev_index:tag_ende] = tagesauszahlungen + [e for e in tagesereignisse if e[1] != AUSZAHLUNG]
                for _ in tagesauszahlungen:
                    ev = ereignisse[ev_index]
                    ev_index += 1
                    if not verarbeite_ereignis(ev):
                        return plan
        if not zuschlagen_vor(termin, einschliesslich=True):
            return plan
        z = zinsen(saldo, letzte, termin)
        satz = satz_am(termin)
        if z is None:
            plan.zinssatz_fehlt_am = termin
            plan.hinweise.append(f"Für den {termin:%d.%m.%Y} ist kein Zinssatz bekannt; der Plan endet dort.")
            return plan
        aufgelaufen += z
        letzte = termin
        if zum_monatsende:
            zins = zugeschlagen  # die Rate bezahlt die bis zum letzten Monatsende zugeschlagenen Zinsen
        else:
            zins = _r(aufgelaufen)
            aufgelaufen = Decimal(0)
        # Neue Rate ab Beginn einer Zinsperiode oder ab einer Ratenänderung (erster Termin >= ab);
        # bei gleichem Wirksamkeitsdatum gilt die Ratenänderung.
        kand = [(p.beginn, 0, auf_cent(p.rate)) for p in perioden if p.rate is not None and p.beginn <= termin]
        kand += [(ab, prio, r) for (ab, prio, r) in rate_kandidaten if ab <= termin]
        if kand:
            rate = max(kand, key=lambda x: (x[0], x[1]))[2]
        # Aussetzung an diesem Ratentermin: erster Termin >= ab, letzter <= bis (ab/bis brauchen keine Termine zu sein)
        auss = next((a for a in aussetzungen if a.ab <= termin <= a.bis), None)
        tilg_auss = auss is not None and auss.art == "tilgungsaussetzung"
        if tilg_auss and d.art == "endfaellig":
            if not any("ohne Wirkung" in h for h in plan.hinweise):
                plan.hinweise.append(f"Tilgungsaussetzung {auss.ab:%m/%Y}\u2013{auss.bis:%m/%Y} bei endf\u00e4lligem Darlehen ohne Wirkung.")
            tilg_auss = False
            auss = None
        if tilg_auss or (auss is not None and auss.art == "ratenaussetzung"):
            tilgung = NULL  # Aussetzung: Tilgungsaussetzung zahlt nur den Zins, Ratenaussetzung zahlt nichts
        elif d.art == "endfaellig" or k < freie:
            tilgung = NULL
        else:
            # T7a: Ableitung aus anfänglicher Tilgung erst am ersten tilgungsfähigen Termin mit positivem Saldo
            if rate is None and saldo > 0:
                rate = _r(saldo * (Decimal(str(satz or 0)) + auf_cent(d.anfaengliche_tilgung)) / 100 / 12)
            tilgung = (rate - zins) if rate is not None else NULL
            if tilgung < 0:
                if not rate_hinweis:
                    plan.hinweise.append(f"Ab {termin:%m/%Y} deckt die Rate die Zinsen nicht; der Plan rechnet ohne Tilgung.")
                    rate_hinweis = True
                tilgung = NULL
            kapital = saldo - zugeschlagen
            if zum_monatsende and tilgung >= kapital:
                # Schlussrate: auch die seit dem Monatsende aufgelaufenen Zinsen begleichen
                zins += _r(aufgelaufen)
                aufgelaufen = Decimal(0)
            tilgung = min(tilgung, kapital)
        saldo -= tilgung
        ratenaussetzung = auss is not None and auss.art == "ratenaussetzung"
        if zum_monatsende:
            if not ratenaussetzung:
                saldo -= zugeschlagen  # die Rate bezahlt die zugeschlagenen Zinsen
            zugeschlagen = Decimal(0)
        if ratenaussetzung:
            # Ratenaussetzung: keine Zahlung; die Zinsen werden dem Saldo zugeschlagen (Zinseszins ab Folgemonat),
            # bei Zinsbelastung zum Monatsende sind sie es schon
            if not zum_monatsende:
                saldo += zins
            plan.zeilen.append(PlanZeile(termin, "aussetzung", float(satz) if satz is not None else None, zins, NULL, NULL, saldo, auss.art))
        else:
            plan.zeilen.append(PlanZeile(termin, "rate", float(satz) if satz is not None else None, zins, tilgung, zins + tilgung, saldo,
                                         "tilgungsaussetzung" if tilg_auss else None))
        # Am Ratentermin nach der Rate in Sortierfolge: Belastung, Sondertilgung, Auszahlung
        while ev_index < len(ereignisse) and ereignisse[ev_index][0] == termin:
            ev = ereignisse[ev_index]
            ev_index += 1
            if not verarbeite_ereignis(ev):
                return plan
        if saldo <= 0 and (not auszahlungen or (aufgelaufen == 0 and not az_ausstehend())):
            # Ohne Tranchen: bisheriger Abbruch bei Nullsaldo (Bestandsmodus bit-identisch).
            # Mit Tranchen: erst endgültige Tilgung, wenn Saldo UND aufgelaufene Zinsen ausgeglichen sind
            # und keine Tranche mehr aussteht.
            break
    # Ereignisse bis ende auch ohne weitere Rate im Ausschnitt, chronologisch: im Tranchenpfad immer,
    # sonst wenn der Ausschnitt vor dem nächsten Ratentermin endet. Sonst fehlte z. B. eine Sondertilgung
    # zwischen dem letzten Ratentermin und dem Stichtag bis zur nächsten Rate im Saldo.
    if auszahlungen or (horizont_erreicht and saldo > 0):
        while naechstes_ereignis_im_horizont():
            ev = ereignisse[ev_index]
            ev_index += 1
            if not verarbeite_ereignis(ev):
                return plan
    if zum_monatsende and ende is not None and saldo > 0:
        # Zuschläge bis einschließlich zum Ende des Ausschnitts: Sonst fehlte bei
        # berechnen(d, bis=stichtag) der Zuschlag am Stichtag selbst, z. B. zum 31.12.
        zuschlagen_vor(ende, einschliesslich=True)
    if saldo <= 0:
        # Nach der Tilgung endet der Plan; eine spätere Belastung nicht still übergehen.
        for datum, typ, _ in ereignisse[ev_index:]:
            if typ == BELASTUNG and (beginn is None or datum >= beginn) and (ende is None or datum <= ende):
                plan.hinweise.append(f"Die Belastung am {datum:%d.%m.%Y} liegt nach der Tilgung des Darlehens "
                                     "und bleibt im Plan unberücksichtigt. Bitte Datum prüfen.")
    for a in aussetzungen:  # Hinweise zu Aussetzungen im Plan
        if a.bis is None:
            continue
        if a.art == "tilgungsaussetzung":
            if any(z.aussetzung == "tilgungsaussetzung" and a.ab <= z.datum <= a.bis for z in plan.zeilen):
                plan.hinweise.append(f"Tilgungsaussetzung {a.ab:%m/%Y}–{a.bis:%m/%Y}")
        elif a.art == "ratenaussetzung":
            zeilen = [z for z in plan.zeilen if z.art == "aussetzung" and a.ab <= z.datum <= a.bis]
            if zeilen:
                summe = sum((z.zinsen for z in zeilen), Decimal(0))
                plan.hinweise.append(f"Ratenaussetzung {a.ab:%m/%Y}–{a.bis:%m/%Y}: {summe:.2f} € Zinsen zugeschlagen")
    plan.rate = rate
    if d.art == "endfaellig" and saldo > 0 and d.abgeloest_am is None:
        plan.hinweise.append("Endfälliges Darlehen: Die Rückzahlung am Laufzeitende bitte als Sondertilgung erfassen.")
    return plan


def bankplan(d: Darlehen) -> list[PlanZeile]:
    zeilen = sorted(getattr(d, "tilgungsplan", []) or [], key=lambda t: t.datum)
    # Mit Tranchen: widersprüchliche Banktage zentral als unbekannt kennzeichnen (Rohzeilen bleiben sichtbar)
    unklare = set(unklaere_bank_tage(d)) if auszahlungen_von(d) else set()
    return [PlanZeile(t.datum, "bank", None, auf_cent(t.zinsanteil or 0), auf_cent(t.tilgungsanteil or 0), auf_cent(t.rate),
                      auf_cent(t.restschuld) if (t.restschuld is not None and t.datum not in unklare) else None) for t in zeilen]


@dataclass
class Abweichung:
    datum: date
    bank: Decimal
    plan: Decimal

    @property
    def differenz(self) -> Decimal:
        return self.plan - self.bank


def unklaere_bank_tage(d: Darlehen) -> list[date]:
    """Tage mit mehreren widersprüchlichen Bankständen – Tagesendstand nicht eindeutig.

    Wird gemeinsam von abgleich() und bankstand_am() genutzt; ohne eindeutigen Tagesendstand
    ist der Restschuldwert am betroffenen Stichtag unbekannt – unabhängig von der Importreihenfolge.
    """
    werte: dict[date, set] = {}
    for t in getattr(d, "tilgungsplan", []) or []:
        if t.restschuld is None:
            continue
        werte.setdefault(t.datum, set()).add(auf_cent(t.restschuld))
    return sorted(datum for datum, w in werte.items() if len(w) > 1)


def abgleich(d: Darlehen, plan: Plan, toleranz: Decimal = Decimal("1.00")) -> tuple[int, list[Abweichung], list[date]]:
    """Vergleicht die Restschuld des Plans mit dem Bankplan je Bank-Termin.

    Gibt (verglichen, abweichungen, unklar) zurück. unklar: Termine mit widersprüchlichen
    Bankständen – Vergleich für den Termin ausgesetzt, zählt nicht zu "verglichen"; wird auch
    im Bank-Fallback gemeldet (dort ohne Vergleich, verglichen = 0).
    """
    unklar = [tag for tag in unklaere_bank_tage(d) if d.abgeloest_am is None or tag < d.abgeloest_am]
    if not plan.berechnet:
        return 0, [], unklar
    verglichen, abweichungen = 0, []
    ursprung = anfangssaldo(d)
    beginn = effektiver_beginn(d)
    unklare = set(unklar)
    by_datum: dict[date, list] = {}
    for t in sorted(getattr(d, "tilgungsplan", []) or [], key=lambda t: (t.datum, t.id or 0)):
        if t.restschuld is None or t.datum in unklare or (d.abgeloest_am is not None and t.datum >= d.abgeloest_am):
            continue
        by_datum.setdefault(t.datum, []).append(t)
    for datum, gruppe in by_datum.items():
        verglichen += 1
        p = plan.restschuld_zum(datum, ursprung, beginn)
        if abs(p - auf_cent(gruppe[-1].restschuld)) > toleranz:
            abweichungen.append(Abweichung(datum, auf_cent(gruppe[-1].restschuld), p))
    return verglichen, abweichungen, unklar


def bankstand_am(d: Darlehen, stichtag: date) -> Optional[Decimal]:
    """Gültiger belegter Bankstand am Stichtag; None = unbekannt (Fachentscheidung, erneut geprüft).

    Ein Bankstand gilt ab seinem Datum bis zur nächsten Valuta; liegt danach keine neuere
    belegte Bankzeile vor, ist die Restschuld unbekannt. Fehlende Restschuldwerte sind
    unbekannt. Gültigkeitszeitraum zentral hier – Plan-API, Analyse und PDF nutzen ihn.
    """
    belegte = [t for t in sorted(getattr(d, "tilgungsplan", []) or [], key=lambda t: (t.datum, t.id or 0))
               if t.datum <= stichtag and t.restschuld is not None]
    if not belegte:
        return None
    letzte = belegte[-1]
    if letzte.datum in unklaere_bank_tage(d):
        return None  # widersprüchliche Tagesstände: kein eindeutiger Endstand
    if any(a.datum > letzte.datum and a.datum <= stichtag for a in auszahlungen_von(d)):
        return None  # nach einer späteren Valuta ohne neueren Bankstand: unbekannt
    return auf_cent(letzte.restschuld)


def stichtagssaldo(d: Darlehen, stichtag: date, plan: Optional[Plan] = None) -> Optional[Decimal]:
    """Quellenbezogene Stichtagsregel für alle Verbraucher.

    Berechneter Plan: Aufrollung mit Anfangssaldo/effektivem Beginn. Bank-Fallback:
    mit Tranchen bankstand_am() (nur belegte Bankstände, fehlende Werte = None/unbekannt),
    ohne Tranchen bisheriges Verhalten. Sonst gepflegte Restschuld.
    """
    if d.abgeloest_am is not None and stichtag >= d.abgeloest_am:
        return NULL
    plan = plan or berechnen(d, bis=stichtag)
    az = auszahlungen_von(d)
    if plan.quelle == "plan":
        return plan.restschuld_zum(stichtag, anfangssaldo(d), effektiver_beginn(d))
    if plan.quelle == "bank":
        if az:
            return bankstand_am(d, stichtag)
        rest = plan.restschuld_zum(stichtag, auf_cent(d.ursprungsbetrag), d.laufzeit_beginn)
        return rest if rest is not None else NULL  # Altverhalten ohne Tranchen: unbelegte Bankzeile = 0
    return auf_cent(d.restschuld) if d.restschuld is not None else None


def getilgt_am(d: Darlehen, plan: Plan) -> Optional[date]:
    """Tilgungsdatum nur aus belegten Salden; eine auf 0 begrenzte Sondertilgung verschiebt es nicht (Fachentscheidung)."""
    if d.abgeloest_am is not None:
        return d.abgeloest_am
    if plan.quelle == "plan":
        pos = anfangssaldo(d) > 0 or any(z.restschuld is not None and z.restschuld > 0 for z in plan.zeilen)
        # Maßgeblich ist der letzte tatsächliche Übergang von positivem Saldo auf <= 0 durch Rate oder
        # wirksame Sondertilgung; eine auf 0 begrenzte Sondertilgung (vorher Saldo 0) zählt nicht und
        # verschiebt das Datum nicht. Eine Tranche dazwischen kann einen Nullsaldo wieder öffnen.
        vorher = anfangssaldo(d)
        null_datum = None
        for z in plan.zeilen:
            if (z.art in ("rate", "sondertilgung") and z.restschuld is not None
                    and vorher is not None and vorher > 0 and z.restschuld <= 0):
                null_datum = z.datum
            if z.restschuld is not None:
                vorher = z.restschuld
        letzte = plan.zeilen[-1].restschuld if plan.zeilen else None
        if not (pos and null_datum and letzte is not None and letzte <= 0):
            return None
        if any(a.datum > null_datum for a in auszahlungen_von(d)):
            return None  # spätere Tranche: Nullsaldo im Ausschnitt ist nicht endgültig
        return null_datum
    if plan.quelle == "bank":
        # Unklare Banktage dürfen keine Reihenfolge für den Übergang positiv -> 0 vorgeben
        unklaere = set(unklaere_bank_tage(d))
        belegte = [t for t in sorted(d.tilgungsplan, key=lambda t: (t.datum, t.id or 0))
                   if t.restschuld is not None and t.datum not in unklaere]
        pos = anfangssaldo(d) > 0 or any(auf_cent(t.restschuld) > 0 for t in belegte)
        # Erster belegter Nullstand nach dem letzten Positivstand; eine wiederholte Nullzeile
        # ohne Zahlung verschiebt das Tilgungsdatum nicht
        pos_datum = max((t.datum for t in belegte if auf_cent(t.restschuld) > 0), default=None)
        null_datum = next((t.datum for t in belegte if pos_datum is not None and t.datum > pos_datum
                           and auf_cent(t.restschuld) <= 0), None)
        # Nach einem späteren unklaren Banktag oder einer späteren Valuta erneut einen belegten
        # Nullstand verlangen – taggleich wie bankstand_am() (>=); unklare Tage bleiben ausgeschlossen.
        # Ohne neuen Stand ist das frühere Datum nicht bestätigt
        stoer = max([*unklaere, *(a.datum for a in auszahlungen_von(d))], default=None)
        if stoer is not None and null_datum is not None and stoer > null_datum:
            null_datum = next((t.datum for t in belegte if t.datum >= stoer and auf_cent(t.restschuld) <= 0), None)
        if pos and null_datum and all(auf_cent(t.restschuld) <= 0 for t in belegte if t.datum > null_datum):
            return null_datum
    return None


def restschuld_zum(d: Darlehen, stichtag: date) -> Optional[Decimal]:
    """Restschuld am Stichtag aus der quellenbezogenen Regel; None = unbekannt."""
    return stichtagssaldo(d, stichtag)


def rate_am(d: Darlehen, stichtag: date, plan: Optional[Plan] = None) -> Optional[Decimal]:
    """Rate laut Plan zum Stichtag: in einer Ratenaussetzung 0, in einer Tilgungsaussetzung nur der Zins."""
    plan = plan or berechnen(d, bis=stichtag)
    if plan.quelle != "plan":
        return plan.rate
    for z in reversed(plan.zeilen):
        if z.datum <= stichtag and z.art in ("rate", "aussetzung"):
            if z.art == "aussetzung":
                return NULL
            if z.aussetzung == "tilgungsaussetzung":
                return z.zinsen
            return plan.rate
    return plan.rate


def zinsereignis(z) -> bool:
    """Planzeile, die fällige Zinsen trägt: Rate/Bank oder Sondertilgung mit Zinsbetrag (Schlusszinsen).

    Dieselbe Menge nutzen Zinsübernahme (Vorschau/Abweichung/Übernahme) und Cashflow-Abgrenzung.
    """
    return z.art in ("rate", "bank") or (z.art == "sondertilgung" and z.zinsen is not None and z.zinsen > 0)


@dataclass
class Kapitaldienst:
    zinsen: Decimal = NULL  # alle Zinsen laut Plan (gezahlt; ohne zugeschlagene Zinsen einer Ratenaussetzung)
    zinsen_offen: Decimal = NULL  # davon noch nicht als Ausgabe übernommen
    tilgung: Decimal = NULL  # planmäßige Tilgung
    sondertilgung: Decimal = NULL
    zinsen_zugeschlagen: Decimal = NULL  # Ratenaussetzung: dem Saldo zugeschlagene, nicht gezahlte Zinsen


def kapitaldienst_darlehen(db, d: Darlehen, von: date, bis: date) -> Kapitaldienst:
    """Zinsen und Tilgung eines einzelnen Darlehens mit Termin im Zeitraum."""
    from app.models import Ausgabe

    k = Kapitaldienst()
    plan = berechnen(d, bis=bis)
        # Nur Ausgaben mit Schuldzinsposition decken Zinsen ab – dieselbe Qualifikation wie im Abweichungsendpunkt
    uebernommen = [(a.leistung_von, a.leistung_bis) for a in db.query(Ausgabe).filter(Ausgabe.darlehen_id == d.id)
                   if a.leistung_von and a.leistung_bis
                   and any(p.kategorie == "schuldzinsen" for p in a.positionen)]
    for z in plan.zeilen:
        if not (von <= z.datum <= bis):
            continue
        if z.art in ("auszahlung", "belastung"):
            continue  # Auszahlungen und Belastungen sind weder Zins noch Tilgung
        if z.art == "aussetzung":
            # Ratenaussetzung: Zinsen werden dem Saldo zugeschlagen, nicht gezahlt – kein Zinsaufwand
            # im Jahr und keine Schuldzinsen zum Übernehmen (Abflussprinzip; Fachentscheidung)
            k.zinsen_zugeschlagen += z.zinsen
            continue
        if z.art == "sondertilgung":
            k.sondertilgung += z.tilgung  # Tilgungsanteil bleibt in seiner Kategorie
            k.zinsen += z.zinsen  # Schlusszinsen einer Sondertilgung zählen mit
            if not any(a <= z.datum <= b for a, b in uebernommen):
                k.zinsen_offen += z.zinsen
            continue
        k.zinsen += z.zinsen
        k.tilgung += z.tilgung
        if not any(a <= z.datum <= b for a, b in uebernommen):
            k.zinsen_offen += z.zinsen
    return k


def kapitaldienst(db, immobilie_id: int, von: date, bis: date) -> Kapitaldienst:
    """Zinsen und Tilgung aller Darlehen eines Objekts mit Termin im Zeitraum (bei mehreren Objekten der Anteil)."""
    from app.services.finanzierung import am_objekt, objekt_kapitaldienst  # lokaler Import: finanzierung nutzt den Plan

    gesamt = Kapitaldienst()
    for d in db.query(Darlehen).filter(am_objekt([immobilie_id])):
        k = objekt_kapitaldienst(d, kapitaldienst_darlehen(db, d, von, bis), immobilie_id)
        gesamt.zinsen += k.zinsen
        gesamt.zinsen_offen += k.zinsen_offen
        gesamt.tilgung += k.tilgung
        gesamt.sondertilgung += k.sondertilgung
        gesamt.zinsen_zugeschlagen += k.zinsen_zugeschlagen
    return gesamt


__all__ = ["Kapitaldienst", "kapitaldienst", "kapitaldienst_darlehen", "Plan", "PlanZeile", "berechnen", "bankplan", "abgleich", "restschuld_zum", "stichtagssaldo", "bankstand_am", "unklaere_bank_tage", "getilgt_am", "zinsereignis", "zinsfaktor", "tage_und_basis", "plus_monate", "effektiver_beginn", "anfangssaldo", "auszahlungen_von", "rate_am", "Tilgungsplan"]
