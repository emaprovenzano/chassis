# Install chassis (Windows): uv if it is missing, then chassis with its window (WebView2).
#
#   powershell -ExecutionPolicy ByPass -c "irm https://raw.githubusercontent.com/emaprovenzano/chassis/main/install.ps1 | iex"
#
# No administrator rights. Everything goes under your user profile.
$ErrorActionPreference = 'Stop'

$UvInstaller = 'https://astral.sh/uv/install.ps1'
$Package = 'chassis-ai[app]'

function Say($message) { Write-Host "install: $message" }
function Fail($message) {
    [Console]::Error.WriteLine("install: $message")
    exit 1
}

try {
    $uv = Get-Command uv -ErrorAction SilentlyContinue
    Say 'this will:'
    if ($uv) { Say "  1. use the uv you already have ($($uv.Source))" }
    else { Say "  1. install uv with its official installer ($UvInstaller)" }
    Say "  2. run: uv tool install --upgrade '$Package'"
    Say '  3. add chassis to the Start menu'

    if (-not $uv) {
        Invoke-RestMethod $UvInstaller | Invoke-Expression
        # The uv installer adds its folder to your PATH for new terminals; this one needs it now.
        $env:Path = "$env:USERPROFILE\.local\bin;$env:Path"
        if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
            Fail 'uv was installed but is not on the PATH: open a new terminal and run this again'
        }
    }

    uv tool install --upgrade $Package
    if ($LASTEXITCODE -ne 0) {
        Fail "uv could not install $Package (is it published yet? see the README for installing from source)"
    }

    $chassisCommand = Get-Command chassis -ErrorAction SilentlyContinue
    $onPath = $null -ne $chassisCommand
    $chassis = $null
    if ($chassisCommand) { $chassis = $chassisCommand.Source }
    if (-not $chassis) {
        $toolBin = & uv tool dir --bin
        $toolBinOk = ($LASTEXITCODE -eq 0)
        if ($toolBinOk -and $toolBin) { $chassis = Join-Path $toolBin 'chassis.exe' }
    }

    $launcherOk = $false
    if ($chassis -and (Test-Path -LiteralPath $chassis)) {
        try {
            & $chassis desktop install *> $null
            $launcherOk = ($LASTEXITCODE -eq 0)
        } catch {
            $launcherOk = $false
        }
    }
    if ($launcherOk) { Say 'added chassis to the Start menu' }
    else { Say 'could not add chassis to the Start menu; try later: chassis desktop install' }

    Say 'checking this computer:'
    $doctorOk = $false
    if ($chassis -and (Test-Path -LiteralPath $chassis)) {
        try {
            & $chassis doctor
            $doctorOk = ($LASTEXITCODE -eq 0)
        } catch {
            $doctorOk = $false
        }
    }

    Write-Host ''
    if ($doctorOk) { Say 'chassis is installed.' }
    else { Say 'chassis is installed, but something is missing: see the "error" lines above.' }
    if (-not $onPath) {
        Say 'first run: uv tool update-shell    then open a new terminal'
    }
    Say 'to start: open chassis from the Start menu, or run: chassis'
}
catch {
    Fail "$($_.Exception.Message)"
}
