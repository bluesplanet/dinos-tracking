// Administration > Intégrations > API REST : l'API publique « Dinos Tracking V1 » (/dinos-tracking-v1).
// Présentation, clés (par serveur), mode d'emploi, documentation (lue dans openapi.json), limites, versions,
// conditions d'utilisation, politique des données, documentation du site.
import { useCallback, useEffect, useMemo, useState } from "react"
import { Copy, KeyRound, Trash2 } from "lucide-react"
import { toast } from "sonner"

import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Skeleton } from "@/components/ui/skeleton"
import { api } from "@/lib/api"
import { dateHeure, ilYa, nombre } from "@/lib/format"
import { cn } from "@/lib/utils"

type Perm = "lecture" | "comptes" | "releves"
type Cle = {
  id: number
  nom: string
  fin: string
  permissions: Perm[]
  actif: boolean
  cree_le: string
  cree_par: string | null
  dernier_appel: string | null
  appels: number
  appels_24h: number
  limites: Partial<Limites> | null
}
type Limites = { par_minute: number; par_jour: number; ajouts_par_jour: number; releves_par_heure: number }
type EtatApi = {
  nom: string
  version: string
  base: string
  permissions: Record<Perm, string>
  limites: Limites
  cles: Cle[]
  stats: {
    cles_actives: number
    appels_24h: number
    refuses_24h: number
    erreurs_24h: number
    derniers: { methode: string; route: string; statut: number; duree_ms: number | null; cree_le: string; cle: string }[]
  }
  peut_changer_limites: boolean
  url_publique: string
}

type Page = "presentation" | "cles" | "emploi" | "doc" | "limites" | "versions" | "conditions" | "politique" | "site"
const PAGES: { v: Page; texte: string }[] = [
  { v: "presentation", texte: "Présentation" },
  { v: "cles", texte: "Clés et accès" },
  { v: "emploi", texte: "Mode d'emploi" },
  { v: "doc", texte: "Documentation" },
  { v: "limites", texte: "Limites" },
  { v: "versions", texte: "Versions" },
  { v: "conditions", texte: "Conditions d'utilisation" },
  { v: "politique", texte: "Politique des données" },
  { v: "site", texte: "Documentation du site" },
]
const LIGNES_LIMITES: [keyof Limites, string, string][] = [
  ["par_minute", "Appels par minute", "/min"],
  ["par_jour", "Appels par 24 h", "/24 h"],
  ["ajouts_par_jour", "Comptes ajoutés par 24 h", " ajouts/24 h"],
  ["releves_par_heure", "Relevés de comptes par heure", " relevés/h"],
]
const NOMS_PERM: Record<Perm, string> = { lecture: "Lecture", comptes: "Comptes", releves: "Relevés" }
const COULEUR_METHODE: Record<string, string> = {
  GET: "bg-sky-500/15 text-sky-300",
  POST: "bg-emerald-500/15 text-emerald-300",
  PATCH: "bg-amber-500/15 text-amber-300",
  DELETE: "bg-red-500/15 text-red-300",
}

function Methode({ m }: { m: string }) {
  return <span className={cn("inline-block w-14 rounded px-1.5 py-0.5 text-center font-mono text-[11px]", COULEUR_METHODE[m] ?? "bg-muted")}>{m}</span>
}

function Code({ children }: { children: string }) {
  return (
    <div className="group relative">
      <pre className="overflow-x-auto rounded-lg border bg-muted/40 p-3 font-mono text-xs leading-relaxed">{children}</pre>
      <button
        onClick={() => navigator.clipboard.writeText(children).then(() => toast.success("Copié"))}
        className="absolute top-2 right-2 rounded-md border bg-background/80 p-1 text-muted-foreground opacity-0 group-hover:opacity-100 hover:text-foreground"
        aria-label="Copier"
      >
        <Copy className="size-3.5" />
      </button>
    </div>
  )
}

function Texte({ titre, children }: { titre: string; children: React.ReactNode }) {
  return (
    <section className="flex flex-col gap-2">
      <h4 className="text-sm font-medium">{titre}</h4>
      <div className="flex flex-col gap-2 text-sm leading-relaxed text-muted-foreground [&_b]:font-medium [&_b]:text-foreground [&_code]:rounded [&_code]:bg-muted [&_code]:px-1 [&_code]:font-mono [&_code]:text-xs [&_li]:ml-4 [&_li]:list-disc">
        {children}
      </div>
    </section>
  )
}

export function ApiRest({ serveur }: { serveur: number }) {
  const [page, setPage] = useState<Page>(() => (localStorage.getItem("dinos-tracking-api-page") as Page) || "presentation")
  const [d, setD] = useState<EtatApi | null>(null)
  const charger = useCallback(() => {
    api<EtatApi>(`/integrations/${serveur}/api`)
      .then(setD)
      .catch((e) => toast.error(e.message))
  }, [serveur])
  useEffect(charger, [charger])

  function aller(p: Page) {
    setPage(p)
    localStorage.setItem("dinos-tracking-api-page", p)
  }
  // L'adresse publique réglée (sinon celle de la page) : la doc ne montre pas « localhost » à un outil extérieur
  const base = d ? `${d.url_publique || location.origin}${d.base}` : ""

  return (
    <div className="flex min-h-0 gap-4">
      <nav className="flex w-48 shrink-0 flex-col gap-0.5">
        {PAGES.map((p) => (
          <button
            key={p.v}
            onClick={() => aller(p.v)}
            className={cn("rounded-md px-2.5 py-1.5 text-left text-sm text-muted-foreground hover:bg-muted/60 hover:text-foreground", page === p.v && "bg-muted text-foreground")}
          >
            {p.texte}
          </button>
        ))}
        {d && <span className="mt-3 px-2.5 text-xs text-muted-foreground">Dinos Tracking V1 · {d.version}</span>}
      </nav>
      <div className="min-w-0 flex-1">
        {!d ? (
          <Skeleton className="h-96" />
        ) : (
          <>
            {page === "presentation" && <Presentation d={d} base={base} aller={aller} recharger={charger} />}
            {page === "cles" && <Cles d={d} serveur={serveur} recharger={charger} />}
            {page === "emploi" && <ModeEmploi base={base} />}
            {page === "doc" && <Documentation d={d} base={base} />}
            {page === "limites" && <PageLimites d={d} recharger={charger} />}
            {page === "versions" && <Versions d={d} />}
            {page === "conditions" && <Conditions d={d} />}
            {page === "politique" && <Politique />}
            {page === "site" && <DocSite />}
          </>
        )}
      </div>
    </div>
  )
}

