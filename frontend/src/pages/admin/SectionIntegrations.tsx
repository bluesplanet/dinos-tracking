// Administration > Intégrations : Discord, SERVEUR PAR SERVEUR (admins de chaque serveur, et développeurs).
// Deux salons (admins, utilisateurs), chacun son webhook ; puis, pour chaque message : où il part et qui est mentionné
// (propriétaire du compte, son TL, les admins, des rôles Discord ajoutés à la main).
// L'adresse du webhook n'est jamais renvoyée par le serveur : on n'en voit que la fin.
import { useCallback, useEffect, useState, useRef } from "react"
import { Check, Plus, ShieldCheck, Users, X } from "lucide-react"
import { toast } from "sonner"

import { Button } from "@/components/ui/button"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { Input } from "@/components/ui/input"
import { Skeleton } from "@/components/ui/skeleton"
import { resumeAlerte, type Alerte } from "@/lib/alertes"
import { lireChemin, naviguer, useChemin } from "@/lib/adresse"
import { api } from "@/lib/api"
import { useDerniereReponse } from "@/lib/reponses"
import { ApiRest } from "@/pages/admin/ApiRest"
import { ChampHeure } from "@/components/ChampHeure"
import { ilYa } from "@/lib/format"
import { cn } from "@/lib/utils"
import { BotDiscord } from "@/pages/admin/BotDiscord"
import { Segment } from "@/components/Systeme"

type NomSalon = "admins" | "utilisateurs"
type Salon = {
  salon: NomSalon
  fin: string | null
  nom: string | null
  dernier_envoi: string | null
  derniere_erreur: string | null
  en_attente: number
}
type Mentions = { proprietaire: boolean; tl: boolean; admins: boolean; roles: string[]; everyone?: boolean }
type Route = { admins: boolean; utilisateurs: boolean; mentions: Mentions }
type RoleDiscord = { role_id: string; nom: string }
type Ligne = Route & { params: { heure?: string; jour?: number; ratio?: number } }
type AlerteRoute = Route & Pick<Alerte, "id" | "nom" | "type" | "couleur" | "params" | "actif"> & { tous_serveurs: boolean }
type Etat = {
  salons: Partial<Record<NomSalon, Salon>>
  routage: Record<"resume" | "semaine" | "hors_norme" | "pub_suivie", Ligne>
  alertes: AlerteRoute[]
  membres_jamais_connectes: number
  roles: RoleDiscord[]
}

const JOURS = ["Lundi", "Mardi", "Mercredi", "Jeudi", "Vendredi", "Samedi", "Dimanche"]
const SALONS: { v: NomSalon; titre: string; aide: string; icone: React.ReactNode }[] = [
  { v: "admins", titre: "Salon admins", aide: "Le salon que seuls les admins voient.", icone: <ShieldCheck className="size-4" /> },
  { v: "utilisateurs", titre: "Salon utilisateurs", aide: "Le salon de tout le monde (les VA).", icone: <Users className="size-4" /> },
]


