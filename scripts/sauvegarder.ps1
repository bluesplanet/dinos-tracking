# Sauvegarde de la base Dinos Tracking (Windows) :
#   powershell -ExecutionPolicy Bypass -File scripts\sauvegarder.ps1
# Écrit sauvegardes\dinos-tracking-AAAA-MM-JJ_HHMM.dump (format pg_restore). Garde les 14 dernières.
# IMPORTANT : sans backend\App\.env (TRACKING_CLE_CHIFFREMENT), les secrets de la sauvegarde sont illisibles :
# garde une copie du .env à part, en lieu sûr (jamais avec la sauvegarde sur un service public).
$ErrorActionPreference = "Stop"
$racine = Split-Path -Parent $PSScriptRoot
$env_ = Get-Content (Join-Path $racine "backend\App\.env") | Where-Object { $_ -match "^DATABASE_URL=" } | Select-Object -First 1
if (-not $env_) { throw "DATABASE_URL absent de backend\App\.env" }
$url = $env_.Substring("DATABASE_URL=".Length).Trim()
# Schéma PostgreSQL de Dinos Tracking (?options=-csearch_path%3Ddinos) : on ne sauvegarde que lui
$schema = if ($url -match "search_path%3D(\w+)") { $Matches[1] } else { "public" }
$url = $url -replace "\?.*$", ""
$dossier = Join-Path $racine "sauvegardes"
New-Item -ItemType Directory -Force $dossier | Out-Null
$fichier = Join-Path $dossier ("dinos-tracking-" + (Get-Date -Format "yyyy-MM-dd_HHmm") + ".dump")
pg_dump --format=custom --schema="$schema" --file="$fichier" "$url"
if ($LASTEXITCODE -ne 0) { throw "pg_dump a échoué (est-il dans le PATH ? dossier bin de PostgreSQL)" }
Get-ChildItem $dossier -Filter "dinos-tracking-*.dump" | Sort-Object Name -Descending | Select-Object -Skip 14 | Remove-Item
Write-Host "Sauvegarde : $fichier"
# Restaurer : pg_restore --clean --if-exists --dbname="<DATABASE_URL sans ?options>" "<fichier.dump>"
