// Temps réel : une seule connexion WebSocket par onglet. Le serveur envoie des signaux
// (« releve », « notifications », « relecteurs », « proxys », « logs », « controle ») et chaque
// page recharge ce qui la concerne. Reconnexion automatique si la connexion tombe.
import { useEffect, useRef, useState } from "react"

import { jetonActuel, voirComme } from "./api"
import { BASE_API } from "./auth"

type Ecouteur = (types: string[]) => void

const ecouteurs = new Set<Ecouteur>()
const etats = new Set<(connecte: boolean) => void>()
let ws: WebSocket | null = null
let connecte = false
let attente = 1000
let ping: ReturnType<typeof setInterval> | null = null

function changerEtat(v: boolean) {
  connecte = v
  for (const f of etats) f(v)
}

function ouvrir() {
  const jeton = jetonActuel()
  if (!jeton || ws) return
  const protocole = location.protocol === "https:" ? "wss:" : "ws:"
  ws = new WebSocket(`${protocole}//${location.host}${BASE_API}/ws`)
  ws.onopen = () => {
    // Le jeton part dans le 1er message (jamais dans l'adresse)
    ws?.send(JSON.stringify({ jeton, voir_comme: voirComme() }))
    attente = 1000
    changerEtat(true)
    ping = setInterval(() => ws?.readyState === WebSocket.OPEN && ws.send("ping"), 25000)
  }
  ws.onmessage = (e) => {
    try {
      const types: string[] = JSON.parse(e.data).types ?? []
      for (const f of ecouteurs) f(types)
    } catch {
      /* message inconnu : ignoré */
    }
  }
  ws.onclose = () => {
    ws = null
    if (ping) clearInterval(ping)
    changerEtat(false)
    // Reconnexion de plus en plus espacée (1 s, 2 s, 4 s... max 30 s)
    setTimeout(ouvrir, attente)
    attente = Math.min(attente * 2, 30000)
  }
}

/** Démarre la connexion (une fois connecté au site). */
export function demarrerTempsReel() {
  ouvrir()
}

/** Appelle `rafraichir` quand le serveur signale un de ces types (et à la reconnexion). */
export function useTempsReel(types: string[], rafraichir: () => void, auPlusToutesLes = 0) {
  const ref = useRef(rafraichir)
  ref.current = rafraichir
  const cle = types.join(",")
  useEffect(() => {
    const liste = cle.split(",")
    // auPlusToutesLes (ms) : pages lourdes, un seul rechargement par période même si les signaux pleuvent
    let dernier = 0
    let attente: ReturnType<typeof setTimeout> | null = null
    const lancer = () => {
      dernier = Date.now()
      attente = null
      ref.current()
    }
    const f: Ecouteur = (recus) => {
      if (!(recus.includes("bonjour") || recus.some((t) => liste.includes(t)))) return
      if (!auPlusToutesLes) return ref.current()
      if (attente) return
      const reste = dernier + auPlusToutesLes - Date.now()
      if (reste <= 0) lancer()
      else attente = setTimeout(lancer, reste)
    }
    ecouteurs.add(f)
    return () => {
      ecouteurs.delete(f)
      if (attente) clearTimeout(attente)
    }
  }, [cle, auPlusToutesLes])
}

/** Vrai si la connexion temps réel est ouverte (sinon les pages rafraîchissent d'elles-mêmes, plus lentement). */
export function useConnecte() {
  const [v, setV] = useState(connecte)
  useEffect(() => {
    etats.add(setV)
    return () => {
      etats.delete(setV)
    }
  }, [])
  return v
}
