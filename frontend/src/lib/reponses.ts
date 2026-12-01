// Réponses de l'API dans le bon ordre : quand on change vite de compte, de serveur ou de période,
// une ancienne requête plus lente ne doit pas écraser l'affichage de la nouvelle.
import { useCallback, useRef } from "react"

/** `garder(promesse)` : ne se résout que si c'est la dernière requête lancée par ce composant. */
export function useDerniereReponse() {
  const numero = useRef(0)
  return useCallback(<T,>(promesse: Promise<T>): Promise<T> => {
    const id = ++numero.current
    const jamais = new Promise<T>(() => {})
    return promesse.then(
      (v) => (id === numero.current ? v : jamais),
      (e) => (id === numero.current ? Promise.reject(e) : jamais),
    )
  }, [])
}
