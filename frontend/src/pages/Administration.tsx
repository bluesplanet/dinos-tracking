// Page Administration (plein écran) : sections sur le côté.
// Développeurs : tout. Admins d'un serveur : seulement Intégrations (Discord), pour leurs serveurs.
// Comptes relecteurs, Proxys, Collecte (parallèle, estimation, stats), Logs, Data (tout ce que la base garde).
import { useCallback, useEffect, useState } from "react"
import { Database, Gauge, Globe, Plug, ScrollText, UserSearch } from "lucide-react"

import { lireChemin, naviguer, useChemin } from "@/lib/adresse"
import { api } from "@/lib/api"
import type { Proxy, Relecteur } from "@/lib/collecte"
import { cn } from "@/lib/utils"
import { useTempsReel } from "@/lib/tempsReel"
import { SectionCollecte } from "@/pages/admin/SectionCollecte"
import { SectionComptes } from "@/pages/admin/SectionComptes"
import { SectionData } from "@/pages/admin/SectionData"
import { SectionIntegrations } from "@/pages/admin/SectionIntegrations"
import { SectionLogs } from "@/pages/admin/SectionLogs"
import { SectionProxys } from "@/pages/admin/SectionProxys"

type Section = "comptes" | "proxys" | "collecte" | "integrations" | "logs" | "data"

const SECTIONS: { v: Section; texte: string; icone: React.ReactNode }[] = [
  { v: "comptes", texte: "Comptes", icone: <UserSearch /> },
  { v: "proxys", texte: "Proxys", icone: <Globe /> },
  { v: "collecte", texte: "Collecte", icone: <Gauge /> },
  { v: "integrations", texte: "Intégrations", icone: <Plug /> },
  { v: "logs", texte: "Logs", icone: <ScrollText /> },
  { v: "data", texte: "Data", icone: <Database /> },
]

export function Administration({ dev }: { dev: boolean }) {
  const sections = dev ? SECTIONS : SECTIONS.filter((s) => s.v === "integrations")
  // La section est dans l'adresse : /administration/proxys, /administration/integrations/api...
  const demandee = lireChemin(useChemin()).morceaux[0] as Section | undefined
  const gardee = localStorage.getItem("dinos-tracking-admin-section") as Section
  const section: Section = sections.some((x) => x.v === demandee)
    ? demandee!
    : sections.some((x) => x.v === gardee)
      ? gardee
      : sections[0].v
  useEffect(() => {
    if (demandee !== section) naviguer(`/administration/${section}`, true)
  }, [demandee, section])
  const [proxys, setProxys] = useState<Proxy[]>([])
  const [relecteurs, setRelecteurs] = useState<Relecteur[]>([])

  const chargerListes = useCallback(() => {
    if (!dev) return
    api<Proxy[]>("/administration/proxys").then(setProxys).catch(() => {})
    api<Relecteur[]>("/administration/relecteurs").then(setRelecteurs).catch(() => {})
  }, [dev])
  useEffect(() => {
    chargerListes()
    const id = setInterval(chargerListes, 60000) // secours si le temps réel est coupé
    return () => clearInterval(id)
  }, [chargerListes])
  useTempsReel(["relecteurs", "proxys"], chargerListes)

  function aller(s: Section) {
    localStorage.setItem("dinos-tracking-admin-section", s)
    naviguer(`/administration/${s}`)
  }

  const alertesComptes = relecteurs.filter((r) => r.actif && ["code_demande", "refuse", "erreur"].includes(r.etat)).length
  const compteurs: Partial<Record<Section, React.ReactNode>> = {
    comptes: (
      <span className={cn("ml-auto text-xs", alertesComptes ? "text-amber-400" : "text-muted-foreground")}>
        {alertesComptes ? `${alertesComptes} !` : relecteurs.length}
      </span>
    ),
    proxys: (
      <span className={cn("ml-auto text-xs", proxys.some((p) => p.etat === "erreur") ? "text-red-400" : "text-muted-foreground")}>{proxys.length}</span>
    ),
  }

  return (
    <div className="flex min-h-0 flex-1">
      <nav className="flex w-48 shrink-0 flex-col gap-0.5 border-r p-3">
        <h2 className="px-2 pb-3 text-lg font-semibold">Administration</h2>
        {sections.map((s) => (
          <button
            key={s.v}
            onClick={() => aller(s.v)}
            className={cn(
              "flex items-center gap-2 rounded-md px-2 py-1.5 text-sm text-muted-foreground hover:bg-muted/60 hover:text-foreground [&_svg]:size-4",
              section === s.v && "bg-muted text-foreground",
            )}
          >
            {s.icone} {s.texte}
            {compteurs[s.v]}
          </button>
        ))}
      </nav>
      <div className="page min-h-0 min-w-0 flex-1">
        {dev && section === "comptes" && <SectionComptes proxys={proxys} />}
        {dev && section === "proxys" && <SectionProxys proxys={proxys} recharger={chargerListes} />}
        {dev && section === "collecte" && <SectionCollecte />}
        {section === "integrations" && <SectionIntegrations dev={dev} />}
        {dev && section === "logs" && <SectionLogs />}
        {dev && section === "data" && <SectionData />}
      </div>
    </div>
  )
}
