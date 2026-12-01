// Filet de sécurité : une erreur d'affichage montre un message (et un bouton) au lieu d'une page blanche.
import { Component, type ReactNode } from "react"

export class FiletErreur extends Component<{ children: ReactNode }, { erreur: Error | null }> {
  state = { erreur: null as Error | null }

  static getDerivedStateFromError(erreur: Error) {
    return { erreur }
  }

  render() {
    if (!this.state.erreur) return this.props.children
    return (
      <div className="flex h-svh flex-col items-center justify-center gap-3 p-6 text-center">
        <p className="text-lg font-semibold">Un problème d'affichage est survenu</p>
        <p className="max-w-md text-sm text-muted-foreground">{this.state.erreur.message}</p>
        <button
          className="rounded-md border px-3 py-1.5 text-sm hover:bg-muted"
          onClick={() => {
            history.replaceState(null, "", "/")
            location.reload()
          }}
        >
          Revenir à l'accueil
        </button>
      </div>
    )
  }
}
