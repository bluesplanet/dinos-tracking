# Met Dinos Tracking sur l'adresse ngrok https://seizing-ascent-ambition.ngrok-free.dev
# Le compte ngrok n'a qu'une adresse : elle passe d'un site à l'autre (Dinos Publisher / Dinos Tracking).
# Usage : powershell -ExecutionPolicy Bypass -File scripts\mettre-en-ligne.ps1   (le site doit déjà tourner sur le port 8020)
param([int]$Port = 8020)
Get-Process ngrok -ErrorAction SilentlyContinue | Stop-Process -Force
Start-Sleep -Seconds 1
Start-Process ngrok -ArgumentList "http $Port" -WindowStyle Minimized
Write-Host "Dinos Tracking en ligne : https://seizing-ascent-ambition.ngrok-free.dev (port $Port)"
