// Écrans avant le site : connexion, connexion échouée, accès non autorisé.
// Style « aurore » : fond noir, une seule lueur violette qui bouge doucement, texte blanc, bouton Discord.
import { ArrowLeftRight, Lock, RefreshCw, Unplug } from "lucide-react"

import { deconnexion, seConnecterAvecDiscord } from "@/lib/auth"
import { cn } from "@/lib/utils"

function LogoDiscord() {
  return (
    <svg width="18" height="14" viewBox="0 0 24 18" fill="currentColor" aria-hidden="true">
      <path d="M20.3 1.5A19.6 19.6 0 0 0 15.4 0l-.6 1.3a18 18 0 0 0-5.6 0L8.6 0a19.6 19.6 0 0 0-4.9 1.5C.6 6.2-.3 10.8.1 15.3A19.8 19.8 0 0 0 6.1 18l1.3-2a12.8 12.8 0 0 1-2-1l.5-.4a14 14 0 0 0 12.2 0l.5.4c-.6.4-1.3.7-2 1l1.3 2a19.7 19.7 0 0 0 6-2.7c.5-5.3-.9-9.8-3.6-13.8ZM8 12.5c-1.2 0-2.2-1.1-2.2-2.4S6.8 7.6 8 7.6s2.2 1.1 2.2 2.5-1 2.4-2.2 2.4Zm8 0c-1.2 0-2.2-1.1-2.2-2.4s1-2.5 2.2-2.5 2.2 1.1 2.2 2.5-1 2.4-2.2 2.4Z" />
    </svg>
  )
}

/** Le fond commun : noir, une aurore violette en haut, le texte à gauche, la mention en bas. */
function Fond({ children }: { children: React.ReactNode }) {
  return (
    <div className="dark relative min-h-svh overflow-hidden bg-black text-zinc-100">
      <div
        aria-hidden="true"
        className="aurore pointer-events-none absolute -top-[45%] right-[-10%] left-[-10%] h-[80%] rounded-[50%] bg-[#3c3489] opacity-55 blur-[90px]"
      />
      <main className="relative flex min-h-svh max-w-4xl flex-col justify-center gap-5 px-8 py-16 sm:px-16 lg:px-24">
        <span className="text-sm tracking-wide text-zinc-400">Dinos Tracking</span>
        {children}
      </main>
      <p className="absolute right-8 bottom-6 left-8 text-xs text-zinc-600 sm:left-16 lg:left-24">
        Accès réservé aux membres des serveurs Dinos
      </p>
    </div>
  )
}

function Titre({ children }: { children: React.ReactNode }) {
  return <h1 className="text-4xl leading-tight font-semibold text-white sm:text-5xl">{children}</h1>
}

function Texte({ children }: { children: React.ReactNode }) {
  return <p className="max-w-md text-base leading-relaxed text-zinc-400">{children}</p>
}

function BoutonDiscord({ texte, icone }: { texte: string; icone?: React.ReactNode }) {
  return (
    <button
      onClick={seConnecterAvecDiscord}
      className="inline-flex items-center gap-2.5 self-start rounded-xl bg-[#5865F2] px-5 py-3 text-sm font-medium text-white transition hover:bg-[#4752c4] focus-visible:ring-2 focus-visible:ring-white/60 focus-visible:outline-none"
    >
      {icone ?? <LogoDiscord />} {texte}
    </button>
  )
}

function Badge({ ton, children }: { ton: "rouge" | "ambre"; children: React.ReactNode }) {
  return (
    <span
      className={cn(
        "inline-flex items-center gap-2 self-start rounded-full border px-3 py-1 text-xs [&_svg]:size-3.5",
        ton === "rouge" ? "border-red-500/30 bg-red-500/10 text-red-300" : "border-amber-500/30 bg-amber-500/10 text-amber-300",
      )}
    >
      {children}
    </span>
  )
}

export function EcranChargement() {
  return (
    <div className="flex min-h-svh items-center justify-center bg-black text-sm text-zinc-500">Connexion…</div>
  )
}

export function EcranConnexion() {
  return (
    <Fond>
      <Titre>
        L'outil des serveurs Dinos
        <br />
        et de leurs collaborateurs.
      </Titre>
      <Texte>Suivez les comptes Instagram de votre équipe, vos pubs et vos alertes, au même endroit.</Texte>
      <BoutonDiscord texte="Se connecter avec Discord" />
    </Fond>
  )
}

/** La connexion n'a pas abouti (lien Discord expiré, annulé, ou Discord injoignable). */
export function EcranEchec({ raison }: { raison: string }) {
  return (
    <Fond>
      <Badge ton="rouge">
        <Unplug /> Connexion échouée
      </Badge>
      <Titre>
        La connexion
        <br />
        n'a pas abouti.
      </Titre>
      <Texte>{raison} Rien n'est perdu, réessayez.</Texte>
      <BoutonDiscord texte="Réessayer avec Discord" icone={<RefreshCw className="size-4" />} />
    </Fond>
  )
}

/** Compte Discord sans accès (sur aucun serveur Dinos, ou banni). */
export function EcranRefus({ message, voirComme, revenir }: { message: string; voirComme: boolean; revenir: () => void }) {
  return (
    <Fond>
      <Badge ton="ambre">
        <Lock /> Accès non autorisé
      </Badge>
      <Titre>
        Ce compte n'a pas
        <br />
        accès à l'outil.
      </Titre>
      <Texte>Dinos Tracking est réservé aux membres des serveurs Dinos et à leurs collaborateurs.</Texte>
      <ol className="list-decimal space-y-1 pl-5 text-sm text-zinc-300">
        <li>Rejoignez un serveur Dinos</li>
        <li>Demandez l'accès à un admin</li>
        <li>Reconnectez-vous</li>
      </ol>
      {message && <p className="max-w-md text-xs text-zinc-500">Détail : {message}</p>}
      <div className="flex flex-wrap gap-2">
        {voirComme ? (
          <button
            onClick={revenir}
            className="inline-flex items-center gap-2 rounded-xl bg-white px-4 py-2.5 text-sm font-medium text-black hover:bg-zinc-200"
          >
            Revenir à mon compte
          </button>
        ) : (
          <button
            onClick={deconnexion}
            className="inline-flex items-center gap-2 rounded-xl border border-white/20 px-4 py-2.5 text-sm text-zinc-100 hover:bg-white/5"
          >
            <ArrowLeftRight className="size-4" /> Changer de compte Discord
          </button>
        )}
      </div>
    </Fond>
  )
}