// --- Présentation ---------------------------------------------------------------------------------
/** « localhost », 127.0.0.1... : une adresse que seul ce PC connaît. */
const estLocale = (url: string) => /^https?:\/\/(localhost|127\.|\[::1\]|0\.0\.0\.0)/i.test(url)

function AdressePublique({ d, recharger }: { d: EtatApi; recharger: () => void }) {
  const [url, setUrl] = useState(d.url_publique)
  const locale = !d.url_publique && estLocale(location.origin)
  async function enregistrer() {
    try {
      await api("/integrations/api/url", { methode: "PUT", corps: { url } })
      toast.success(url ? "Adresse publique enregistrée" : "Adresse publique retirée")
      recharger()
    } catch (e) {
      toast.error((e as Error).message)
    }
  }
  if (!d.peut_changer_limites && !locale) return null
  return (
    <section className={cn("rounded-xl border p-4", locale ? "border-amber-500/40 bg-amber-500/10" : "bg-card")}>
      <h4 className="text-sm font-medium">Adresse publique du site</h4>
      <p className="mt-0.5 text-xs text-muted-foreground">
        {locale
          ? `La doc et les exemples utilisent ${location.origin}, une adresse que seul ce PC connaît : un outil extérieur ne pourra pas l'appeler. Mets l'adresse publique du site (ex. https://tracking.mon-domaine.fr).`
          : "Utilisée dans la doc et les exemples de l'API. Vide : l'adresse de la page ouverte."}
      </p>
      {d.peut_changer_limites ? (
        <div className="mt-2 flex gap-2">
          <Input value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://tracking.mon-domaine.fr" className="h-8 max-w-sm font-mono text-xs" />
          <Button size="sm" onClick={enregistrer} disabled={url.trim().replace(/\/$/, "") === d.url_publique}>Enregistrer</Button>
        </div>
      ) : (
        <p className="mt-1 text-xs text-muted-foreground">Seul un développeur peut la régler.</p>
      )}
    </section>
  )
}