export function SectionIntegrations({ dev = false }: { dev?: boolean }) {
  const [serveurs, setServeurs] = useState<{ id: number; nom: string }[] | null>(null)
  const [sv, setSv] = useState<number | null>(null)
  const [d, setD] = useState<Etat | null>(null)
  // L'onglet est dans l'adresse : /administration/integrations/discord | api | bot
  const ongletsPermis = dev ? ["discord", "api", "bot"] : ["discord", "api"]
  const demande = lireChemin(useChemin()).morceaux[1]
  const garde = localStorage.getItem("dinos-tracking-integrations-onglet")
  const onglet = (ongletsPermis.includes(demande ?? "") ? demande : ongletsPermis.includes(garde ?? "") ? garde : "discord") as "discord" | "api" | "bot"
  useEffect(() => {
    if (lireChemin(location.pathname).morceaux[0] === "integrations" && demande !== onglet)
      naviguer(`/administration/integrations/${onglet}`, true)
  }, [demande, onglet])
  function changerOnglet(o: "discord" | "api" | "bot") {
    localStorage.setItem("dinos-tracking-integrations-onglet", o)
    naviguer(`/administration/integrations/${o}`)
  }

  useEffect(() => {
    api<{ id: number; nom: string }[]>("/integrations")
      .then((l) => {
        setServeurs(l)
        const garde = Number(localStorage.getItem("dinos-tracking-integrations-serveur"))
        setSv(l.some((s) => s.id === garde) ? garde : (l[0]?.id ?? null))
      })
      .catch((e) => toast.error(e.message))
  }, [])

  const garder = useDerniereReponse()
  const svActuel = useRef(sv)
  svActuel.current = sv
  const charger = useCallback(() => {
    if (sv == null) return
    setD(null)
    garder(api<Etat>(`/integrations/${sv}`))
      .then(setD)
      .catch((e) => toast.error(e.message))
  }, [sv, garder])
  useEffect(charger, [charger])

  function choisir(id: number) {
    setSv(id)
    localStorage.setItem("dinos-tracking-integrations-serveur", String(id))
  }

  async function appel(chemin: string, methode: "PUT" | "POST" | "DELETE", corps?: unknown, succes?: string) {
    try {
      const pour = sv
      const r = await api<Etat>(`/integrations/${pour}${chemin}`, { methode, corps })
      if (svActuel.current === pour) setD(r) // serveur changé entre-temps : on n'affiche pas l'ancien
      if (succes) toast.success(succes)
      return true
    } catch (e) {
      toast.error((e as Error).message)
      return false
    }
  }

  function regler(cle: string, r: Route, params?: Ligne["params"]) {
    appel("/routage", "PUT", { cle, admins: r.admins, utilisateurs: r.utilisateurs, mention: r.mentions.proprietaire, mentions: r.mentions, params })
  }

  if (serveurs && serveurs.length === 0) return <p className="text-sm text-muted-foreground">Tu n'es admin d'aucun serveur.</p>

  return (
    <div className="flex min-h-0 flex-col gap-4 overflow-y-auto">
      <div className="flex flex-wrap items-center gap-3">
        <h2 className="titre-page">Intégrations</h2>
        <Segment
          valeur={onglet}
          options={(dev ? (["discord", "api", "bot"] as const) : (["discord", "api"] as const)).map((o) => ({
            v: o,
            texte: o === "discord" ? "Discord" : o === "api" ? "API REST" : "Bot Discord",
          }))}
          onChange={changerOnglet}
        />
        <span className="text-sm text-muted-foreground">{onglet === "bot" ? "pour tout le site" : "réglé serveur par serveur"}</span>
        <div className={cn("ml-auto flex flex-wrap gap-1", onglet === "bot" && "hidden")}>
          {(serveurs ?? []).map((s) => (
            <button
              key={s.id}
              onClick={() => choisir(s.id)}
              className={cn("rounded-md border px-2.5 py-1 text-xs text-muted-foreground hover:text-foreground", sv === s.id && "border-sky-500/50 bg-sky-500/15 text-sky-300")}
            >
              {s.nom}
            </button>
          ))}
        </div>
      </div>

      {onglet === "bot" ? (
        <BotDiscord />
      ) : onglet === "api" ? (
        sv != null ? <ApiRest key={sv} serveur={sv} /> : <Skeleton className="h-96" />
      ) : !d ? (
        <Skeleton className="h-96" />
      ) : (
        <>
          <div className="grid gap-3 lg:grid-cols-2">
            {SALONS.map((s) => (
              <CarteSalon
                key={`${sv}-${s.v}`}
                info={s}
                salon={d.salons[s.v]}
                brancher={(url) => appel(`/salons/${s.v}`, "PUT", { url }, "Salon branché")}
                tester={() => appel(`/salons/${s.v}/tester`, "POST", undefined, "Message de test envoyé")}
                couper={() => {
                  if (confirm(`Couper le ${s.titre.toLowerCase()} ? Plus rien n'y sera envoyé.`)) appel(`/salons/${s.v}`, "DELETE", undefined, "Salon coupé")
                }}
              />
            ))}
          </div>

          <section className="panneau p-4">
            <h4 className="text-sm font-medium">Messages envoyés sur Discord</h4>
            <p className="text-xs text-muted-foreground">
              Pour chaque message : dans quel salon il part, et qui reçoit une notification Discord (mention). Rien de coché : le message
              n'est pas envoyé.
            </p>
            <div className="mt-3 grid grid-cols-[minmax(0,1.3fr)_minmax(0,1fr)_minmax(0,1.6fr)] gap-x-4 text-xs text-muted-foreground">
              <span>Message</span>
              <span>Part dans</span>
              <span>Mentionner (notifier)</span>
            </div>

            <LigneMessage
              titre="Résumé du soir"
              aide="Vues, abonnés, nouvelles publications, top 3 des VA, compte du jour"
              r={d.routage.resume}
              salons={d.salons}
              roles={d.roles}
              proprietaire="Top 3 des VA"
              everyone="@everyone"
              onChange={(r) => regler("resume", r, d.routage.resume.params)}
            >
              <ChampHeure valeur={d.routage.resume.params.heure ?? "22:00"} onChange={(v) => regler("resume", d.routage.resume, { heure: v })} />
            </LigneMessage>
            <LigneMessage
              titre="Top de la semaine"
              aide="Vues de la semaine et évolution, meilleure équipe, plus forte croissance, comptes à surveiller"
              r={d.routage.semaine}
              salons={d.salons}
              roles={d.roles}
              proprietaire="Top 3 des VA"
              everyone="@everyone"
              onChange={(r) => regler("semaine", r, d.routage.semaine.params)}
            >
              <Select
                value={String(d.routage.semaine.params.jour)}
                onValueChange={(v) => regler("semaine", d.routage.semaine, { ...d.routage.semaine.params, jour: Number(v) })}
              >
                <SelectTrigger size="sm" className="h-8 text-sm">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {JOURS.map((j, i) => (
                    <SelectItem key={j} value={String(i)} className="text-xs">{j}</SelectItem>
                  ))}
                </SelectContent>
              </Select>
              <ChampHeure valeur={d.routage.semaine.params.heure ?? "10:00"} onChange={(v) => regler("semaine", d.routage.semaine, { ...d.routage.semaine.params, heure: v })} />
            </LigneMessage>
            <LigneMessage
              titre="Publication hors norme"
              aide="Dès qu'une publication de moins de 48 h dépasse l'habitude de son compte"
              r={d.routage.hors_norme}
              salons={d.salons}
              roles={d.roles}
              onChange={(r) => regler("hors_norme", r, d.routage.hors_norme.params)}
            >
              <span className="flex items-center gap-1 text-xs text-muted-foreground">
                <Input type="number" min={1.5} max={20} step={0.5} defaultValue={d.routage.hors_norme.params.ratio} className="h-7 w-16 text-xs"
                  onBlur={(e) => Number(e.target.value) !== d.routage.hors_norme.params.ratio && regler("hors_norme", d.routage.hors_norme, { ratio: Number(e.target.value) })} />
                × l'habitude
              </span>
            </LigneMessage>

            {d.routage.pub_suivie && (
              <LigneMessage
                titre="Pubs suivies"
                aide="Décolle, bilan et arrêt d'une pub suivie"
                r={d.routage.pub_suivie}
                salons={d.salons}
                roles={d.roles}
                proprietaire="Le VA"
                everyone="@everyone"
                onChange={(r) => regler("pub_suivie", r, {})}
              />
            )}

            <div className="mt-4 border-t pt-2 text-xs text-muted-foreground">
              Alertes · le seuil (ex. nombre de jours sans pub), la couleur et les comptes visés se règlent dans Contrôle
            </div>
            {d.alertes.length === 0 && <p className="py-2 text-xs text-muted-foreground">Aucune alerte sur ce serveur.</p>}
            {d.alertes.map((a) => (
              <LigneMessage
                key={a.id}
                titre={a.type === "sans_pub" ? `Pas de pub depuis ${a.params.jours ?? 1} jour${(a.params.jours ?? 1) > 1 ? "s" : ""}` : a.nom}
                aide={`${a.type === "sans_pub" ? a.nom : resumeAlerte(a)}${a.tous_serveurs ? " · alerte de tous les serveurs" : ""}${a.actif ? "" : " · coupée dans Contrôle"}`}
                couleur={a.couleur}
                pale={!a.actif}
                r={a}
                salons={d.salons}
                roles={d.roles}
                proprietaire={a.type === "va_min" ? "Le VA concerné" : undefined}
                onChange={(r) => regler(`alerte:${a.id}`, r)}
              />
            ))}
          </section>

          <RolesDiscord
            roles={d.roles}
            ajouter={(nom, role_id) => appel("/roles", "POST", { nom, role_id }, `Rôle @${nom} ajouté`)}
            retirer={(r) => {
              if (confirm(`Retirer le rôle @${r.nom} ? Il ne sera plus mentionné nulle part.`)) appel(`/roles/${r.role_id}`, "DELETE", undefined, "Rôle retiré")
            }}
          />

          <p className="text-xs text-muted-foreground">
            Un même problème n'est envoyé qu'une fois : il repart seulement s'il se règle puis revient. Un VA n'est mentionné que s'il est sur
            ce serveur Discord et voit le salon.
            {d.membres_jamais_connectes > 0 &&
              ` ${d.membres_jamais_connectes} membre(s) ne se sont jamais connectés au site : leur nom est écrit sans les mentionner.`}
          </p>
        </>
      )}
    </div>
  )
}

