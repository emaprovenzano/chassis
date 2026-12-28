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

    if (-not (Get-Command chassis -ErrorAction SilentlyContinue)) {
        Say 'chassis is installed, but its folder is not on your PATH yet.'
        Say 'run: uv tool update-shell    then open a new terminal.'
    }
    Say 'done. Next: cd into a project folder and run: chassis'

    # Check git and the agents' logins; a failing check does not fail the install.
    $chassis = (Get-Command chassis -ErrorAction SilentlyContinue).Source
    if (-not $chassis) { $chassis = Join-Path (uv tool dir --bin) 'chassis.exe' }
    if (Test-Path $chassis) { & $chassis doctor }
}
catch {
    Fail "$($_.Exception.Message)"
}
