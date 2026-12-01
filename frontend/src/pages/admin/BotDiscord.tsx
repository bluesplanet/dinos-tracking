// Administration > Intégrations > Bot Discord (développeurs) : le jeton du bot qui coupe l'accès d'un banni
// tout de suite. Le jeton est gardé chiffré sur le serveur et jamais réaffiché.
import { useCallback, useEffect, useState } from "react"
import { Bot, ExternalLink, Trash2 } from "lucide-react"
import { toast } from "sonner"

import { ChampNombre } from "@/components/ChampNombre"
import { Interrupteur } from "@/components/Interrupteur"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Skeleton } from "@/components/ui/skeleton"
import { api } from "@/lib/api"
import { cn } from "@/lib/utils"

type EtatBot = {
  actif: boolean
  connecte: boolean
  derniere_erreur: string | null
  nom: string | null
  id: string | null
  source: "site" | "env" | null
  membres: boolean
  lien_invitation: string | null
  verif_acces_secondes: number
  verif_acces_etalement: number
}

export function BotDiscord() {
  const [e, setE] = useState<EtatBot | null>(null)
  const [jeton, setJeton] = useState("")
  const [envoi, setEnvoi] = useState(false)
  const [secondes, setSecondes] = useState<number | null>(null)
  const [etalement, setEtalement] = useState<number | null>(null)

  const charger = useCallback(() => {
    api<EtatBot>("/administration/bot-discord").then(setE).catch((x) => toast.error(x.message))
  }, [])
  useEffect(() => {
    charger()
    const id = setInterval(() => document.visibilityState === "visible" && charger(), 5000) // l'état change tout seul
    return () => clearInterval(id)
  }, [charger])

  async function regler(corps: { jeton?: string; membres?: boolean }, message: string) {
    setEnvoi(true)
    try {
      setE(await api<EtatBot>("/administration/bot-discord", { methode: "PUT", corps }))
      setJeton("")
      toast.success(message)
    } catch (x) {
      toast.error((x as Error).message)
    } finally {
      setEnvoi(false)
    }
  }

  async function retirer() {
    try {
      setE(await api<EtatBot>("/administration/bot-discord", { methode: "DELETE" }))
      toast.success("Bot retiré")
    } catch (x) {
      toast.error((x as Error).message)
    }
  }

  async function reglerDelai() {
    if (!e) return
    const s = secondes ?? e.verif_acces_secondes
    const r = etalement ?? e.verif_acces_etalement
    try {
      setE(await api<EtatBot>("/administration/verif-acces", { methode: "PUT", corps: { secondes: s, etalement: Math.min(r, s) } }))
      setSecondes(null)
      setEtalement(null)
      toast.success(`Accès vérifié au plus toutes les ${s} s, réparti sur ${Math.min(r, s)} s`)
    } catch (x) {
      toast.error((x as Error).message)
    }
  }

  if (!e) return <Skeleton className="h-64" />

  const statut = !e.actif
    ? { texte: "Pas de bot", classe: "bg-muted text-muted-foreground" }
    : e.connecte
      ? { texte: "Connecté", classe: "bg-emerald-500/15 text-emerald-300" }
      : e.derniere_erreur
        ? { texte: "Erreur", classe: "bg-red-500/15 text-red-300" }
        : { texte: "Connexion…", classe: "bg-sky-500/15 text-sky-300" }

  return (
    <div className="grid max-w-3xl gap-4">
      <section className="panneau p-4">
        <div className="font-medium">Vérification des accès</div>
        <p className="mt-1 text-sm text-muted-foreground">
          Le site redemande à Discord les serveurs de chaque personne connectée. Plus court = un banni sort plus vite, mais plus de
          requêtes à Discord (2 par personne connectée à chaque fois).
        </p>
        <div className="mt-3 flex flex-wrap items-center gap-2 text-sm">
          Toutes les
          <ChampNombre
            valeur={secondes ?? e.verif_acces_secondes}
            min={10}
            max={3600}
            onChange={setSecondes}
            aria-label="Secondes entre deux vérifications"
          />
          secondes au plus, réparti sur
          <ChampNombre
            valeur={etalement ?? e.verif_acces_etalement}
            min={0}
            max={secondes ?? e.verif_acces_secondes}
            onChange={setEtalement}
            aria-label="Secondes de répartition des vérifications"
          />
          secondes
          <Button
            size="sm"
            disabled={
              (secondes == null || secondes === e.verif_acces_secondes) && (etalement == null || etalement === e.verif_acces_etalement)
            }
            onClick={reglerDelai}
          >
            Enregistrer
          </Button>
        </div>
        <p className="mt-2 text-xs text-muted-foreground">
          Délai de 10 à 3600 s (600 = 10 min par défaut). Répartition : chaque personne est revérifiée à un moment tiré au hasard
          dans cette fenêtre, pour ne pas tout demander à Discord en même temps (120 s par défaut).
        </p>
      </section>
      <section className="panneau p-4">
        <div className="flex flex-wrap items-center gap-2">
          <Bot className="size-5 text-muted-foreground" />
          <span className="font-medium">{e.nom ? `Bot ${e.nom}` : "Bot Discord"}</span>
          <span className={cn("rounded-md px-2 py-0.5 text-xs", statut.classe)}>{statut.texte}</span>
          {e.source === "env" && <span className="text-xs text-muted-foreground">(jeton du fichier .env)</span>}
        </div>
        <p className="mt-2 text-sm text-muted-foreground">
          Sans bot, un banni perd l'accès au plus {e.verif_acces_secondes} s après (vérification ci-dessus). Avec le bot, c'est immédiat. Le
          bot ne lit aucun message et n'écrit rien.
        </p>
        {e.derniere_erreur && <p className="mt-2 text-sm text-red-400">{e.derniere_erreur}</p>}

        <div className="mt-4 flex flex-col gap-2">
          <label className="text-sm font-medium" htmlFor="jeton-bot">
            {e.source === "site" ? "Remplacer le jeton" : "Jeton du bot"}
          </label>
          <div className="flex gap-2">
            <Input
              id="jeton-bot"
              type="password"
              autoComplete="off"
              placeholder={e.source === "site" ? "•••••••• (enregistré)" : "Colle le token du bot"}
              value={jeton}
              onChange={(x) => setJeton(x.target.value)}
            />
            <Button disabled={!jeton.trim() || envoi} onClick={() => regler({ jeton: jeton.trim() }, "Jeton enregistré, bot lancé")}>
              Enregistrer
            </Button>
          </div>
          <span className="text-xs text-muted-foreground">
            Discord Developer Portal › ton application › Bot › Reset Token. Gardé chiffré, jamais réaffiché.
          </span>
        </div>

        {e.actif && (
          <div className="mt-4 flex flex-col gap-3 border-t pt-4">
            <label className={cn("flex items-center gap-2 text-sm", e.source !== "site" && "hidden")}>
              <Interrupteur
                actif={e.membres}
                onChange={(v) => regler({ membres: v }, v ? "Départs et expulsions suivis" : "Seulement les bannissements")}
                label="Départs et expulsions"
              />
              Couper aussi l'accès à ceux qui partent ou sont expulsés
            </label>
            {e.source === "site" && (
              <span className="-mt-2 text-xs text-muted-foreground">Demande « Server Members Intent » activé dans le portail (onglet Bot).</span>
            )}
            <div className="flex flex-wrap gap-2">
              {e.lien_invitation && (
                <Button variant="outline" asChild>
                  <a href={e.lien_invitation} target="_blank" rel="noreferrer">
                    <ExternalLink /> Inviter le bot sur un serveur
                  </a>
                </Button>
              )}
              {e.source === "site" && (
                <Button variant="outline" onClick={retirer}>
                  <Trash2 /> Retirer le bot
                </Button>
              )}
            </div>
            <span className="text-xs text-muted-foreground">À inviter sur chaque serveur partenaire, sans permission.</span>
          </div>
        )}
      </section>
    </div>
  )
}
