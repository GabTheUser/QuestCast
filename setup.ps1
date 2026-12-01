# 1. Downloads the latest official scrcpy release (Windows x64) into .\tools\scrcpy.
#    scrcpy: https://github.com/Genymobile/scrcpy (Apache-2.0). The zip also contains adb.
# 2. Creates .venv with the PC app's packages (run it with: .venv\Scripts\python run_questcast.py).
# Re-running is safe; pass -Force to re-download scrcpy (e.g. to update it).
param([switch]$Force)
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

$dest = Join-Path $PSScriptRoot 'tools\scrcpy'
$headers = @{ 'User-Agent' = 'QuestCast-setup' }

function Install-Scrcpy {

function Get-LatestTagFromRedirect {
    # github.com/<repo>/releases/latest redirects to .../releases/tag/<tag>; no API quota needed.
    $req = [Net.HttpWebRequest]::Create('https://github.com/Genymobile/scrcpy/releases/latest')
    $req.AllowAutoRedirect = $false
    $req.UserAgent = $headers['User-Agent']
    $resp = $req.GetResponse()
    try { $loc = $resp.Headers['Location'] } finally { $resp.Close() }
    if ($loc -notmatch '/tag/([^/]+)$') { throw "Couldn't determine the latest scrcpy version." }
    return $Matches[1]
}

try {
    $release = Invoke-RestMethod 'https://api.github.com/repos/Genymobile/scrcpy/releases/latest' -Headers $headers
    $asset = $release.assets | Where-Object { $_.name -like 'scrcpy-win64-*.zip' } | Select-Object -First 1
} catch {
    # The anonymous GitHub API is rate-limited per IP; fall back to the plain release URL.
    Write-Host "GitHub API unavailable ($($_.Exception.Message.Split([Environment]::NewLine)[0])); using release page instead."
    $tag = Get-LatestTagFromRedirect
    $name = "scrcpy-win64-$tag.zip"
    $release = [pscustomobject]@{ tag_name = $tag }
    $asset = [pscustomobject]@{
        name = $name
        size = 0
        digest = $null
        browser_download_url = "https://github.com/Genymobile/scrcpy/releases/download/$tag/$name"
    }
}
if (-not $asset) { throw "No Windows x64 zip found in scrcpy release $($release.tag_name)." }

$tmp = Join-Path ([IO.Path]::GetTempPath()) ("questcast-" + [guid]::NewGuid())
New-Item -ItemType Directory $tmp | Out-Null
try {
    $zip = Join-Path $tmp $asset.name
    $sizeText = if ($asset.size) { " ($([math]::Round($asset.size / 1MB, 1)) MB)" } else { '' }
    Write-Host "Downloading $($asset.name)$sizeText from github.com/Genymobile/scrcpy ..."
    Invoke-WebRequest $asset.browser_download_url -OutFile $zip -UseBasicParsing -Headers $headers

    if ($asset.digest -match '^sha256:(\w+)$') {
        $actual = (Get-FileHash $zip -Algorithm SHA256).Hash
        if ($actual -ne $Matches[1]) { throw "Checksum mismatch for $($asset.name)." }
        Write-Host "SHA-256 verified."
    } else {
        Write-Host "SHA-256: $((Get-FileHash $zip -Algorithm SHA256).Hash) (compare with the checksum in the release notes)"
    }

    if (Test-Path $dest) { Remove-Item $dest -Recurse -Force }
    New-Item -ItemType Directory $dest -Force | Out-Null
    Expand-Archive $zip -DestinationPath $dest
    $exe = Get-ChildItem $dest -Filter scrcpy.exe -Recurse | Select-Object -First 1
    Write-Host "Installed scrcpy $($release.tag_name) -> $($exe.FullName)"
} finally {
    Remove-Item $tmp -Recurse -Force -ErrorAction SilentlyContinue
}
}

$existing = Get-ChildItem $dest -Filter scrcpy.exe -Recurse -ErrorAction SilentlyContinue | Select-Object -First 1
if ($existing -and -not $Force) {
    Write-Host "scrcpy already installed: $($existing.FullName) (use -Force to update)"
} else {
    Install-Scrcpy
}

# ---- Python environment for the PC app ----
$venv = Join-Path $PSScriptRoot '.venv'
$py = Get-Command python -ErrorAction SilentlyContinue
if (-not $py) {
    Write-Warning "Python 3.10+ not found. Install it from python.org and run setup again."
    return
}
if (-not (Test-Path (Join-Path $venv 'Scripts\python.exe'))) {
    Write-Host "Creating Python environment in .venv ..."
    & $py.Source -m venv $venv
}
Write-Host "Installing PC app packages ..."
& (Join-Path $venv 'Scripts\python.exe') -m pip install --quiet --disable-pip-version-check -r (Join-Path $PSScriptRoot 'requirements.txt')
if ($LASTEXITCODE) { throw "pip install failed." }
Write-Host "Ready. Run the app: .venv\Scripts\python run_questcast.py   Build the exe: .\build-pc.ps1"
