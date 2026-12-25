# Start the Next.js Frontend on 127.0.0.1:3000
$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
$FrontendDir = Join-Path $RepoRoot "frontend"

Set-Location $FrontendDir
npm run dev
