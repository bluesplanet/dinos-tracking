// Importer une liste de comptes depuis un fichier .txt (un compte par ligne) : ajoutés tout seuls,
// en arrière-plan ; l'avancement est dans le panneau de droite (PanneauImport).
import { useRef, useState } from "react"
import { FileText, Upload } from "lucide-react"
import { toast } from "sonner"

import { Interrupteur } from "@/components/Interrupteur"
import { type EtatImport, ouvrirPanneauImport } from "@/components/PanneauImport"
import { Button } from "@/components/ui/button"
import { api } from "@/lib/api"

/** Même lecture que le serveur, pour l'aperçu. */
function lire(texte: string): string[] {
  const noms: string[] = []
  for (const ligne of texte.split(/\r?\n/)) {
    const l = ligne.trim()
    if (!l || l.startsWith("#")) continue
    for (const morceau of l.split(/[,;\s]+/)) {
      const m = morceau.match(/instagram\.com\/([A-Za-z0-9._]+)/)
      const nom = (m ? m[1] : morceau).trim().replace(/^@+/, "").replace(/^\/+|\/+$/g, "").toLowerCase()
      if (/^[a-z0-9._]{1,30}$/.test(nom) && !noms.includes(nom) && !["p", "reel", "stories"].includes(nom)) noms.push(nom)
    }
  }
  return noms
}

export function ImportListe({ serveurId, proprietaireId, apres }: { serveurId: number | undefined; proprietaireId: number; apres: () => void }) {
  const [texte, setTexte] = useState<string | null>(null)
  const [fichier, setFichier] = useState("")
  const [relever, setRelever] = useState(true)
  const champ = useRef<HTMLInputElement>(null)
  const noms = texte ? lire(texte) : []

  async function lancer() {
    try {
      await api<EtatImport>("/suivis/import", { methode: "POST", corps: { texte, serveur_id: serveurId, proprietaire_id: proprietaireId, relever } })
      setTexte(null)
      setFichier("")
      ouvrirPanneauImport()
      apres()
    } catch (e) {
      toast.error((e as Error).message)
    }
  }

  return (
    <div className="flex flex-col gap-2">
      <input
        ref={champ}
        type="file"
        accept=".txt,.csv,text/plain"
        className="hidden"
        onChange={async (e) => {
          const f = e.target.files?.[0]
          if (!f) return
          if (f.size > 200_000) return toast.error("Fichier trop gros (200 Ko au plus)")
          setFichier(f.name)
          setTexte(await f.text())
          e.target.value = ""
        }}
      />
      {texte === null ? (
        <Button type="button" variant="outline" onClick={() => champ.current?.click()}>
          <Upload /> Importer une liste (.txt)
        </Button>
      ) : (
        <div className="flex flex-col gap-2 rounded-lg border p-3 text-sm">
          <div className="flex items-center gap-2">
            <FileText className="size-4 text-muted-foreground" />
            <span className="min-w-0 flex-1 truncate">{fichier}</span>
            <button type="button" className="text-xs text-sky-400 hover:underline" onClick={() => champ.current?.click()}>
              Changer
            </button>
          </div>
          <span className="text-xs text-muted-foreground">
            {noms.length ? `${noms.length} compte(s) trouvé(s) : ${noms.slice(0, 6).map((n) => "@" + n).join(", ")}${noms.length > 6 ? "…" : ""}` : "Aucun nom de compte trouvé dans ce fichier."}
          </span>
          <label className="flex items-center gap-2 text-xs">
            <Interrupteur actif={relever} onChange={setRelever} label="Relever à la fin" /> Lancer leur relevé à la fin
          </label>
          <Button type="button" disabled={!noms.length || !serveurId} onClick={lancer}>
            Importer {noms.length} compte(s)
          </Button>
        </div>
      )}
      <span className="text-xs text-muted-foreground">Un compte par ligne (nom, @nom ou lien Instagram). Les lignes en # sont ignorées.</span>
    </div>
  )
}
