// Einstellungen (23.11.2026): Datensicherung, Darstellung, System. Bisherige Bedienorte bleiben erhalten.
import { Fragment, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { Auswahl, Button, Dialog, Eingabe, FehlerAnzeige, Feld, Hinweis, Laden, Panel, SeitenKopf, Tabelle, formatDatum, useDarstellung } from "../design";
import type { Spalte } from "../design";
import {
  useEinrichten,
  useEinstellungSpeichern,
  useKennzahlEinstellungen,
  useKennzahlEinstellungenSpeichern,
  useJetztPruefen,
  useJetztSichern,
  useNotfallblatt,
  useSicherung,
  useSystem,
  useZielAendern,
  useZielAnlegen,
  useZielLoeschen,
  useZielVerbinden,
} from "../api/einstellungen";
import type { SicherungLauf, SicherungStatus, SicherungZiel, ZielEingabe } from "../api/einstellungen";
import { GenesisBereich, VerbraucherpreisindexBereich } from "../components/Indexmiete";
import { Benutzerverwaltung } from "../components/Benutzerverwaltung";
import { BasiszinssatzBereich } from "../components/Basiszinssatz";

const REITER: [string, string][] = [["sicherung", "Datensicherung"], ["kennzahlen", "Kennzahlen"], ["index", "Verbraucherpreisindex"], ["basiszins", "Basiszinssatz"], ["darstellung", "Darstellung"], ["system", "System"], ["benutzer", "Benutzer"]];
const WOCHENTAGE = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"];

const zeit = (iso: string | null | undefined) => (iso ? `${formatDatum(iso.slice(0, 10))} ${iso.slice(11, 16)}` : "–");
function groesse(b: number | null | undefined) {
  if (b == null) return "–";
  const e = ["B", "KB", "MB", "GB", "TB"];
  let i = 0;
  let w = b;
  while (w >= 1024 && i < e.length - 1) { w /= 1024; i++; }
  return `${w.toLocaleString("de-DE", { maximumFractionDigits: 1 })} ${e[i]}`;
}

export default function Einstellungen() {
  const [params, setParams] = useSearchParams();
  const reiter = REITER.some(([k]) => k === params.get("reiter")) ? params.get("reiter")! : "sicherung";
  return (
    <>
      <SeitenKopf titel="Einstellungen" unter="Datensicherung, Darstellung, System und Benutzer" />
      <div role="tablist" aria-label="Einstellungen" className="flex flex-wrap gap-1">
        {REITER.map(([k, t]) => (
          <Button key={k} role="tab" aria-selected={reiter === k} variante={reiter === k ? "sekundaer" : "leise"} onClick={() => setParams({ reiter: k })}>{t}</Button>
        ))}
      </div>
      <div role="tabpanel" aria-label={REITER.find(([k]) => k === reiter)?.[1]} className="flex flex-col gap-6">
        {reiter === "sicherung" && <Datensicherung />}
        {reiter === "kennzahlen" && <KennzahlenBereich />}
        {reiter === "index" && <><GenesisBereich /><VerbraucherpreisindexBereich /></>}
        {reiter === "basiszins" && <BasiszinssatzBereich />}
        {reiter === "darstellung" && <Darstellung />}
        {reiter === "system" && <System />}
        {reiter === "benutzer" && <Benutzerverwaltung />}
      </div>
      <p className="m-0 text-[13px] text-muted">
        Weitere Einstellungen bleiben an ihrem Ort: Ausgabenkategorien unter <Link to="/ausgaben" className="text-accent-text underline">Ausgaben</Link>,
        Bankkonten unter <Link to="/bank" className="text-accent-text underline">Bankumsätze</Link>.
      </p>
    </>
  );
}

function Datensicherung() {
  const st = useSicherung();
  if (st.isPending) return <Panel><Laden /></Panel>;
  if (st.isError) return <Panel><FehlerAnzeige fehler={st.error} erneut={() => st.refetch()} /></Panel>;
  const d = st.data;
  return (
    <>
      {d.hinweise.map((h) => <Hinweis key={h} art="warnung">{h}</Hinweis>)}
      {d.geheim_fehler ? <Hinweis art="fehler" titel="Zugangsdaten nicht lesbar">{d.geheim_fehler}</Hinweis> : null}
      {!d.geheim_eingerichtet ? <SchluesselFehlt /> : <Einrichtung d={d} />}
      {d.geheim_eingerichtet && d.passwort_vorhanden ? (
        <>
          <Ziele d={d} />
          <Zeitplan d={d} />
          <Aktionen d={d} />
        </>
      ) : null}
      <Protokoll laeufe={d.laeufe} />
      {!d.werkzeuge.restic ? <Hinweis art="fehler">restic ist nicht installiert. Bei Docker ist es im Image enthalten (neu bauen: docker compose build); ohne Docker restic installieren, z. B. „brew install restic“ (für WebDAV zusätzlich rclone).</Hinweis> : null}
    </>
  );
}

function SchluesselFehlt() {
  return (
    <Panel titel="Einrichtung">
      <div className="flex flex-col gap-2 px-4 pb-4 text-sm">
        <p className="m-0">
          Vermetris speichert Zugangsdaten (Sicherungspasswort, WebDAV-Passwort) nur verschlüsselt. Dafür fehlt der Schlüssel
          <code> VERMETRIS_GEHEIM_SCHLUESSEL</code> in der Umgebung des Backends – bei Docker in der <code>.env</code> neben <code>compose.yaml</code>,
          sonst als Umgebungsvariable beim Start. Danach Vermetris neu starten. Schlüssel erzeugen:
        </p>
        <pre className="m-0 overflow-x-auto rounded-md border border-line bg-raised px-3 py-2 text-[12.5px]">python3 -c "import secrets; print('VERMETRIS_GEHEIM_SCHLUESSEL=' + secrets.token_urlsafe(32))"</pre>
        <p className="m-0 text-muted">Den Schlüssel nicht ändern und nicht verlieren. Ohne ihn lassen sich die gespeicherten Zugangsdaten nicht mehr lesen.</p>
      </div>
    </Panel>
  );
}

function Einrichtung({ d }: { d: SicherungStatus }) {
  const einrichten = useEinrichten();
  const blatt = useNotfallblatt();
  const [offen, setOffen] = useState(false);
  const [pw, setPw] = useState("");
  const [vorhanden, setVorhanden] = useState(false);
  const [altPw, setAltPw] = useState("");
  return (
    <Panel titel="Sicherungspasswort und Notfallblatt">
      <div className="flex flex-col gap-3 px-4 pb-4 text-sm">
        {d.passwort_vorhanden ? (
          <p className="m-0">
            Alle Sicherungen sind mit einem zufälligen Passwort verschlüsselt (restic). Es steht auf dem Notfallblatt; ohne dieses Passwort ist keine Wiederherstellung möglich.
            {d.einstellung.notfallblatt_am ? ` Zuletzt abgerufen: ${zeit(d.einstellung.notfallblatt_am)}.` : " Bitte jetzt abrufen und ausdrucken."}
          </p>
        ) : (
          <p className="m-0">Beim Einrichten erzeugt Vermetris ein zufälliges Sicherungspasswort und speichert es verschlüsselt. Danach das Notfallblatt ausdrucken.</p>
        )}
        <span className="flex flex-wrap gap-2">
          {!d.passwort_vorhanden && !vorhanden ? <Button variante="primaer" disabled={einrichten.isPending} onClick={() => einrichten.mutate(null)}>Datensicherung einrichten</Button> : null}
          {!d.passwort_vorhanden ? <Button variante="leise" onClick={() => setVorhanden(!vorhanden)}>{vorhanden ? "Doch neues Passwort erzeugen" : "Vorhandenes Passwort übernehmen"}</Button> : null}
          {d.passwort_vorhanden ? <Button variante={d.einstellung.notfallblatt_am ? "sekundaer" : "primaer"} onClick={() => { setPw(""); blatt.reset(); setOffen(true); }}>Notfallblatt herunterladen</Button> : null}
        </span>
        {!d.passwort_vorhanden && vorhanden ? (
          <div className="flex flex-wrap items-end gap-3">
            <Feld label="Passwort vom Notfallblatt" hinweis="mit Bindestrichen, z. B. nach einer Neuinstallation">
              <Eingabe type="password" autoComplete="off" value={altPw} className="min-w-80 font-mono" onChange={(e) => setAltPw(e.target.value)} />
            </Feld>
            <Button variante="primaer" disabled={!altPw.trim() || einrichten.isPending} onClick={() => einrichten.mutate(altPw)}>Übernehmen</Button>
          </div>
        ) : null}
        {einrichten.data ? <Hinweis art="erfolg">{einrichten.data.meldung}</Hinweis> : null}
        {einrichten.isError ? <Hinweis art="fehler">{einrichten.error.message}</Hinweis> : null}
      </div>
      <Dialog
        offen={offen}
        titel="Notfallblatt herunterladen"
        beiSchliessen={() => setOffen(false)}
        aktionen={
          <>
            <Button variante="leise" onClick={() => setOffen(false)}>Abbrechen</Button>
            <Button variante="primaer" disabled={blatt.isPending} onClick={() => blatt.mutate(pw, { onSuccess: () => setOffen(false) })}>Herunterladen</Button>
          </>
        }
      >
        <div className="flex flex-col gap-3 text-sm">
          <p className="m-0">Das Blatt enthält das Sicherungspasswort im Klartext. Zur Bestätigung bitte das Anmeldepasswort von Vermetris eingeben (ohne Anmeldung, etwa bei lokaler Entwicklung, leer lassen).</p>
          <Feld label="Anmeldepasswort"><Eingabe type="password" autoComplete="current-password" value={pw} onChange={(e) => setPw(e.target.value)} /></Feld>
          {blatt.isError ? <Hinweis art="fehler">{blatt.error.message}</Hinweis> : null}
        </div>
      </Dialog>
    </Panel>
  );
}

function Ziele({ d }: { d: SicherungStatus }) {
  const verbinden = useZielVerbinden();
  const loeschen = useZielLoeschen();
  const aendern = useZielAendern();
  const [dialog, setDialog] = useState<SicherungZiel | "neu" | null>(null);
  const [meldung, setMeldung] = useState<{ ok: boolean; text: string } | null>(null);
  return (
    <Panel titel="Sicherungsziele" aktionen={<Button groesse="klein" variante="primaer" onClick={() => setDialog("neu")}>Ziel hinzufügen</Button>}>
      <div className="flex flex-col gap-3 px-4 pb-4 text-sm">
        {d.ziele.length === 0 ? (
          <p className="m-0 text-muted">Noch kein Ziel. Empfohlen: ein Ziel außerhalb des Rechners, auf dem Vermetris läuft (USB-Platte, NAS oder Nextcloud), damit ein Ausfall dieses Rechners nicht auch die Sicherung trifft.</p>
        ) : null}
        <ul className="m-0 flex list-none flex-col gap-3 p-0" aria-label="Sicherungsziele">
          {d.ziele.map((z) => (
            <li key={z.id} className="flex flex-wrap items-start justify-between gap-3 rounded-lg border border-line px-3 py-2.5">
              <span className="flex flex-col gap-0.5">
                <span className="font-semibold">{z.name} <span className="font-normal text-muted">· {z.art === "lokal" ? "Lokaler Ordner" : z.art === "webdav" ? "WebDAV" : "Netzwerkfreigabe (SMB/NAS)"}{z.aktiv ? "" : " · pausiert"}</span></span>
                <span className="font-mono text-[12.5px] text-muted">{z.anzeige}</span>
                <span className={z.verbunden_am ? "text-[13px] text-muted" : "text-[13px] text-note"}>
                  {z.verbunden_am ? `verbunden seit ${zeit(z.verbunden_am)}` : "noch nicht verbunden"}
                  {z.art !== "lokal" && !z.passwort_hinterlegt ? ` · kein ${z.art === "webdav" ? "WebDAV" : "SMB"}-Passwort hinterlegt` : ""}
                  {z.gleicher_datentraeger ? " · gleicher Datenträger wie die Daten" : ""}
                </span>
                {z.hinweis ? <span className="text-[13px] text-note">{z.hinweis}</span> : null}
              </span>
              <span className="flex flex-wrap gap-1">
                <Button groesse="klein" variante={z.verbunden_am ? "leise" : "primaer"} disabled={verbinden.isPending}
                  onClick={() => verbinden.mutate(z.id, { onSuccess: (r) => setMeldung({ ok: r.ok, text: `${z.name}: ${r.meldung}` }) })}>
                  {verbinden.isPending && verbinden.variables === z.id ? "Verbinde …" : z.verbunden_am ? "Verbindung prüfen" : "Verbinden"}
                </Button>
                <Button groesse="klein" variante="leise" onClick={() => setDialog(z)}>Bearbeiten</Button>
                <Button groesse="klein" variante="leise" onClick={() => aendern.mutate({ id: z.id, body: zielEingabe(z, { aktiv: !z.aktiv }) })}>{z.aktiv ? "Pausieren" : "Fortsetzen"}</Button>
                <Button groesse="klein" variante="leise" onClick={() => loeschen.mutate(z.id)}>Entfernen</Button>
              </span>
            </li>
          ))}
        </ul>
        {meldung ? <Hinweis art={meldung.ok ? "erfolg" : "fehler"}>{meldung.text}</Hinweis> : null}
        {verbinden.isError ? <Hinweis art="fehler">{verbinden.error.message}</Hinweis> : null}
        {loeschen.isError ? <Hinweis art="fehler">{loeschen.error.message}</Hinweis> : null}
        {aendern.isError ? <Hinweis art="fehler">{aendern.error.message}</Hinweis> : null}
        <p className="m-0 text-[12.5px] text-muted">„Entfernen“ löscht nur die Einstellung. Die Sicherungen am Ziel bleiben erhalten.</p>
      </div>
      {dialog ? <ZielDialog ziel={dialog === "neu" ? null : dialog} schliessen={() => setDialog(null)} /> : null}
    </Panel>
  );
}

function zielEingabe(z: SicherungZiel, extra: Partial<ZielEingabe> = {}): ZielEingabe {
  return { name: z.name, art: z.art as "lokal", pfad: z.pfad, url: z.url ?? null, benutzer: z.benutzer ?? null,
           anbieter: (z.anbieter as "nextcloud" | null) ?? null, http_erlaubt: z.http_erlaubt,
           port: z.port ?? null, freigabe: z.freigabe ?? null, smb_domaene: z.smb_domaene ?? null,
           aktiv: z.aktiv, webdav_passwort: null, smb_passwort: null, ...extra };
}

function ZielDialog({ ziel, schliessen }: { ziel: SicherungZiel | null; schliessen: () => void }) {
  const anlegen = useZielAnlegen();
  const aendern = useZielAendern();
  const [w, setW] = useState<{ name: string; art: string; pfad: string; url: string; benutzer: string; anbieter: string; http: boolean; pw: string; port: string; freigabe: string; domaene: string }>({
    name: ziel?.name ?? "", art: ziel?.art ?? "lokal", pfad: ziel?.pfad ?? "/sicherung", url: ziel?.url ?? "", benutzer: ziel?.benutzer ?? "",
    anbieter: ziel?.anbieter ?? "nextcloud", http: ziel?.http_erlaubt ?? false, pw: "",
    port: ziel?.port != null ? String(ziel.port) : "445", freigabe: ziel?.freigabe ?? "", domaene: ziel?.smb_domaene ?? "",
  });
  const fehler = anlegen.error ?? aendern.error;
  const smb = w.art === "smb";
  const body: ZielEingabe = {
    name: w.name.trim() || (w.art === "lokal" ? "Lokaler Ordner" : smb ? "Netzwerkfreigabe" : "Nextcloud"), art: w.art as "lokal", pfad: w.pfad.trim(),
    url: w.art === "webdav" || smb ? w.url.trim() : null,
    benutzer: w.art === "webdav" || smb ? w.benutzer.trim() || null : null,
    anbieter: w.art === "webdav" ? (w.anbieter as "nextcloud") : null, http_erlaubt: w.art === "webdav" ? w.http : false,
    port: smb && /^\d{1,5}$/.test(w.port.trim()) ? Number(w.port.trim()) : null,
    freigabe: smb ? w.freigabe.trim() : null, smb_domaene: smb ? w.domaene.trim() || null : null,
    aktiv: ziel?.aktiv ?? true, webdav_passwort: w.art === "webdav" && w.pw ? w.pw : null,
    smb_passwort: smb && w.pw ? w.pw : null,
  };
  const speichern = async () => {
    if (ziel) await aendern.mutateAsync({ id: ziel.id, body });
    else await anlegen.mutateAsync(body);
    schliessen();
  };
  const http = w.art === "webdav" && w.url.trim().toLowerCase().startsWith("http://");
  const server = w.url.trim();
  const serverNurName = smb && server !== "" && !/^\d{1,3}(\.\d{1,3}){3}$/.test(server) && !server.includes(":")
    && (server.toLowerCase().endsWith(".local") || !server.includes("."));
  return (
    <Dialog
      offen
      titel={ziel ? "Sicherungsziel bearbeiten" : "Sicherungsziel hinzufügen"}
      beiSchliessen={schliessen}
      aktionen={
        <>
          <Button variante="leise" onClick={schliessen}>Abbrechen</Button>
          <Button variante="primaer" disabled={!w.pfad.trim() || ((w.art === "webdav" || smb) && !w.url.trim()) || (smb && !w.freigabe.trim()) || (smb && !w.benutzer.trim()) || anlegen.isPending || aendern.isPending}
            onClick={() => void speichern().catch(() => undefined)}>Speichern</Button>
        </>
      }
    >
      <div className="flex flex-col gap-3 text-sm">
        <div className="flex flex-wrap gap-3">
          <Feld label="Art">
            <Auswahl value={w.art} onChange={(e) => setW({ ...w, art: e.target.value, pfad: e.target.value === "lokal" ? "/sicherung" : "vermetris-sicherung" })}>
              <option value="lokal">Lokaler Ordner (USB, NAS, Samba)</option>
              <option value="webdav">WebDAV / Nextcloud</option>
              <option value="smb">Netzwerkfreigabe (SMB/NAS)</option>
            </Auswahl>
          </Feld>
          <Feld label="Name"><Eingabe value={w.name} placeholder={w.art === "lokal" ? "z. B. USB-Platte" : "z. B. Nextcloud"} onChange={(e) => setW({ ...w, name: e.target.value })} /></Feld>
        </div>
        {w.art === "lokal" ? (
          <>
            <Feld label="Ordner" hinweis="absoluter Pfad, wie ihn das Backend sieht; bei Docker /sicherung (= VERMETRIS_SICHERUNG_ORDNER)"><Eingabe value={w.pfad} className="min-w-72 font-mono" onChange={(e) => setW({ ...w, pfad: e.target.value })} /></Feld>
            <p className="m-0 text-[12.5px] text-muted">
              USB-Platte, NAS oder Samba-Freigabe auf dem Rechner einhängen, auf dem Vermetris läuft. Bei Docker zusätzlich in der .env als
              VERMETRIS_SICHERUNG_ORDNER eintragen, damit er im Container unter /sicherung erscheint (siehe docs/backup-restore.md).
              Vermetris legt darin den Ordner „vermetris“ an.
            </p>
          </>
        ) : smb ? (
          <>
            <div className="flex flex-wrap gap-3">
              <Feld label="Server" hinweis="Unter Docker am besten die IP-Adresse verwenden (z. B. 192.168.1.10)"><Eingabe value={w.url} className="min-w-72 font-mono" onChange={(e) => setW({ ...w, url: e.target.value })} /></Feld>
              <Feld label="Port" hinweis="Standard 445"><Eingabe value={w.port} inputMode="numeric" className="w-24 font-mono" onChange={(e) => setW({ ...w, port: e.target.value })} /></Feld>
            </div>
            <div className="flex flex-wrap gap-3">
              <Feld label="Freigabe" hinweis="Name des Shares, z. B. sicherung"><Eingabe value={w.freigabe} className="font-mono" onChange={(e) => setW({ ...w, freigabe: e.target.value })} /></Feld>
              <Feld label="Unterordner in der Freigabe"><Eingabe value={w.pfad} className="font-mono" onChange={(e) => setW({ ...w, pfad: e.target.value })} /></Feld>
            </div>
            <div className="flex flex-wrap gap-3">
              <Feld label="Benutzer"><Eingabe value={w.benutzer} autoComplete="off" onChange={(e) => setW({ ...w, benutzer: e.target.value })} /></Feld>
              <Feld label="Domäne (optional)"><Eingabe value={w.domaene} autoComplete="off" onChange={(e) => setW({ ...w, domaene: e.target.value })} /></Feld>
              <Feld label="Passwort" hinweis={ziel?.passwort_hinterlegt ? "leer lassen = unverändert" : undefined}>
                <Eingabe type="password" autoComplete="new-password" value={w.pw} onChange={(e) => setW({ ...w, pw: e.target.value })} />
              </Feld>
            </div>
            {serverNurName ? (
              <Hinweis art="info">Der Name „{server}“ (Bonjour/.local oder NetBIOS) lässt sich im Docker-Container meist nicht auflösen. Bitte die IP-Adresse des NAS eintragen (z. B. 192.168.1.10).</Hinweis>
            ) : null}
            <p className="m-0 text-[12.5px] text-muted">
              Vermetris spricht das NAS direkt über SMB an (kein Einhängen auf dem Rechner nötig). Das Passwort wird verschlüsselt bei Vermetris
              gespeichert und nie wieder angezeigt. SMB nur im eigenen Netz verwenden; die Sicherung selbst ist durch restic verschlüsselt.
            </p>
          </>
        ) : (
          <>
            <Feld label="WebDAV-Adresse" hinweis="Nextcloud: https://…/remote.php/dav/files/BENUTZER/"><Eingabe value={w.url} className="min-w-96 font-mono" onChange={(e) => setW({ ...w, url: e.target.value })} /></Feld>
            <div className="flex flex-wrap gap-3">
              <Feld label="Benutzer"><Eingabe value={w.benutzer} autoComplete="off" onChange={(e) => setW({ ...w, benutzer: e.target.value })} /></Feld>
              <Feld label="Passwort" hinweis={ziel?.passwort_hinterlegt ? "leer lassen = unverändert" : "am besten ein App-Passwort"}>
                <Eingabe type="password" autoComplete="new-password" value={w.pw} onChange={(e) => setW({ ...w, pw: e.target.value })} />
              </Feld>
            </div>
            <div className="flex flex-wrap gap-3">
              <Feld label="Ordner auf dem Server"><Eingabe value={w.pfad} className="font-mono" onChange={(e) => setW({ ...w, pfad: e.target.value })} /></Feld>
              <Feld label="Anbieter">
                <Auswahl value={w.anbieter} onChange={(e) => setW({ ...w, anbieter: e.target.value })}>
                  <option value="nextcloud">Nextcloud</option>
                  <option value="owncloud">ownCloud</option>
                  <option value="other">anderer WebDAV-Server</option>
                </Auswahl>
              </Feld>
            </div>
            {http ? (
              <label className="flex items-start gap-2">
                <input type="checkbox" checked={w.http} onChange={(e) => setW({ ...w, http: e.target.checked })} />
                <span>Unverschlüsseltes http erlauben (nur im eigenen Netz). Die Sicherung selbst bleibt verschlüsselt, Benutzername und Passwort gehen aber lesbar über das Netz.</span>
              </label>
            ) : null}
            <p className="m-0 text-[12.5px] text-muted">Das Passwort wird verschlüsselt bei Vermetris gespeichert und nie wieder angezeigt. Für Nextcloud ein eigenes App-Passwort anlegen.</p>
          </>
        )}
        {fehler ? <Hinweis art="fehler">{fehler.message}</Hinweis> : null}
      </div>
    </Dialog>
  );
}

function Zeitplan({ d }: { d: SicherungStatus }) {
  const speichern = useEinstellungSpeichern();
  const e = d.einstellung;
  const [w, setW] = useState({
    aktiv: e.aktiv, rhythmus: e.rhythmus as string, uhrzeit: e.uhrzeit, wochentag: String(e.wochentag),
    taeglich: String(e.behalten_taeglich), woechentlich: String(e.behalten_woechentlich), monatlich: String(e.behalten_monatlich), pruefen: String(e.pruefen_tage),
  });
  const zahl = (t: string) => (/^\d{1,3}$/.test(t) ? Number(t) : NaN);
  const gueltig = /^([01]\d|2[0-3]):[0-5]\d$/.test(w.uhrzeit) && zahl(w.taeglich) >= 1 && [w.woechentlich, w.monatlich, w.pruefen].every((t) => zahl(t) >= 0);
  const absenden = () =>
    speichern.mutate({
      aktiv: w.aktiv, rhythmus: w.rhythmus as "taeglich", uhrzeit: w.uhrzeit, wochentag: Number(w.wochentag),
      behalten_taeglich: zahl(w.taeglich), behalten_woechentlich: zahl(w.woechentlich), behalten_monatlich: zahl(w.monatlich), pruefen_tage: zahl(w.pruefen),
    });
  return (
    <Panel titel="Zeitplan und Aufbewahrung">
      <div className="flex flex-col gap-3 px-4 pb-4 text-sm">
        <label className="flex items-center gap-2"><input type="checkbox" checked={w.aktiv} onChange={(ev) => setW({ ...w, aktiv: ev.target.checked })} /> Automatisch sichern</label>
        <div className="flex flex-wrap gap-3">
          <Feld label="Rhythmus">
            <Auswahl value={w.rhythmus} onChange={(ev) => setW({ ...w, rhythmus: ev.target.value })}><option value="taeglich">täglich</option><option value="woechentlich">wöchentlich</option></Auswahl>
          </Feld>
          {w.rhythmus === "woechentlich" ? (
            <Feld label="Wochentag"><Auswahl value={w.wochentag} onChange={(ev) => setW({ ...w, wochentag: ev.target.value })}>{WOCHENTAGE.map((t, i) => <option key={t} value={i}>{t}</option>)}</Auswahl></Feld>
          ) : null}
          <Feld label="Uhrzeit"><Eingabe type="time" value={w.uhrzeit} onChange={(ev) => setW({ ...w, uhrzeit: ev.target.value })} /></Feld>
        </div>
        <fieldset className="m-0 flex flex-wrap gap-3 border-0 p-0">
          <legend className="mb-1 text-[12.5px] text-muted">Aufbewahren (ältere Stände werden nach jeder Sicherung entfernt)</legend>
          <Feld label="tägliche"><Eingabe value={w.taeglich} inputMode="numeric" className="w-20" onChange={(ev) => setW({ ...w, taeglich: ev.target.value })} /></Feld>
          <Feld label="wöchentliche"><Eingabe value={w.woechentlich} inputMode="numeric" className="w-20" onChange={(ev) => setW({ ...w, woechentlich: ev.target.value })} /></Feld>
          <Feld label="monatliche"><Eingabe value={w.monatlich} inputMode="numeric" className="w-20" onChange={(ev) => setW({ ...w, monatlich: ev.target.value })} /></Feld>
          <Feld label="Prüfen alle … Tage" hinweis="0 = nur von Hand"><Eingabe value={w.pruefen} inputMode="numeric" className="w-20" onChange={(ev) => setW({ ...w, pruefen: ev.target.value })} /></Feld>
        </fieldset>
        <span className="flex flex-wrap items-center gap-3">
          <Button variante="primaer" disabled={!gueltig || speichern.isPending} onClick={absenden}>Speichern</Button>
          {d.naechster_termin ? <span className="text-muted">Nächste Sicherung: {zeit(d.naechster_termin)}</span> : <span className="text-muted">Automatische Sicherung ist aus.</span>}
        </span>
        <p className="m-0 text-[12.5px] text-muted">Lief Vermetris zum Termin nicht, wird die Sicherung beim nächsten Start einmal nachgeholt. Während des Stands (wenige Sekunden) sind Änderungen kurz gesperrt.</p>
        {speichern.isError ? <Hinweis art="fehler">{speichern.error.message}</Hinweis> : null}
        {speichern.isSuccess ? <Hinweis art="erfolg">Gespeichert.</Hinweis> : null}
      </div>
    </Panel>
  );
}

function Aktionen({ d }: { d: SicherungStatus }) {
  const sichern = useJetztSichern();
  const pruefen = useJetztPruefen();
  const verbunden = d.ziele.some((z) => z.aktiv && z.verbunden_am);
  return (
    <Panel titel="Jetzt ausführen">
      <div className="flex flex-col gap-3 px-4 pb-4 text-sm">
        <span className="flex flex-wrap items-center gap-2">
          <Button variante="primaer" disabled={!verbunden || d.laeuft || sichern.isPending} onClick={() => sichern.mutate()}>Jetzt sichern</Button>
          <Button disabled={!verbunden || d.laeuft || pruefen.isPending} onClick={() => pruefen.mutate()}>Sicherung prüfen</Button>
          {d.laeuft ? <span className="text-note">Läuft gerade …</span> : null}
        </span>
        <span className="text-muted">
          Letzte erfolgreiche Sicherung: {zeit(d.letzte_erfolgreiche)} · letzte erfolgreiche Prüfung: {zeit(d.letzte_pruefung)}
        </span>
        <p className="m-0 text-[12.5px] text-muted">
          „Prüfen“ kontrolliert die Sicherung an jedem Ziel (restic check) und stellt den neuesten Stand probeweise in einen temporären Ordner wieder her:
          Prüfsummen aller Dateien, Datenbank, Migrationsstand. Danach wird die Probe verworfen. Die echte Wiederherstellung geht nur per Kommandozeile (Notfallblatt).
        </p>
        {!verbunden ? <Hinweis art="info">Zuerst ein Ziel hinzufügen und verbinden.</Hinweis> : null}
        {sichern.isError ? <Hinweis art="fehler">{sichern.error.message}</Hinweis> : null}
        {pruefen.isError ? <Hinweis art="fehler">{pruefen.error.message}</Hinweis> : null}
      </div>
    </Panel>
  );
}

const ARTEN: Record<string, string> = { sicherung: "Sicherung", pruefung: "Prüfung", verbindung: "Verbindung" };
const STATUS: Record<string, string> = { laeuft: "läuft", ok: "erfolgreich", fehler: "fehlgeschlagen", abgebrochen: "abgebrochen" };

function Protokoll({ laeufe }: { laeufe: SicherungLauf[] }) {
  const spalten: Spalte<SicherungLauf>[] = [
    { kopf: "Beginn", breite: "minmax(130px, 1fr)", zelle: (l) => <span className="font-mono text-[12.5px]">{zeit(l.gestartet_am)}</span> },
    { kopf: "Art", breite: "minmax(110px, 1fr)", zelle: (l) => `${ARTEN[l.art] ?? l.art}${l.ausloeser === "plan" ? " (geplant)" : ""}` },
    { kopf: "Ziel", breite: "minmax(110px, 1fr)", zelle: (l) => l.ziel_name ?? "–" },
    { kopf: "Ergebnis", breite: "minmax(110px, 1fr)", zelle: (l) => <span className={l.status === "fehler" ? "font-semibold text-danger" : l.status === "ok" ? "" : "text-note"}>{STATUS[l.status] ?? l.status}</span> },
    { kopf: "Meldung", breite: "minmax(260px, 3fr)", zelle: (l) => <span className="whitespace-pre-wrap text-[12.5px] text-muted">{l.meldung ?? ""}{l.bytes ? ` (${groesse(l.bytes)})` : ""}</span> },
  ];
  return (
    <Panel titel="Protokoll">
      <Tabelle spalten={spalten} zeilen={laeufe} schluessel={(l) => l.id} leer="Noch keine Läufe." mindestbreite={760} />
    </Panel>
  );
}

function KennzahlenBereich() {
  const q = useKennzahlEinstellungen();
  const speichern = useKennzahlEinstellungenSpeichern();
  return (
    <Panel titel="Kennzahlen">
      <div className="flex flex-col gap-3 px-4 pb-4 text-sm">
        {q.isPending ? <Laden /> : q.isError ? <FehlerAnzeige fehler={q.error} erneut={() => q.refetch()} /> : (
          <Feld label="Wertbasis für den LTV">
            <Auswahl
              aria-label="Wertbasis für den LTV"
              value={q.data.ltv_wertbasis}
              disabled={speichern.isPending}
              onChange={(e) => speichern.mutate({ ltv_wertbasis: e.target.value as "bewertung" | "ertragswert" })}
              className="h-9 w-72"
            >
              <option value="bewertung">Bewertung bzw. Kaufpreis (Standard)</option>
              <option value="ertragswert">Ertragswert (Jahresnettokaltmiete × Faktor)</option>
            </Auswahl>
          </Feld>
        )}
        <p className="m-0 text-[12.5px] text-muted">
          <strong>Bewertung bzw. Kaufpreis:</strong> neueste Bewertung bis zum Stichtag (ein Gutachten wird als „G“ gekennzeichnet), sonst Summe der Einheitenwerte, sonst Kaufpreis aus den Erwerben.
          <br />
          <strong>Ertragswert:</strong> ein Gutachten, das am Stichtag höchstens 2 Jahre alt ist, hat Vorrang; sonst Ertragswert = Jahresnettokaltmiete × Faktor (bzw. ÷ Rendite), sonst Bewertung, sonst Kaufpreis.
        </p>
        <p className="m-0 text-[12.5px] text-muted">
          Jede LTV-Zahl zeigt ihre Grundlage als Kürzel an der Zeile (E = Ertragswert, G = Gutachten, B = Bewertung, K = Kaufpreis; Details per Tooltip);
          Berichte und Exporte erklären die Grundlage in einer Fußnote. Rendite und Kaufpreisfaktor rechnen unabhängig davon weiter mit Bewertung bzw. Kaufpreis.
        </p>
        {speichern.isError ? <Hinweis art="fehler">{speichern.error.message}</Hinweis> : null}
        {speichern.isSuccess ? <p role="status" className="m-0 text-muted">Wertbasis gespeichert; alle LTV-Anzeigen wurden neu berechnet.</p> : null}
      </div>
    </Panel>
  );
}

function Darstellung() {
  const { thema, dichte, leiste, themaWechseln, dichteWechseln, leisteWechseln } = useDarstellung();
  return (
    <Panel titel="Darstellung">
      <div className="flex flex-col gap-3 px-4 pb-4 text-sm">
        <Feld label="Thema">
          <Auswahl aria-label="Thema" value={thema} onChange={(e) => { if (e.target.value !== thema) themaWechseln(); }}>
            <option value="hell">Hell</option>
            <option value="dunkel">Dunkel</option>
          </Auswahl>
        </Feld>
        <Feld label="Dichte">
          <Auswahl aria-label="Dichte" value={dichte} onChange={(e) => { if (e.target.value !== dichte) dichteWechseln(); }}>
            <option value="standard">Standard</option>
            <option value="kompakt">Kompakt</option>
          </Auswahl>
        </Feld>
        <Feld label="Seitenleiste">
          <Auswahl aria-label="Seitenleiste" value={leiste} onChange={(e) => { if (e.target.value !== leiste) leisteWechseln(); }}>
            <option value="breit">Breit</option>
            <option value="schmal">Schmal</option>
          </Auswahl>
        </Feld>
        <p className="m-0 text-[12.5px] text-muted">
          Die Einstellungen gelten für diesen Browser. Dieselben Wechsel stehen auch in der Befehlspalette (Strg K) bereit.
        </p>
        {import.meta.env.DEV && (
          <p className="m-0">
            <Link to="/design" className="text-accent-text underline">Design-System ansehen</Link>
          </p>
        )}
      </div>
    </Panel>
  );
}

function System() {
  const s = useSystem();
  if (s.isPending) return <Panel><Laden /></Panel>;
  if (s.isError) return <Panel><FehlerAnzeige fehler={s.error} erneut={() => s.refetch()} /></Panel>;
  const d = s.data;
  const zeilen: [string, string][] = [
    ["Version", d.version ?? "–"],
    ["Commit", d.commit ?? "–"],
    ["Datenbankstand (Migration)", d.alembic_revision ?? "–"],
    ["Größe der Datenbank", groesse(d.datenbank_bytes)],
    ["Datenordner", d.datenordner],
    ["Freier Speicher", d.frei_bytes != null && d.gesamt_bytes != null ? `${groesse(d.frei_bytes)} von ${groesse(d.gesamt_bytes)}` : "–"],
    ["restic", d.werkzeuge.restic ?? "nicht installiert"],
    ["rclone", d.werkzeuge.rclone ?? "nicht installiert"],
  ];
  return (
    <Panel titel="System">
      <dl className="m-0 grid grid-cols-[minmax(160px,auto)_1fr] gap-x-6 gap-y-1.5 px-4 pb-4 text-sm">
        {zeilen.map(([k, v]) => (
          <Fragment key={k}><dt className="text-muted">{k}</dt><dd className="m-0 font-mono text-[12.5px]">{v}</dd></Fragment>
        ))}
      </dl>
      <p className="m-0 px-4 pb-4 text-[12.5px] text-muted">Diagnose bei Problemen: docs/betrieb-diagnose.md.</p>
    </Panel>
  );
}
