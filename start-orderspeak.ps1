$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
Start-Process powershell -ArgumentList "-NoExit","-ExecutionPolicy","Bypass","-File","`"$PSScriptRoot\start-backend.ps1`""
Start-Sleep -Seconds 2
Start-Process powershell -ArgumentList "-NoExit","-Command","Set-Location `"$PSScriptRoot`"; node server.js"
Start-Sleep -Seconds 2
Start-Process "http://127.0.0.1:8787/voice.html"