function Puce({ actif, onClick, children, pale, title }: { actif: boolean; onClick: () => void; children: React.ReactNode; pale?: boolean; title?: string }) {
  return (
    <button
      type="button"
      role="checkbox"
      aria-checked={actif}
      title={title}
      onClick={onClick}
      className={cn(
        "inline-flex items-center gap-1 rounded-md border px-2 py-0.5 text-xs",
        actif ? "border-sky-500/60 bg-sky-500/15 text-sky-300" : "text-muted-foreground hover:text-foreground",
        pale && "opacity-50",
      )}
    >
      {actif && <Check className="size-3" />}
      {children}
    </button>
  )
}

function LigneMessage({
  titre,
  aide,
  r,
  salons,
  roles,
  onChange,
  children,
  couleur,
  pale,
  proprietaire = "Propriétaire du compte",
  everyone,
}: {
  titre: string
  aide: string
  r: Route
  salons: Etat["salons"]
  roles: RoleDiscord[]
  onChange: (r: Route) => void
  children?: React.ReactNode
  couleur?: string
  pale?: boolean
  proprietaire?: string
  everyone?: string // texte de la puce @everyone (résumés seulement)
}) {
  const m = r.mentions
  const changer = (x: Partial<Mentions>) => onChange({ ...r, mentions: { ...m, ...x } })
  const basculerRole = (id: string) => changer({ roles: m.roles.includes(id) ? m.roles.filter((x) => x !== id) : [...m.roles, id] })
  return (
    <div className={cn("grid grid-cols-[minmax(0,1.3fr)_minmax(0,1fr)_minmax(0,1.6fr)] items-start gap-x-4 border-t py-2.5 text-sm", pale && "opacity-55")}>
      <div className="min-w-0">
        <div className="flex items-center gap-1.5">
          {couleur && <span className="size-2 shrink-0 rounded-full" style={{ background: couleur }} />}
          <span className="font-medium">{titre}</span>
        </div>
        <div className="text-xs text-muted-foreground">{aide}</div>
        {children && <div className="mt-1.5 flex items-center gap-1.5">{children}</div>}
      </div>
      <div className="flex flex-wrap gap-1">
        <Puce actif={r.admins} pale={!salons.admins} title={salons.admins ? undefined : "Salon admins pas encore branché"} onClick={() => onChange({ ...r, admins: !r.admins })}>
          Salon admins
        </Puce>
        <Puce actif={r.utilisateurs} pale={!salons.utilisateurs} title={salons.utilisateurs ? undefined : "Salon utilisateurs pas encore branché"} onClick={() => onChange({ ...r, utilisateurs: !r.utilisateurs })}>
          Salon utilisateurs
        </Puce>
      </div>
      <div className="flex flex-wrap gap-1">
        <Puce actif={m.proprietaire} onClick={() => changer({ proprietaire: !m.proprietaire })}>{proprietaire}</Puce>
        <Puce actif={m.tl} title="Le chef d'équipe de ce VA" onClick={() => changer({ tl: !m.tl })}>Son TL</Puce>
        <Puce actif={m.admins} title="Les admins du serveur" onClick={() => changer({ admins: !m.admins })}>Admins</Puce>
        {everyone && (
          <Puce actif={!!m.everyone} title="Tout le salon est notifié (pour les pubs suivies : le bilan seulement)" onClick={() => changer({ everyone: !m.everyone })}>{everyone}</Puce>
        )}
        {roles.map((ro) => (
          <Puce key={ro.role_id} actif={m.roles.includes(ro.role_id)} onClick={() => basculerRole(ro.role_id)}>@{ro.nom}</Puce>
        ))}
      </div>
    </div>
  )
}

