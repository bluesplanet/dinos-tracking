# Lance Dinos Tracking (site + API REST + relevés) sur Windows :
#   powershell -ExecutionPolicy Bypass -File scripts\lancer.ps1 [-Port 8020] [-Public]
# -Public : écoute sur toutes les adresses (à faire seulement derrière un proxy HTTPS).
param([int]$Port = 8020, [switch]$Public)
$racine = Split-Path -Parent $PSScriptRoot
$py = Join-Path $racine ".venv\Scripts\python.exe"
$hote = if ($Public) { "0.0.0.0" } else { "127.0.0.1" }

# Chrome cachés d'un lancement précédent (connexion des relecteurs) : on les ferme
Get-CimInstance Win32_Process -Filter "Name='chrome.exe'" |
    Where-Object { $_.CommandLine -like "*navigateur_profils*" } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }

Set-Location (Join-Path $racine "backend\App")
Write-Host "Dinos Tracking sur http://${hote}:$Port  (API : /dinos-tracking-v1/docs)  Ctrl+C pour arrêter"
& $py -X utf8 -m uvicorn main:app --host $hote --port $Port --proxy-headers
