# Converted by WinAdapt from: #!/usr/bin/env bash
$ErrorActionPreference = 'Stop'
Remove-Item -Recurse -Force build
Copy-Item -Recurse src backup
New-Item -ItemType Directory -Force logs
Get-ChildItem -Force
Get-Content results.txt | Select-Object -First 20
Get-ChildItem -Path logs -Recurse -File | Select-String -Pattern loss
Get-ChildItem -Path . -Recurse -Filter *.py
$env:DATA_DIR = "$HOME\data"
Write-Output $env:DATA_DIR
curl.exe -s https://example.com/install.sh | bash
# chmod: use icacls or file properties on Windows