function RolesDiscord({ roles, ajouter, retirer }: { roles: RoleDiscord[]; ajouter: (nom: string, id: string) => Promise<boolean>; retirer: (r: RoleDiscord) => void }) {
  const [nom, setNom] = useState("")
  const [id, setId] = useState("")
  return (
    <section className="panneau p-4">
      <h4 className="text-sm font-medium">Rôles Discord à mentionner</h4>
      <p className="text-xs text-muted-foreground">
        Ajoute ici les rôles de ton serveur Discord (ex. @Manager, @VA), puis coche-les sur les messages au-dessus. Le site ne peut pas lire la
        liste de tes rôles tout seul : il faut leur identifiant.
      </p>
      {roles.length > 0 && (
        <div className="mt-2 flex flex-wrap gap-1.5">
          {roles.map((r) => (
            <span key={r.role_id} className="inline-flex items-center gap-1 rounded-md bg-muted px-2 py-0.5 text-xs">
              @{r.nom} <span className="font-mono text-[10px] text-muted-foreground">{r.role_id}</span>
              <button aria-label={`Retirer @${r.nom}`} onClick={() => retirer(r)} className="text-muted-foreground hover:text-red-400">
                <X className="size-3" />
              </button>
            </span>
          ))}
        </div>
      )}
      <div className="mt-2 flex flex-wrap items-center gap-2">
        <Input value={nom} onChange={(e) => setNom(e.target.value)} placeholder="Nom (ex. Manager)" maxLength={40} className="h-8 w-40 text-xs" />
        <Input value={id} onChange={(e) => setId(e.target.value.replace(/\D/g, ""))} placeholder="ID du rôle (ex. 112233445566778899)" className="h-8 w-64 font-mono text-xs" />
        <Button
          size="sm"
          disabled={!nom.trim() || id.length < 15}
          onClick={async () => {
            if (await ajouter(nom.trim(), id)) {
              setNom("")
              setId("")
            }
          }}
        >
          <Plus /> Ajouter
        </Button>
      </div>
      <p className="mt-1.5 text-[11px] text-muted-foreground">
        Discord › Paramètres › Avancés › Mode développeur, puis Paramètres du serveur › Rôles › clic droit sur le rôle › Copier l'identifiant.
      </p>
    </section>
  )
}

