// Connexion avec Discord (site web) : bouton « Se connecter avec Discord » -> retour avec ?code=.
// Le backend échange le code, lit la liste des serveurs Discord de la personne (pour savoir
// auxquels elle a accès) et crée son compte à la 1re connexion.

const CLIENT_ID = import.meta.env.VITE_DISCORD_CLIENT_ID as string
const CLE_JETON = "dinos-tracking-jeton"
const CLE_ETAT = "dinos-tracking-etat-oauth"

/** Les routes du site (l'API publique « Dinos Tracking V1 » est à part, sous /dinos-tracking-v1). */
export const BASE_API = "/api"

const CLE_PAGE = "dinos-tracking-page-apres-connexion"
// Toujours la racine du site : c'est l'adresse enregistrée chez Discord (OAuth2 > Redirects).
// La page demandée (/moniteur, /comptes/@nom...) est gardée à part et rouverte après la connexion.
const urlRetour = () => location.origin + "/"

async function echangerCode(code: string, redirect_uri: string): Promise<string> {
  const reponse = await fetch(`${BASE_API}/token`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ code, redirect_uri }),
  })
  const donnees = await reponse.json().catch(() => ({}))
  if (!reponse.ok) throw new Error(donnees.detail || "Connexion refusée")
  return donnees.access_token
}

/** Renvoie le jeton si on est connecté (ou si on revient de Discord), sinon null. */
export async function connexion(): Promise<string | null> {
  const params = new URLSearchParams(location.search)
  const erreur = params.get("error")
  if (erreur) {
    sessionStorage.removeItem(CLE_ETAT)
    history.replaceState(null, "", urlRetour())
    throw new Error(erreur === "access_denied" ? "Connexion annulée sur Discord" : `Discord a refusé la connexion (${erreur})`)
  }
  const code = params.get("code")
  if (code) {
    // Retour de la page d'autorisation Discord
    const etatAttendu = sessionStorage.getItem(CLE_ETAT)
    sessionStorage.removeItem(CLE_ETAT)
    const page = sessionStorage.getItem(CLE_PAGE)
    sessionStorage.removeItem(CLE_PAGE)
    history.replaceState(null, "", page && page.startsWith("/") && !page.startsWith("//") ? page : "/")
    if (!etatAttendu || params.get("state") !== etatAttendu) throw new Error("Connexion expirée, recommence")
    const jeton = await echangerCode(code, urlRetour())
    sessionStorage.setItem(CLE_JETON, jeton)
    return jeton
  }
  return sessionStorage.getItem(CLE_JETON)
}

/** Part sur Discord pour autoriser, puis revient ici avec ?code=. */
export function seConnecterAvecDiscord() {
  const etat = crypto.randomUUID()
  sessionStorage.setItem(CLE_ETAT, etat)
  sessionStorage.setItem(CLE_PAGE, location.pathname)
  const params = new URLSearchParams({
    client_id: CLIENT_ID,
    response_type: "code",
    redirect_uri: urlRetour(),
    scope: "identify guilds",
    state: etat,
    prompt: "none",
  })
  location.href = `https://discord.com/oauth2/authorize?${params}`
}

export function deconnexion() {
  sessionStorage.removeItem(CLE_JETON)
  location.reload()
}

export function oublierJeton() {
  sessionStorage.removeItem(CLE_JETON)
}
