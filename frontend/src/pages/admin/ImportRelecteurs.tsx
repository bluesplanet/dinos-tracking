// Administration > Comptes : importer plusieurs comptes relecteurs d'un coup depuis un .txt.
// Format : une ligne par compte, « nom:motdepasse » ou « nom:motdepasse:cléDeux-Facteurs ».
import { useRef, useState } from "react"
import { FileUp } from "lucide-react"
import { toast } from "sonner"

import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { api } from "@/lib/api"

type Resultat = { ajoutes: string[]; deja: string[]; erreurs: { ligne?: number; compte?: string; erreur: string }[] }

/** Juste les noms, pour l'aperçu (les mots de passe ne s'affichent jamais). */
const noms = (texte: string) =>
  texte
    .split(/\r?\n/)
    .map((l) => l.trim())
    .filter((l) => l && !l.startsWith("#") && l.includes(":"))
    .map((l) => l.split(":")[0].trim().replace(/^@/, "").toLowerCase())
    .filter((n, i, t) => n && t.indexOf(n) === i)

export function ImportRelecteurs({ apres }: { apres: () => void }) {
  const [ouvert, setOuvert] = useState(false)
  const [texte, setTexte] = useState("")
  const [fichier, setFichier] = useState("")
  const [resultat, setResultat] = useState<Resultat | null>(null)
  const [envoi, setEnvoi] = useState(false)
  const champ = useRef<HTMLInputElement>(null)
  const liste = noms(texte)

  function fermer() {
    setOuvert(false)
    setTexte("")
    setFichier("")
    setResultat(null)
  }

  return (
    <>
      <Button size="sm" variant="outline" onClick={() => setOuvert(true)}>
        <FileUp /> Importer (.txt)
      </Button>
      <Dialog open={ouvert} onOpenChange={(o) => !o && fermer()}>
        <DialogContent className="sm:max-w-lg" overlayClassName="bg-black/50 backdrop-blur-sm">
          <DialogHeader>
            <DialogTitle>Importer des comptes relecteurs</DialogTitle>
            <DialogDescription>Ils se connectent ensuite tout seuls, chacun sur un proxy choisi automatiquement.</DialogDescription>
          </DialogHeader>

          {resultat ? (
            <div className="flex flex-col gap-2 text-sm">
              <span className="text-emerald-400">{resultat.ajoutes.length} compte(s) ajouté(s)</span>
              {resultat.deja.length > 0 && <span className="text-muted-foreground">{resultat.deja.length} déjà là : {resultat.deja.map((n) => "@" + n).join(", ")}</span>}
              {resultat.erreurs.length > 0 && (
                <div className="max-h-32 overflow-y-auto rounded-md bg-muted/40 p-2 text-xs text-red-300">
                  {resultat.erreurs.map((e, i) => (
                    <div key={i}>
                      {e.ligne ? `Ligne ${e.ligne}` : `@${e.compte}`} : {e.erreur}
                    </div>
                  ))}
                </div>
              )}
              <DialogFooter>
                <Button onClick={fermer}>Fermer</Button>
              </DialogFooter>
            </div>
          ) : (
            <div className="flex flex-col gap-3">
              <div className="rounded-lg border bg-muted/30 p-3 text-xs">
                <div className="mb-1 font-medium text-foreground">Format : une ligne par compte</div>
                <pre className="font-mono text-muted-foreground">{`nom:motdepasse
nom:motdepasse:CLEDEUXFACTEURS
# une ligne en # est ignorée`}</pre>
                <div className="mt-1 text-muted-foreground">
                  La clé 2FA (facultative) est celle de l'application d'authentification. Les mots de passe sont chiffrés et ne s'affichent jamais.
                </div>
              </div>
              <input
                ref={champ}
                type="file"
                accept=".txt,text/plain"
                className="hidden"
                onChange={async (e) => {
                  const f = e.target.files?.[0]
                  if (!f) return
                  if (f.size > 100_000) return toast.error("Fichier trop gros (100 Ko au plus)")
                  setFichier(f.name)
                  setTexte(await f.text())
                  e.target.value = ""
                }}
              />
              <Button variant="outline" onClick={() => champ.current?.click()}>
                <FileUp /> {fichier ? `Changer de fichier (${fichier})` : "Choisir le fichier .txt"}
              </Button>
              {texte && (
                <span className="text-xs text-muted-foreground">
                  {liste.length
                    ? `${liste.length} compte(s) : ${liste.slice(0, 8).map((n) => "@" + n).join(", ")}${liste.length > 8 ? "…" : ""}`
                    : "Aucune ligne au bon format dans ce fichier."}
                </span>
              )}
              <DialogFooter>
                <Button variant="outline" onClick={fermer}>Annuler</Button>
                <Button
                  disabled={!liste.length || envoi}
                  onClick={async () => {
                    setEnvoi(true)
                    try {
                      setResultat(await api<Resultat>("/administration/relecteurs/import", { methode: "POST", corps: { texte } }))
                      setTexte("")
                      apres()
                    } catch (e) {
                      toast.error((e as Error).message)
                    } finally {
                      setEnvoi(false)
                    }
                  }}
                >
                  Importer {liste.length || ""} compte(s)
                </Button>
              </DialogFooter>
            </div>
          )}
        </DialogContent>
      </Dialog>
    </>
  )
}