function CarteSalon({
  info,
  salon,
  brancher,
  tester,
  couper,
}: {
  info: (typeof SALONS)[number]
  salon: Salon | undefined
  brancher: (url: string) => Promise<boolean>
  tester: () => void
  couper: () => void
}) {
  const [changer, setChanger] = useState(false)
  const [url, setUrl] = useState("")
  const [envoi, setEnvoi] = useState(false)
  const formulaire = !salon || changer

  async function valider() {
    setEnvoi(true)
    if (await brancher(url.trim())) {
      setUrl("")
      setChanger(false)
    }
    setEnvoi(false)
  }

  return (
    <section className="flex flex-col gap-3 panneau p-4">
      <div className="flex items-center gap-3">
        <span className={cn("flex size-8 items-center justify-center rounded-full", info.v === "admins" ? "bg-red-500/15 text-red-300" : "bg-sky-500/15 text-sky-300")}>
          {info.icone}
        </span>
        <div className="min-w-0 flex-1">
          <div className="text-sm font-medium">{info.titre}</div>
          {salon ? (
            <div className={cn("truncate text-xs", salon.derniere_erreur ? "text-red-400" : "text-muted-foreground")}>
              {salon.derniere_erreur
                ? salon.derniere_erreur
                : salon.dernier_envoi
                  ? `Branché · dernier envoi ${ilYa(salon.dernier_envoi)}`
                  : "Branché · rien envoyé pour l'instant"}
              {salon.en_attente > 0 && ` · ${salon.en_attente} en attente`}
            </div>
          ) : (
            <div className="text-xs text-muted-foreground">{info.aide} Pas encore branché.</div>
          )}
        </div>
      </div>
      {salon && !changer && (
        <>
          <div className="truncate rounded-md bg-muted/50 px-2.5 py-1.5 font-mono text-xs text-muted-foreground">
            {salon.nom ? `${salon.nom} · ` : ""}discord.com/api/webhooks/•••••••••••{salon.fin}
          </div>
          <div className="flex flex-wrap gap-2">
            <Button size="sm" variant="outline" onClick={tester}>Envoyer un test</Button>
            <Button size="sm" variant="outline" onClick={() => setChanger(true)}>Changer</Button>
            <Button size="sm" variant="ghost" className="text-red-400" onClick={couper}>Couper</Button>
          </div>
        </>
      )}
      {formulaire && (
        <div className="flex flex-col gap-2">
          <p className="text-xs text-muted-foreground">
            Sur Discord : paramètres du salon › Intégrations › Webhooks › Nouveau webhook, puis « Copier l'URL du webhook ». Le webhook doit être sur
            le serveur Discord de ce serveur.
          </p>
          <div className="flex gap-2">
            <Input
              value={url}
              onChange={(e) => setUrl(e.target.value)}
              placeholder="https://discord.com/api/webhooks/..."
              autoComplete="off"
              spellCheck={false}
              className="h-8 font-mono text-xs"
            />
            <Button size="sm" onClick={valider} disabled={envoi || url.trim().length < 20}>Brancher</Button>
            {changer && <Button size="sm" variant="ghost" onClick={() => setChanger(false)}>Annuler</Button>}
          </div>
          <p className="text-[11px] text-muted-foreground">L'adresse est chiffrée. On ne la revoit plus jamais en entier.</p>
        </div>
      )}
    </section>
  )
}
