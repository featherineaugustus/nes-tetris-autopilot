param(
    [switch]$Clean,
    [switch]$Console
)

$ErrorActionPreference = "Stop"
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$python = Join-Path $repoRoot ".venv\Scripts\python.exe"
$distDir = Join-Path $repoRoot "dist"

if (-not (Test-Path -LiteralPath $python)) {
    throw "Project Python was not found at $python. Create .venv and install the package first."
}

if ($Clean) {
    foreach ($path in @((Join-Path $repoRoot "build"), $distDir)) {
        if (Test-Path -LiteralPath $path) {
            $resolved = (Resolve-Path -LiteralPath $path).Path
            if (-not $resolved.StartsWith($repoRoot, [System.StringComparison]::OrdinalIgnoreCase)) {
                throw "Refusing to remove a path outside the repository: $resolved"
            }
            Remove-Item -LiteralPath $resolved -Recurse -Force
        }
    }
}

# Native tools log progress to stderr, which Windows PowerShell 5.1 treats as fatal under
# "Stop". Their exit codes are checked explicitly below.
$ErrorActionPreference = "Continue"
& $python -m pip install --disable-pip-version-check "pyinstaller>=6.10"
if ($LASTEXITCODE -ne 0) { throw "PyInstaller installation failed." }

$exampleData = (Join-Path $repoRoot "config.example.yaml") + ";."
$exeName = if ($Console) { "NesTetrisAutopilot-Console" } else { "NesTetrisAutopilot" }
$entryPoint = if ($Console) { "run_autopilot.py" } else { "run_dashboard.py" }
$windowMode = if ($Console) { "--console" } else { "--windowed" }
& $python -m PyInstaller --noconfirm --clean --onefile $windowMode `
    --name $exeName `
    --paths $repoRoot `
    --add-data $exampleData `
    (Join-Path $repoRoot $entryPoint)
if ($LASTEXITCODE -ne 0) { throw "PyInstaller build failed." }
$ErrorActionPreference = "Stop"

$assetSource = Join-Path $repoRoot "assets"
$assetTarget = Join-Path $distDir "assets"
New-Item -ItemType Directory -Path $assetTarget -Force | Out-Null
Get-ChildItem -LiteralPath $assetSource -Force | ForEach-Object {
    Copy-Item -LiteralPath $_.FullName -Destination $assetTarget -Recurse -Force
}

$localConfig = Join-Path $repoRoot "config.yaml"
$targetConfig = Join-Path $distDir "config.yaml"
if ((Test-Path -LiteralPath $localConfig) -and -not (Test-Path -LiteralPath $targetConfig)) {
    Copy-Item -LiteralPath $localConfig -Destination $targetConfig -Force
} elseif (-not (Test-Path -LiteralPath $targetConfig)) {
    Copy-Item -LiteralPath (Join-Path $repoRoot "config.example.yaml") -Destination $targetConfig -Force
}

Write-Host "Built: $(Join-Path $distDir "$exeName.exe")"
Write-Host "Keep config.yaml and the assets folder beside the EXE. Double-click the EXE to run."