function Presentation({ d, base, aller, recharger }: { d: EtatApi; base: string; aller: (p: Page) => void; recharger: () => void }) {
  const s = d.stats
  return (
    <div className="flex flex-col gap-4">
      <AdressePublique d={d} recharger={recharger} />
      <section className="panneau p-4">
        <div className="flex flex-wrap items-baseline gap-2">
          <h4 className="text-lg font-semibold">Dinos Tracking V1</h4>
          <span className="rounded bg-emerald-500/15 px-1.5 text-xs text-emerald-300">stable · {d.version}</span>
        </div>
        <p className="mt-1 max-w-3xl text-sm text-muted-foreground">
          Une API pour brancher vos outils (Google Sheets, n8n, Make, un bot, un autre site) : lire les chiffres des comptes, ajouter des comptes,
          lancer ou programmer des relevés. Elle a ses propres adresses, ses clés et ses limites, à part du site. Une clé appartient à un seul
          serveur et ne voit que ses comptes.
        </p>
        <div className="mt-3 grid gap-2 sm:grid-cols-4">
          {[
            [nombre(s.cles_actives), "clés actives"],
            [nombre(s.appels_24h), "appels sur 24 h"],
            [nombre(s.refuses_24h), "refusés (limites)"],
            [nombre(s.erreurs_24h), "autres erreurs"],
          ].map(([v, t]) => (
            <div key={t} className="rounded-lg bg-muted/50 p-3">
              <div className="text-xl font-semibold tabular-nums">{v}</div>
              <div className="text-xs text-muted-foreground">{t}</div>
            </div>
          ))}
        </div>
        <div className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-1 font-mono text-xs">
          <span>{base}</span>
          <a className="text-sky-400 hover:underline" href={`${base}/docs`} target="_blank" rel="noreferrer">Swagger (essayer en direct)</a>
          <a className="text-sky-400 hover:underline" href={`${base}/openapi.json`} target="_blank" rel="noreferrer">openapi.json</a>
        </div>
        <div className="mt-3 flex gap-2">
          <Button size="sm" onClick={() => aller("cles")}><KeyRound /> Créer une clé</Button>
          <Button size="sm" variant="outline" onClick={() => aller("emploi")}>Mode d'emploi</Button>
        </div>
      </section>
      <section className="panneau p-4">
        <h4 className="mb-2 text-sm font-medium">Derniers appels</h4>
        {s.derniers.length === 0 && <p className="text-sm text-muted-foreground">Aucun appel pour l'instant.</p>}
        <div className="flex flex-col text-sm">
          {s.derniers.map((a, i) => (
            <div key={i} className="grid grid-cols-[3.5rem_minmax(0,1fr)_3rem_4rem_7rem] items-center gap-2 border-t py-1 first:border-t-0">
              <Methode m={a.methode} />
              <span className="truncate font-mono text-xs">{a.route}</span>
              <span className={cn("tabular-nums text-xs", a.statut >= 400 ? "text-red-400" : "text-emerald-400")}>{a.statut}</span>
              <span className="text-right text-xs text-muted-foreground">{a.duree_ms ?? "–"} ms</span>
              <span className="truncate text-right text-xs text-muted-foreground" title={dateHeure(a.cree_le)}>{a.cle} · {ilYa(a.cree_le)}</span>
            </div>
          ))}
        </div>
      </section>
    </div>
  )
}

// --- Limites d'une clé ------------------------------------------------------------------------------
function LimitesCle({ k, site, dev, enregistrer }: { k: Cle; site: Limites; dev: boolean; enregistrer: (l: Partial<Limites>) => void }) {
  const [ouvert, setOuvert] = useState(false)
  const [v, setV] = useState<Partial<Limites>>(k.limites ?? {})
  const propres = k.limites && Object.keys(k.limites).length > 0
  const effectives = { ...site, ...(k.limites ?? {}) }
  return (
    <div className="w-full text-xs">
      <div className="flex flex-wrap items-center gap-x-2 text-muted-foreground">
        <span className={cn(propres && "text-sky-300")}>{propres ? "Limites propres" : "Limites du site"} :</span>
        {LIGNES_LIMITES.map(([c, , unite]) => (
          <span key={c} className={cn("tabular-nums", k.limites?.[c] != null && "text-foreground")}>
            {nombre(effectives[c])}
            {unite}
          </span>
        ))}
        <button className="text-sky-400 hover:underline" onClick={() => setOuvert(!ouvert)}>
          {ouvert ? "Fermer" : "Régler"}
        </button>
      </div>
      {ouvert && (
        <div className="mt-2 flex flex-wrap items-end gap-3 rounded-lg bg-muted/40 p-2.5">
          {LIGNES_LIMITES.map(([c, texte]) => (
            <label key={c} className="flex flex-col gap-1">
              <span className="text-muted-foreground">{texte}</span>
              <Input
                type="number"
                min={0}
                value={v[c] ?? ""}
                placeholder={String(site[c])}
                onChange={(e) => setV({ ...v, [c]: e.target.value === "" ? undefined : Number(e.target.value) })}
                className="h-7 w-28 text-xs"
              />
            </label>
          ))}
          <Button size="sm" onClick={() => enregistrer(v)}>Enregistrer</Button>
          <Button
            size="sm"
            variant="ghost"
            onClick={() => {
              setV({})
              enregistrer({})
            }}
          >
            Limites du site
          </Button>
          <span className="w-full text-muted-foreground">
            Vide = la limite du site. {dev ? "Développeur : tu peux dépasser le plafond du site." : "Tu peux baisser les limites de cette clé, pas dépasser celles du site (un développeur le peut)."}
          </span>
        </div>
      )}
    </div>
  )
}

// --- Clés -----------------------------------------------------------------------------------------
function Cles({ d, serveur, recharger }: { d: EtatApi; serveur: number; recharger: () => void }) {
  const [nom, setNom] = useState("")
  const [perms, setPerms] = useState<Perm[]>(["lecture"])
  const [nouvelle, setNouvelle] = useState<{ nom: string; cle: string } | null>(null)

  async function appel(p: Promise<unknown>, succes?: string) {
    try {
      await p
      if (succes) toast.success(succes)
    } catch (e) {
      toast.error((e as Error).message)
    }
    recharger()
  }
  async function creer() {
    try {
      const r = await api<{ nom: string; cle: string }>(`/integrations/${serveur}/api/cles`, { methode: "POST", corps: { nom, permissions: perms } })
      setNouvelle(r)
      setNom("")
      recharger()
    } catch (e) {
      toast.error((e as Error).message)
    }
  }
  const basculer = (liste: Perm[], p: Perm) => (liste.includes(p) ? liste.filter((x) => x !== p) : [...liste, p])

  return (
    <div className="flex flex-col gap-4">
      {nouvelle && (
        <section className="rounded-xl border border-emerald-500/40 bg-emerald-500/10 p-4">
          <h4 className="text-sm font-medium">Clé « {nouvelle.nom} » créée : copie-la maintenant</h4>
          <p className="mt-1 text-xs text-muted-foreground">Elle ne sera plus jamais affichée. Si tu la perds, coupe-la et crée-en une autre.</p>
          <div className="mt-2 flex gap-2">
            <code className="min-w-0 flex-1 truncate rounded-md bg-background/60 px-2.5 py-1.5 font-mono text-xs">{nouvelle.cle}</code>
            <Button size="sm" onClick={() => navigator.clipboard.writeText(nouvelle.cle).then(() => toast.success("Clé copiée"))}><Copy /> Copier</Button>
            <Button size="sm" variant="ghost" onClick={() => setNouvelle(null)}>J'ai copié</Button>
          </div>
        </section>
      )}

      <section className="panneau p-4">
        <h4 className="text-sm font-medium">Créer une clé</h4>
        <div className="mt-2 flex flex-wrap items-center gap-2">
          <Input value={nom} onChange={(e) => setNom(e.target.value)} placeholder="Nom de l'outil (ex. Google Sheets)" maxLength={40} className="h-8 w-64" />
          {(Object.keys(NOMS_PERM) as Perm[]).map((p) => (
            <button
              key={p}
              onClick={() => setPerms(basculer(perms, p))}
              title={d.permissions[p]}
              className={cn("rounded-md border px-2.5 py-1 text-xs", perms.includes(p) ? "border-sky-500 bg-sky-500/15 text-sky-300" : "text-muted-foreground")}
            >
              {NOMS_PERM[p]}
            </button>
          ))}
          <Button size="sm" onClick={creer} disabled={!nom.trim() || perms.length === 0}><KeyRound /> Créer</Button>
        </div>
        <ul className="mt-2 flex flex-col gap-0.5 text-xs text-muted-foreground">
          {(Object.keys(NOMS_PERM) as Perm[]).map((p) => (
            <li key={p}><b className="text-foreground">{NOMS_PERM[p]}</b> : {d.permissions[p]}</li>
          ))}
        </ul>
        <p className="mt-2 text-xs text-muted-foreground">Donne à chaque outil sa clé, avec seulement les permissions dont il a besoin. La clé ne voit que les comptes de ce serveur.</p>
      </section>

      <section className="panneau p-4">
        <h4 className="mb-2 text-sm font-medium">Clés du serveur</h4>
        {d.cles.length === 0 && <p className="text-sm text-muted-foreground">Aucune clé.</p>}
        <div className="flex flex-col text-sm">
          {d.cles.map((k) => (
            <div key={k.id} className={cn("flex flex-wrap items-center gap-x-4 gap-y-1 border-t py-2 first:border-t-0", !k.actif && "opacity-55")}>
              <div className="min-w-48 flex-1">
                <div className="font-medium">{k.nom} <span className="font-mono text-xs text-muted-foreground">it_live_…{k.fin}</span></div>
                <div className="text-xs text-muted-foreground">
                  créée {ilYa(k.cree_le)}{k.cree_par ? ` par ${k.cree_par}` : ""} · {k.dernier_appel ? `dernier appel ${ilYa(k.dernier_appel)}` : "jamais utilisée"} ·{" "}
                  {nombre(k.appels_24h)} appel(s) sur 24 h
                </div>
              </div>
              <div className="flex gap-1">
                {(Object.keys(NOMS_PERM) as Perm[]).map((p) => (
                  <button
                    key={p}
                    title={d.permissions[p]}
                    onClick={() =>
                      appel(api(`/integrations/${serveur}/api/cles/${k.id}`, { methode: "PATCH", corps: { permissions: basculer(k.permissions, p) } }))
                    }
                    className={cn("rounded-md border px-2 py-0.5 text-xs", k.permissions.includes(p) ? "border-sky-500 bg-sky-500/15 text-sky-300" : "text-muted-foreground")}
                  >
                    {NOMS_PERM[p]}
                  </button>
                ))}
              </div>
              <Button
                size="sm"
                variant="outline"
                onClick={() =>
                  appel(api(`/integrations/${serveur}/api/cles/${k.id}`, { methode: "PATCH", corps: { actif: !k.actif } }), k.actif ? "Clé coupée" : "Clé réactivée")
                }
              >
                {k.actif ? "Couper" : "Réactiver"}
              </Button>
              <Button
                size="sm"
                variant="ghost"
                className="text-red-400"
                aria-label={`Supprimer ${k.nom}`}
                onClick={() => {
                  if (confirm(`Supprimer la clé « ${k.nom} » ? L'outil qui l'utilise ne pourra plus appeler l'API. Ça ne peut pas être annulé.`))
                    appel(api(`/integrations/${serveur}/api/cles/${k.id}`, { methode: "DELETE" }), "Clé supprimée")
                }}
              >
                <Trash2 />
              </Button>
              <LimitesCle
                k={k}
                site={d.limites}
                dev={d.peut_changer_limites}
                enregistrer={(l) =>
                  appel(api(`/integrations/${serveur}/api/cles/${k.id}`, { methode: "PATCH", corps: { limites: l } }), "Limites de la clé enregistrées")
                }
              />
            </div>
          ))}
        </div>
      </section>
    </div>
  )
}

// --- Mode d'emploi ---------------------------------------------------------------------------------
function ModeEmploi({ base }: { base: string }) {
  return (
    <div className="flex max-w-3xl flex-col gap-5">
      <Texte titre="1. Créer une clé">
        <p>Dans <b>Clés et accès</b> : donne un nom (l'outil qui va s'en servir) et coche seulement les permissions utiles. Copie la clé tout de suite : elle ne sera plus affichée.</p>
      </Texte>
      <Texte titre="2. Premier appel">
        <p>Envoie la clé dans l'en-tête <code>Authorization: Bearer …</code> (ou <code>X-Api-Cle: …</code>). Jamais dans l'adresse.</p>
        <Code>{`curl ${base}/statut \\\n  -H "Authorization: Bearer it_live_TA_CLE"`}</Code>
      </Texte>
      <Texte titre="3. Lire les comptes et leurs chiffres">
        <Code>{`curl "${base}/comptes?par_page=100" -H "Authorization: Bearer it_live_TA_CLE"\ncurl "${base}/comptes/nom.du.compte/historique?jours=30" -H "Authorization: Bearer it_live_TA_CLE"\ncurl "${base}/stats/top?periode=7&par=va" -H "Authorization: Bearer it_live_TA_CLE"`}</Code>
      </Texte>
      <Texte titre="4. Ajouter un compte (permission Comptes)">
        <Code>{`curl -X POST ${base}/comptes \\\n  -H "Authorization: Bearer it_live_TA_CLE" -H "Content-Type: application/json" \\\n  -d '{"username": "nom.du.compte", "va_discord_id": "123456789012345678"}'`}</Code>
        <p>Le compte est vérifié sur Instagram (refusé s'il est privé ou n'existe pas) puis relevé une 1re fois.</p>
      </Texte>
      <Texte titre="5. Programmer un relevé (permission Relevés)">
        <Code>{`curl -X POST ${base}/releves \\\n  -H "Authorization: Bearer it_live_TA_CLE" -H "Content-Type: application/json" \\\n  -d '{"comptes": ["nom.du.compte"], "quand": "2026-11-25T20:00:00+01:00"}'`}</Code>
        <p>Sans <code>quand</code> : tout de suite. Suivre avec <code>GET /releves/{"{id}"}</code>, annuler avec <code>DELETE /releves/{"{id}"}</code> tant qu'il n'est pas lancé.</p>
      </Texte>
      <Texte titre="Google Sheets (Apps Script)">
        <Code>{`function chargerComptes() {\n  const r = UrlFetchApp.fetch("${base}/comptes?par_page=200", {\n    headers: { Authorization: "Bearer " + PropertiesService.getScriptProperties().getProperty("CLE_INSTA") },\n  });\n  const comptes = JSON.parse(r.getContentText()).comptes;\n  const feuille = SpreadsheetApp.getActiveSheet();\n  feuille.clear().appendRow(["Compte", "VA", "Abonnés", "Dernière publication"]);\n  comptes.forEach(c => feuille.appendRow([c.username, c.va_nom, c.abonnes, c.derniere_publication]));\n}`}</Code>
        <p>Range la clé dans les propriétés du script, pas dans le code.</p>
      </Texte>
      <Texte titre="n8n / Make">
        <p>Nœud <b>HTTP Request</b>, authentification <b>Header Auth</b> : nom <code>Authorization</code>, valeur <code>Bearer it_live_…</code>. Adresse de base : <code>{base}</code>.</p>
      </Texte>
      <Texte titre="Bonnes pratiques">
        <ul>
          <li>Une clé par outil : on peut couper l'une sans casser les autres.</li>
          <li>Respecte <code>Retry-After</code> quand l'API répond 429, et regarde les en-têtes <code>X-Limite-Minute-Restante</code>.</li>
          <li>Pour beaucoup de comptes, lis les pages (<code>page</code>, <code>par_page</code>) au lieu d'appeler compte par compte.</li>
          <li>Une clé qui a fuité : coupe-la tout de suite dans Clés et accès.</li>
        </ul>
      </Texte>
    </div>
  )
}

// --- Documentation (générée depuis openapi.json) -------------------------------------------------------
type Schema = { type?: string; format?: string; description?: string; $ref?: string; anyOf?: Schema[]; items?: Schema; properties?: Record<string, Schema>; required?: string[]; default?: unknown; maximum?: number; minimum?: number; maxLength?: number }
type Operation = {
  tags?: string[]
  summary?: string
  description?: string
  parameters?: { name: string; in: string; required?: boolean; description?: string; schema?: Schema }[]
  requestBody?: { content: Record<string, { schema: Schema }> }
  responses?: Record<string, { description?: string }>
}
type Spec = { paths: Record<string, Record<string, Operation>>; components?: { schemas?: Record<string, Schema> }; tags?: { name: string; description?: string }[] }

function permissionDe(methode: string, chemin: string): Perm | null {
  if (chemin === "/") return null
  if (methode === "GET") return "lecture"
  return chemin.startsWith("/releves") ? "releves" : "comptes"
}

function typeDe(s: Schema | undefined): string {
  if (!s) return ""
  if (s.anyOf) return s.anyOf.map(typeDe).filter((t) => t !== "null").join(" | ") + (s.anyOf.some((x) => x.type === "null") ? " (facultatif)" : "")
  if (s.type === "array") return `liste de ${typeDe(s.items)}`
  if (s.format === "date-time") return "date ISO"
  return { string: "texte", integer: "entier", boolean: "vrai/faux", number: "nombre" }[s.type ?? ""] ?? s.type ?? "objet"
}

function Documentation({ d, base }: { d: EtatApi; base: string }) {
  const [spec, setSpec] = useState<Spec | null>(null)
  useEffect(() => {
    fetch(`${d.base}/openapi.json`)
      .then((r) => r.json())
      .then(setSpec)
      .catch(() => toast.error("Documentation introuvable"))
  }, [d.base])
  const groupes = useMemo(() => {
    if (!spec) return []
    const g = new Map<string, { methode: string; chemin: string; op: Operation }[]>()
    for (const [chemin, ops] of Object.entries(spec.paths))
      for (const [methode, op] of Object.entries(ops)) {
        const t = op.tags?.[0] ?? "Autre"
        g.set(t, [...(g.get(t) ?? []), { methode: methode.toUpperCase(), chemin, op }])
      }
    return (spec.tags ?? []).map((t) => ({ ...t, routes: g.get(t.name) ?? [] }))
  }, [spec])
  if (!spec) return <Skeleton className="h-96" />
  const schemaCorps = (op: Operation): Schema | null => {
    const s = op.requestBody?.content["application/json"]?.schema
    if (!s?.$ref) return s ?? null
    return spec.components?.schemas?.[s.$ref.split("/").pop() ?? ""] ?? null
  }

  return (
    <div className="flex flex-col gap-4">
      <p className="text-sm text-muted-foreground">
        Base : <code className="font-mono text-xs">{base}</code> · générée depuis{" "}
        <a className="text-sky-400 hover:underline" href={`${base}/openapi.json`} target="_blank" rel="noreferrer">openapi.json</a>, toujours à jour ·{" "}
        <a className="text-sky-400 hover:underline" href={`${base}/docs`} target="_blank" rel="noreferrer">essayer dans Swagger</a>
      </p>
      {groupes.map((g) => (
        <section key={g.name} className="panneau p-4">
          <h4 className="text-sm font-medium">{g.name}</h4>
          <p className="text-xs text-muted-foreground">{g.description}</p>
          <div className="mt-2 flex flex-col">
            {g.routes.map(({ methode, chemin, op }) => {
              const perm = permissionDe(methode, chemin)
              const corps = schemaCorps(op)
              return (
                <details key={methode + chemin} className="group border-t py-2 first:border-t-0">
                  <summary className="flex cursor-pointer list-none flex-wrap items-center gap-2 text-sm">
                    <Methode m={methode} />
                    <span className="font-mono text-xs">{chemin}</span>
                    <span className="text-muted-foreground">{op.summary}</span>
                    {perm && <span className="ml-auto rounded bg-muted px-1.5 text-[10px] text-muted-foreground">{NOMS_PERM[perm]}</span>}
                  </summary>
                  <div className="mt-2 flex flex-col gap-2 pl-16 text-xs">
                    {op.description && <p className="whitespace-pre-line text-muted-foreground">{op.description}</p>}
                    {!!op.parameters?.length && (
                      <div>
                        <div className="mb-1 font-medium">Paramètres</div>
                        {op.parameters.map((p) => (
                          <div key={p.name} className="grid grid-cols-[9rem_7rem_minmax(0,1fr)] gap-2 border-t py-1 first:border-t-0">
                            <span className="font-mono">{p.name}{p.required && <span className="text-red-400"> *</span>}</span>
                            <span className="text-muted-foreground">{p.in === "path" ? "dans l'adresse" : "?" + typeDe(p.schema)}</span>
                            <span className="text-muted-foreground">
                              {p.description ?? ""}
                              {p.schema?.default !== undefined && p.schema.default !== null && ` (défaut : ${String(p.schema.default)})`}
                              {p.schema?.maximum !== undefined && ` (max ${p.schema.maximum})`}
                            </span>
                          </div>
                        ))}
                      </div>
                    )}
                    {corps?.properties && (
                      <div>
                        <div className="mb-1 font-medium">Corps JSON</div>
                        {Object.entries(corps.properties).map(([nom, s]) => (
                          <div key={nom} className="grid grid-cols-[9rem_7rem_minmax(0,1fr)] gap-2 border-t py-1 first:border-t-0">
                            <span className="font-mono">{nom}{corps.required?.includes(nom) && <span className="text-red-400"> *</span>}</span>
                            <span className="text-muted-foreground">{typeDe(s)}</span>
                            <span className="text-muted-foreground">{s.description ?? ""}</span>
                          </div>
                        ))}
                      </div>
                    )}
                    <div className="flex flex-wrap gap-x-3 text-muted-foreground">
                      Réponses : {Object.keys(op.responses ?? {}).join(", ")} · 401 clé invalide · 403 permission · 429 limite
                    </div>
                  </div>
                </details>
              )
            })}
          </div>
        </section>
      ))}
      <section className="panneau p-4">
        <h4 className="text-sm font-medium">Erreurs</h4>
        <p className="mt-1 text-xs text-muted-foreground">Toujours la même forme :</p>
        <Code>{`{ "erreur": { "code": "permission_manquante", "message": "Cette clé n'a pas la permission « comptes »" } }`}</Code>
        <div className="mt-2 grid gap-x-6 gap-y-0.5 text-xs sm:grid-cols-2">
          {[
            ["400 / 422", "parametres_invalides, refuse, va_inconnu, aucun_compte"],
            ["401", "cle_invalide, cle_coupee"],
            ["403", "permission_manquante, serveur_inactif"],
            ["404", "compte_inconnu, releve_inconnu, inexistant_sur_instagram"],
            ["409", "deja_lance (et compte déjà suivi par un autre VA)"],
            ["429", "limite_atteinte (+ en-tête Retry-After en secondes)"],
            ["503", "instagram_indisponible (réessayer après Retry-After)"],
            ["500", "erreur_serveur (notée dans les logs du site)"],
          ].map(([c, t]) => (
            <div key={c} className="flex gap-2 border-t py-1"><span className="w-16 font-mono">{c}</span><span className="text-muted-foreground">{t}</span></div>
          ))}
        </div>
      </section>
    </div>
  )
}

// --- Limites ---------------------------------------------------------------------------------------
function PageLimites({ d, recharger }: { d: EtatApi; recharger: () => void }) {
  const [v, setV] = useState<Limites>(d.limites)
  const lignes: [keyof Limites, string, string][] = [
    ["par_minute", "Appels par minute", "tous les appels de la clé"],
    ["par_jour", "Appels par 24 h", "fenêtre glissante"],
    ["ajouts_par_jour", "Comptes ajoutés par 24 h", "POST /comptes"],
    ["releves_par_heure", "Relevés de comptes par heure", "POST /releves (chaque compte compte)"],
  ]
  const propres = d.cles.filter((k) => k.limites && Object.keys(k.limites).length > 0)
  async function enregistrer() {
    try {
      await api("/integrations/api/limites", { methode: "PUT", corps: v })
      toast.success("Limites enregistrées")
      recharger()
    } catch (e) {
      toast.error((e as Error).message)
    }
  }
  return (
    <div className="flex max-w-3xl flex-col gap-4">
      <section className="panneau p-4">
        <h4 className="text-sm font-medium">Limites du site</h4>
        <p className="mb-2 text-xs text-muted-foreground">Elles s'appliquent à chaque clé, sauf si la clé a ses propres limites (Clés et accès › Régler). C'est aussi le plafond pour les admins.</p>
        {lignes.map(([k, t, aide]) => (
          <div key={k} className="flex items-center gap-3 border-t py-2 text-sm first:border-t-0">
            <div className="flex-1">
              <div>{t}</div>
              <div className="text-xs text-muted-foreground">{aide}</div>
            </div>
            {d.peut_changer_limites ? (
              <Input type="number" value={v[k]} onChange={(e) => setV({ ...v, [k]: Number(e.target.value) })} className="h-8 w-28 text-right" />
            ) : (
              <span className="font-medium tabular-nums">{nombre(d.limites[k])}</span>
            )}
          </div>
        ))}
        {d.peut_changer_limites && <Button size="sm" className="mt-2" onClick={enregistrer}>Enregistrer</Button>}
        {!d.peut_changer_limites && <p className="mt-2 text-xs text-muted-foreground">Seul un développeur peut changer les limites du site.</p>}
      </section>
      <section className="panneau p-4">
        <h4 className="mb-2 text-sm font-medium">Clés avec leurs propres limites</h4>
        {propres.length === 0 && <p className="text-xs text-muted-foreground">Aucune : toutes les clés suivent les limites du site.</p>}
        {propres.map((k) => (
          <div key={k.id} className="flex flex-wrap gap-x-3 border-t py-1.5 text-sm first:border-t-0">
            <span className="font-medium">{k.nom}</span>
            {LIGNES_LIMITES.map(([c, , unite]) => (
              <span key={c} className={cn("tabular-nums text-xs", k.limites?.[c] != null ? "text-foreground" : "text-muted-foreground")}>
                {nombre(k.limites?.[c] ?? d.limites[c])}
                {unite}
              </span>
            ))}
          </div>
        ))}
      </section>
      <Texte titre="Quand une limite est atteinte">
        <p>L'API répond <code>429</code> avec <code>{`{"erreur": {"code": "limite_atteinte"}}`}</code> et l'en-tête <code>Retry-After</code> (secondes à attendre). Rien n'est fait.</p>
        <p>Chaque réponse donne <code>X-Limite-Minute-Restante</code> et <code>X-Limite-Jour-Restante</code>. <code>GET /statut</code> donne aussi les limites.</p>
        <p>Les relevés demandés par l'API passent par la même file que le site, avant la tournée normale mais après les relevés lancés à la main. Plus il y en a, plus les relecteurs Instagram travaillent : garde des limites raisonnables.</p>
      </Texte>
    </div>
  )
}

// --- Versions, conditions, politique, doc du site -------------------------------------------------------------
function Versions({ d }: { d: EtatApi }) {
  return (
    <div className="flex max-w-3xl flex-col gap-5">
      <Texte titre={`Dinos Tracking V1 · ${d.version} · 24 novembre 2026 · première version, actuelle`}>
        <ul>
          <li>Statut, comptes (liste, fiche, historique, publications), ajout / modification de comptes.</li>
          <li><code>DELETE /comptes/{"{username}"}</code> demande un <b>motif</b> (<code>banni</code>, <code>performance</code>, <code>abandonne</code>, <code>autre</code>) et une précision facultative (<code>detail</code>). Le compte part dans la Corbeille du site, avec toutes ses données.</li>
          <li>Relevés tout de suite ou programmés (30 jours à l'avance au plus), suivi et annulation.</li>
          <li>VA, équipes, top (VA, équipes, comptes), alertes et notifications du serveur.</li>
          <li>Clés par serveur avec permissions (lecture, comptes, relevés), limites par clé, journal des appels.</li>
        </ul>
      </Texte>
      <Texte titre="Règles des versions">
        <ul>
          <li>L'adresse porte la version : <code>/dinos-tracking-v1/</code>. Une V2 aurait sa propre adresse, la V1 continuerait de marcher.</li>
          <li>Dans une même version, on peut <b>ajouter</b> (routes, champs, paramètres facultatifs) sans prévenir : vos outils doivent ignorer les champs qu'ils ne connaissent pas.</li>
          <li>Un changement qui casse (champ retiré ou renommé, comportement différent) n'arrive que dans une nouvelle version.</li>
          <li>Une version remplacée reste disponible <b>au moins 6 mois</b> après l'annonce, notée ici.</li>
        </ul>
      </Texte>
    </div>
  )
}

function Conditions({ d }: { d: EtatApi }) {
  return (
    <div className="flex max-w-3xl flex-col gap-5">
      <p className="rounded-lg border border-amber-500/30 bg-amber-500/10 px-3 py-2 text-xs text-amber-200">
        Brouillon rédigé pour le site, pas un texte juridique vérifié. À faire relire avant de donner une clé à un partenaire extérieur.
      </p>
      <Texte titre="Conditions d'utilisation de l'API Dinos Tracking V1">
        <p>Version {d.version}, du 24 novembre 2026. Utiliser une clé, c'est accepter ces conditions.</p>
      </Texte>
      <Texte titre="1. Accès">
        <ul>
          <li>Une clé est créée par un admin d'un serveur, pour un outil. Elle est personnelle à cet outil : ne la partagez pas, ne la publiez pas, ne la mettez pas dans une adresse ou un code visible.</li>
          <li>L'admin peut couper ou supprimer une clé à tout moment, sans préavis. Les développeurs du site peuvent couper l'accès en cas d'abus.</li>
        </ul>
      </Texte>
      <Texte titre="2. Usage permis">
        <ul>
          <li>Suivre et analyser les comptes Instagram suivis par votre serveur, pour votre activité.</li>
          <li>Ajouter des comptes, programmer des relevés, dans les limites affichées.</li>
        </ul>
      </Texte>
      <Texte titre="3. Interdit">
        <ul>
          <li>Contourner les limites (plusieurs clés pour le même outil, appels en rafale), ou chercher à accéder aux données d'un autre serveur.</li>
          <li>Revendre ou republier les données en masse, ou s'en servir pour harceler, surveiller une personne privée ou faire du spam.</li>
          <li>Suivre des comptes privés ou des comptes sans rapport avec votre activité.</li>
        </ul>
      </Texte>
      <Texte titre="4. Données Instagram">
        <p>Les chiffres viennent de relevés de comptes publics. Ils peuvent être en retard, incomplets ou faux (Instagram ne donne pas les vues des photos, peut bloquer un relevé). L'API est fournie telle quelle, sans garantie de disponibilité. Vous restez responsable de l'usage que vous en faites, y compris vis-à-vis des règles d'Instagram.</p>
      </Texte>
      <Texte titre="5. Changements">
        <p>Ces conditions et l'API peuvent évoluer. Les changements qui cassent suivent les règles de la page Versions.</p>
      </Texte>
    </div>
  )
}

function Politique() {
  return (
    <div className="flex max-w-3xl flex-col gap-5">
      <p className="rounded-lg border border-amber-500/30 bg-amber-500/10 px-3 py-2 text-xs text-amber-200">
        Brouillon rédigé pour le site, pas un texte juridique vérifié (RGPD notamment). À faire relire.
      </p>
      <Texte titre="Ce que l'API donne">
        <ul>
          <li>Des comptes Instagram <b>publics</b> suivis par le serveur : nom, bio, lien, catégorie, abonnés, publications (vues, likes, commentaires, légende, hashtags).</li>
          <li>Les membres du serveur : nom affiché, identifiant Discord, rôle, équipe. Ni e-mail, ni téléphone.</li>
          <li>Jamais : les mots de passe et clés 2FA des relecteurs, les proxys, les clés d'API, les webhooks Discord, les données d'un autre serveur.</li>
        </ul>
      </Texte>
      <Texte titre="Ce que le site garde sur les appels">
        <ul>
          <li>Chaque appel : la clé, la méthode, le modèle de l'adresse (ex. <code>/comptes/{"{username}"}</code>), le code de réponse, la durée, l'adresse IP. Gardé <b>30 jours</b>.</li>
          <li>Les actions importantes (clé créée, coupée, supprimée) sont aussi dans les Logs du site.</li>
        </ul>
      </Texte>
      <Texte titre="Sécurité des clés">
        <ul>
          <li>Une clé est montrée une seule fois. Le site n'en garde que l'<b>empreinte</b> (SHA-256) : même avec la base, on ne peut pas la retrouver.</li>
          <li>Une clé n'agit que sur son serveur et avec ses permissions.</li>
          <li>Utilisez l'API en HTTPS. Une clé qui a pu fuiter doit être coupée tout de suite.</li>
        </ul>
      </Texte>
      <Texte titre="Durée de conservation des données suivies">
        <ul>
          <li>Les chiffres sont gardés tant que le compte est suivi. Un compte retiré part dans la Corbeille avec ses données ; seuls les développeurs du site l'effacent pour de bon.</li>
          <li>Les notifications sont gardées 3 jours, les relevés « minute par minute » des publications 30 jours.</li>
        </ul>
      </Texte>
    </div>
  )
}

function DocSite() {
  const pages: [string, string, string][] = [
    ["Comptes", "Tout le monde", "La liste des comptes suivis et la fiche de chacun : abonnés, vues, publications, historique, VA."],
    ["Vue globale", "Tout le monde", "Les chiffres de tous les comptes visibles sur une période."],
    ["Moniteur", "Admins, devs", "Les relevés du mois, par tournée, et l'état des relecteurs en direct."],
    ["Performances", "Admins, devs", "Top (VA, équipes, comptes, serveurs) et Analyse (premières heures, quand publier, formats, régularité, portée)."],
    ["Contrôle", "Admins, devs", "Planning des relevés, alertes, pubs qui décollent, relecteurs, comptes à problème, historique des tournées."],
    ["Administration › Intégrations", "Admins (leur serveur), devs", "Discord (deux salons par serveur) et l'API REST Dinos Tracking V1."],
    ["Administration › Comptes, Proxys, Collecte, Logs, Data", "Devs", "Relecteurs Instagram, proxys, réglages de collecte, journal du site, tout ce que la base garde."],
    ["Équipe, Utilisateurs", "Admins, TL", "Les équipes et les rôles des membres du serveur."],
    ["Serveurs, Voir comme", "Devs", "Les serveurs Discord partenaires, et voir le site comme une autre personne (lecture seule)."],
    ["Paramètres", "Tout le monde", "Thème, page d'arrivée, tri de la liste, notifications de la cloche."],
  ]
  return (
    <div className="flex max-w-3xl flex-col gap-5">
      <Texte titre="Dinos Tracking">
        <p>Le site suit des comptes Instagram publics pour les serveurs Discord partenaires. On se connecte avec Discord ; ce qu'on voit dépend du rôle sur chaque serveur : <b>dev</b> (tout), <b>admin</b> (son serveur), <b>TL</b> (son équipe), <b>utilisateur / VA</b> (ses comptes).</p>
        <p>Des comptes « relecteurs » Instagram relèvent les comptes suivis plusieurs fois par jour (tournées programmées, relevés lancés à la main, par une alerte ou par l'API).</p>
      </Texte>
      <section className="panneau p-4">
        <h4 className="mb-2 text-sm font-medium">Les pages</h4>
        {pages.map(([p, qui, quoi]) => (
          <div key={p} className="grid grid-cols-[12rem_9rem_minmax(0,1fr)] gap-3 border-t py-1.5 text-sm first:border-t-0">
            <span className="font-medium">{p}</span>
            <span className="text-xs text-muted-foreground">{qui}</span>
            <span className="text-muted-foreground">{quoi}</span>
          </div>
        ))}
      </section>
      <Texte titre="Bon à savoir">
        <ul>
          <li>Instagram ne donne les vues que pour les reels et les vidéos ; pour les photos, le site utilise les likes.</li>
          <li>Les comptes privés ne peuvent pas être suivis.</li>
          <li>Chaque serveur est isolé : ses comptes, ses alertes, ses salons Discord et ses clés d'API ne sont visibles que par lui (et les devs).</li>
        </ul>
      </Texte>
    </div>
  )
}
