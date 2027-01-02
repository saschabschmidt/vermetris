import { lazy, Suspense } from "react";
import { createBrowserRouter, Navigate, Route, RouterProvider, Routes } from "react-router-dom";
import { AppRahmen } from "./layout/AppRahmen";
import { Zugriff } from "./auth/Zugriff";
import { useZugriff } from "./auth/kontext";
import { EigeneEinheiten, EigeneObjekte, EigenesObjekt } from "./pages/EigenerBestand";
import Startseite from "./pages/Startseite";
import Mietuebersicht from "./pages/Mietuebersicht";
import Kontoauszug from "./pages/Kontoauszug";
import Mahnvorgang from "./pages/Mahnvorgang";
import EigeneAuswertung from "./pages/EigeneAuswertung";
import { EigeneMietkonten, EigenesMietkonto } from "./pages/EigeneMietkonten";
import Vertraege from "./pages/Vertraege";
import VertragNeu from "./pages/VertragNeu";
import VertragDetail from "./pages/VertragDetail";
import Objekte from "./pages/Objekte";
import Ausgaben from "./pages/Ausgaben";
import { GrundsteuerSeite, WiederkehrendeKostenSeite } from "./pages/LaufendeKosten";
import Instandhaltung from "./pages/Instandhaltung";
import Steuer from "./pages/Steuer";
import SteuerBeteiligte from "./pages/SteuerBeteiligte";
import ObjektDetail from "./pages/ObjektDetail";
import Erwerbe from "./pages/Erwerbe";
import ErwerbDetail from "./pages/ErwerbDetail";
import ErwerbNeu from "./pages/ErwerbNeu";
import Anschaffungspruefung from "./pages/Anschaffungspruefung";
import Einheiten from "./pages/Einheiten";
import EinheitDetail from "./pages/EinheitDetail";
import Bank from "./pages/Bank";
import Datev from "./pages/Datev";
import Bankunterlagen from "./pages/Bankunterlagen";
import Zinsszenario from "./pages/Zinsszenario";
import EigeneBank from "./pages/EigeneBank";
import Einstellungen from "./pages/Einstellungen";
import MeinKonto from "./pages/MeinKonto";
import { Aenderungen, Aenderungsdetail } from "./pages/Aenderungen";
import NeuerVorschlag from "./pages/NeuerVorschlag";
import Finanzierung from "./pages/Finanzierung";
import EigeneFinanzierung from "./pages/EigeneFinanzierung";
import NichtGefunden from "./pages/NichtGefunden";

// Diagrammbibliothek nur laden, wenn eine Seite mit Diagrammen geöffnet wird.
const Szenarien = lazy(() => import("./pages/Szenarien"));
const DesignSystem = import.meta.env.DEV ? lazy(() => import("./pages/DesignSystem")) : null;

function AppRouten() {
  const { istAdmin } = useZugriff();
  return (
    <Routes>
      <Route element={<AppRahmen />}>
        <Route index element={istAdmin ? <Startseite /> : <Navigate to="/objekte" replace />} />
        <Route path="/einheiten" element={istAdmin ? <Einheiten /> : <EigeneEinheiten />} />
        <Route path="/einheiten/:id" element={<EinheitDetail />} />
        <Route path="/objekte" element={istAdmin ? <Objekte /> : <EigeneObjekte />} />
        <Route path="/objekte/:id" element={istAdmin ? <ObjektDetail /> : <EigenesObjekt />} />
        <Route path="/mieten" element={istAdmin ? <Mietuebersicht /> : <EigeneAuswertung art="miete" />} />
        <Route path="/ausgaben" element={istAdmin ? <Ausgaben /> : <EigeneAuswertung art="ausgaben" />} />
        <Route path="/finanzierung" element={istAdmin ? <Finanzierung /> : <EigeneFinanzierung />} />
        <Route path="/bank" element={istAdmin ? <Bank /> : <EigeneBank />} />
        <Route path="/konto" element={<MeinKonto />} />
        <Route path="/aenderungen" element={<Aenderungen />} />
        <Route path="/aenderungen/neu" element={<NeuerVorschlag />} />
        <Route path="/aenderungen/:id" element={<Aenderungsdetail />} />
        {!istAdmin && <>
          <Route path="/mieten/mietkonten" element={<EigeneMietkonten />} />
          <Route path="/mieten/mietkonten/:id" element={<EigenesMietkonto />} />
        </>}
        {istAdmin && <>
          <Route path="/vertraege" element={<Vertraege />} />
          <Route path="/vertraege/neu" element={<VertragNeu />} />
          <Route path="/vertraege/:id" element={<VertragDetail />} />
          <Route path="/vertraege/:id/kontoauszug" element={<Kontoauszug />} />
          <Route path="/mahnwesen/vorgaenge/:id" element={<Mahnvorgang />} />
          <Route path="/erwerbe" element={<Erwerbe />} />
          <Route path="/erwerbe/neu" element={<ErwerbNeu />} />
          <Route path="/erwerbe/:id" element={<ErwerbDetail />} />
          <Route path="/erwerbe/:id/assistent" element={<ErwerbNeu />} />
          <Route path="/erwerbe/:id/anschaffungspruefung" element={<Anschaffungspruefung />} />
          <Route path="/ausgaben/wiederkehrend" element={<WiederkehrendeKostenSeite />} />
          <Route path="/ausgaben/grundsteuer" element={<GrundsteuerSeite />} />
          <Route path="/instandhaltung" element={<Instandhaltung />} />
          <Route path="/bank/datev" element={<Datev />} />
          <Route path="/finanzierung/bankunterlagen" element={<Bankunterlagen />} />
          <Route path="/finanzierung/banktabellen" element={<Navigate to="/finanzierung/bankunterlagen" replace />} />
          <Route path="/finanzierung/zinsszenario" element={<Zinsszenario />} />
          <Route path="/steuer" element={<Steuer />} />
          <Route path="/steuer/beteiligte" element={<SteuerBeteiligte />} />
          <Route path="/einstellungen" element={<Einstellungen />} />
          <Route path="/szenarien" element={<Suspense fallback={<p className="text-muted">Lade Szenarien …</p>}><Szenarien /></Suspense>} />
          {/* Die Grafiken stehen auf den Fachseiten; alte Lesezeichen führen zur Übersicht. */}
          <Route path="/analysen" element={<Navigate to="/?reiter=ergebnis" replace />} />
          <Route path="/miete" element={<Navigate to="/mieten" replace />} />
        </>}
        {DesignSystem && <Route path="/design" element={<Suspense fallback={<p className="text-muted">Lade Design-System …</p>}><DesignSystem /></Suspense>} />}
        <Route path="/immobilien" element={<Navigate to="/objekte" replace />} />
        <Route path="*" element={<NichtGefunden />} />
      </Route>
    </Routes>
  );
}

// Data-Router statt <BrowserRouter>: Nur er kann „Zurück“ bei offenem Dialog anhalten (Verlustschutz).
const router = createBrowserRouter([{ path: "*", element: <AppRouten /> }]);

export default function App() {
  return (
    <Zugriff>
      <RouterProvider router={router} />
    </Zugriff>
  );
}
