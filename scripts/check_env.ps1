# =====================================================================
# scripts/check_env.ps1 - Etape 1 : verification de l'environnement
# Lancer depuis la racine du depot :  .\scripts\check_env.ps1
# Ce script ne modifie aucun fichier : il lit et affiche seulement.
# =====================================================================

$racine = Split-Path -Parent $PSScriptRoot
$script:echecs = 0

function Write-Result {
    param([bool]$Ok, [string]$Nom, [string]$Detail)
    if ($Ok) {
        Write-Host ("[OK]     {0,-22} {1}" -f $Nom, $Detail) -ForegroundColor Green
    } else {
        Write-Host ("[ERREUR] {0,-22} {1}" -f $Nom, $Detail) -ForegroundColor Red
        $script:echecs++
    }
}

function Test-ToolVersion {
    param([string]$Nom, [string]$Exe, [string[]]$Arguments, [string]$Motif, [string]$Minimum)
    $sortie = ""
    try {
        $sortie = (& $Exe @Arguments 2>&1 | Out-String)
    } catch {
        $sortie = ""
    }
    if ($sortie -match $Motif) {
        $version = [version]$Matches[1]
        Write-Result ($version -ge [version]$Minimum) $Nom ("{0} (minimum {1})" -f $version, $Minimum)
    } else {
        Write-Result $false $Nom "introuvable ou ne repond pas"
    }
}

Write-Host ""
Write-Host "=== Verification de l'environnement - Etape 1 ===" -ForegroundColor Cyan

# 1) Outils installes
Test-ToolVersion "Git"             "git"    @("--version")          'git version (\d+\.\d+\.\d+)' "2.30.0"
Test-ToolVersion "Python (py)"     "py"     @("-3", "--version")    'Python (\d+\.\d+\.\d+)'      "3.11.0"
Test-ToolVersion "Node.js"         "node"   @("--version")          'v(\d+\.\d+\.\d+)'            "20.9.0"
Test-ToolVersion "npm"             "npm"    @("--version")          '(\d+\.\d+\.\d+)'             "10.0.0"
Test-ToolVersion "Docker (client)" "docker" @("--version")          'version (\d+\.\d+\.\d+)'     "24.0.0"
Test-ToolVersion "Docker Compose"  "docker" @("compose", "version") 'v?(\d+\.\d+\.\d+)'           "2.20.0"

# 2) Le moteur Docker est-il demarre ?
$serveur = ""
try { $serveur = (& docker info --format '{{.ServerVersion}}' 2>&1 | Out-String) } catch { $serveur = "" }
if ($serveur -match '(?m)^\s*(\d+\.\d+\.\d+)\s*$') {
    Write-Result $true "Docker (moteur)" ("demarre, version {0}" -f $Matches[1])
} else {
    Write-Result $false "Docker (moteur)" "arrete : lance Docker Desktop et attends 'Engine running'"
}

# 3) Environnement Python du projet
$venvPython = Join-Path $racine ".venv\Scripts\python.exe"
if (Test-Path $venvPython) {
    Test-ToolVersion "Python du .venv" $venvPython @("--version") 'Python (\d+\.\d+\.\d+)' "3.11.0"
} else {
    Write-Result $false "Python du .venv" "absent : lance  py -3.12 -m venv .venv"
}

# 4) Donnees presentes (lecture seule)
$nbOlist = @(Get-ChildItem -Path (Join-Path $racine "data\raw\olist") -Filter "*.csv.gz" -ErrorAction SilentlyContinue).Count
Write-Result ($nbOlist -ge 7) "Donnees Olist" ("{0} fichier(s) .csv.gz (7 minimum)" -f $nbOlist)
$nbTwitter = @(Get-ChildItem -Path (Join-Path $racine "data\processed\twitter") -Filter "*.jsonl.gz" -ErrorAction SilentlyContinue).Count
Write-Result ($nbTwitter -ge 1) "Donnees Twitter" ("{0} fichier(s) .jsonl.gz" -f $nbTwitter)

# 5) Identite Git
$nomGit = git config --global user.name
Write-Result (-not [string]::IsNullOrWhiteSpace($nomGit)) "Git user.name" "$nomGit"
$mailGit = git config --global user.email
Write-Result (-not [string]::IsNullOrWhiteSpace($mailGit)) "Git user.email" "$mailGit"

# 6) .gitignore : secrets et dossiers lourds bien ignores
$doiventEtreIgnores = @(".env", ".env.local", "kaggle.json", ".venv/Scripts/python.exe",
                        "backend/__pycache__/x.pyc", "frontend/node_modules/x.js", "frontend/.next/x.js")
$problemes = @()
foreach ($chemin in $doiventEtreIgnores) {
    git -C $racine check-ignore -q $chemin
    if ($LASTEXITCODE -ne 0) { $problemes += $chemin }
}
git -C $racine check-ignore -q ".env.example"
if ($LASTEXITCODE -eq 0) { $problemes += ".env.example (doit rester versionne)" }
if ($problemes.Count -eq 0) {
    Write-Result $true ".gitignore" "secrets et dossiers lourds bien ignores"
} else {
    Write-Result $false ".gitignore" ("a corriger : " + ($problemes -join ", "))
}

$branche = git -C $racine rev-parse --abbrev-ref HEAD
Write-Host ("Branche actuelle : {0}" -f $branche) -ForegroundColor Cyan

Write-Host ""
if ($script:echecs -eq 0) {
    Write-Host "TOUT EST OK : l'etape 1 est terminee." -ForegroundColor Green
    exit 0
} else {
    Write-Host ("{0} point(s) a corriger. Colle toute cette sortie dans le chat." -f $script:echecs) -ForegroundColor Red
    exit 1
}
