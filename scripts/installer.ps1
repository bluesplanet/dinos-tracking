# Installe Dinos Tracking sur Windows (à lancer depuis le dossier du projet) :
#   powershell -ExecutionPolicy Bypass -File scripts\installer.ps1
# Prérequis : Python 3.12, Node.js 22+, PostgreSQL (base « tracking » créée), Google Chrome ou Edge.
$ErrorActionPreference = "Stop"
$racine = Split-Path -Parent $PSScriptRoot
Set-Location $racine

Write-Host "1/5 Environnement Python (.venv)"
if (-not (Test-Path ".venv")) { python -m venv .venv }
$py = Join-Path $racine ".venv\Scripts\python.exe"
& $py -m pip install --upgrade pip
& $py -m pip install -r backend\requirements.txt

Write-Host "2/5 Navigateur pour la connexion des relecteurs (si Chrome / Edge absents)"
& $py -m playwright install chromium

Write-Host "3/5 Fichiers de réglages"
if (-not (Test-Path "backend\App\.env")) {
    Copy-Item "backend\App\.env.example" "backend\App\.env"
    Write-Host "   -> backend\App\.env créé : remplis-le (base, Discord) puis relance ce script." -ForegroundColor Yellow
}
if (-not (Test-Path "frontend\.env")) {
    Copy-Item "frontend\.env.example" "frontend\.env"
    Write-Host "   -> frontend\.env créé : mets l'Application ID Discord puis relance ce script." -ForegroundColor Yellow
}

Write-Host "4/5 Interface (npm ci + build)"
Set-Location frontend
npm ci
$env:VITE_CONFIG_NATIVE_IGNORE_WARNING = "true"
npm run build
Set-Location $racine

Write-Host "5/5 Vérification de la base"
Set-Location backend\App
& $py -X utf8 -c "import database; database.connexion_db().__enter__(); print('Base OK : tables prêtes')"
Set-Location $racine

Write-Host "Installation terminée. Lancer le site : powershell -File scripts\lancer.ps1" -ForegroundColor Green
