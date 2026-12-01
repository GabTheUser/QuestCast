# Builds the downloadable PC app:  dist\QuestCast-win64.zip  (unzip, run QuestCast.exe)
#
# Needs: setup.ps1 run once (scrcpy + .venv), and for the headset APK the Android SDK + JDK 17
# (see headset-app\build.ps1). Pass -SkipApk to reuse an already built APK.
param([switch]$SkipApk)
$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
$py = Join-Path $root '.venv\Scripts\python.exe'
if (-not (Test-Path $py)) { throw "Run setup.ps1 first." }

# 1. headset app
$apk = Join-Path $root 'headset-app\build\QuestCast.apk'
if (-not $SkipApk -or -not (Test-Path $apk)) { & (Join-Path $root 'headset-app\build.ps1') }

# 2. stage bundled resources
$scrcpy = Get-ChildItem (Join-Path $root 'tools\scrcpy') -Directory -Filter 'scrcpy-win64-v*' | Sort-Object Name -Descending | Select-Object -First 1
if (-not $scrcpy) { throw "scrcpy not found; run setup.ps1." }
$version = $scrcpy.Name -replace '^scrcpy-win64-v', ''
$res = Join-Path $root 'build\resources'
if (Test-Path $res) { Remove-Item $res -Recurse -Force }
New-Item -ItemType Directory "$res\adb" -Force | Out-Null
Copy-Item "$($scrcpy.FullName)\adb.exe", "$($scrcpy.FullName)\AdbWinApi.dll", "$($scrcpy.FullName)\AdbWinUsbApi.dll" "$res\adb"
Copy-Item "$($scrcpy.FullName)\scrcpy-server" $res
Set-Content "$res\scrcpy-server.version" $version -NoNewline -Encoding ascii
Copy-Item "$($scrcpy.FullName)\LICENSE.txt" "$res\LICENSE-scrcpy-and-adb.txt"
Copy-Item $apk $res
Copy-Item (Join-Path $root 'assets\icon.png') $res

# 3. freeze
Push-Location $root
$ErrorActionPreference = 'Continue'   # PyInstaller logs to stderr; judge by exit code
try {
    & $py -m PyInstaller --noconfirm --clean --windowed --name QuestCast `
        --icon "$root\assets\icon.ico" `
        --add-data "$res;resources" `
        --hidden-import glcontext --hidden-import glcontext.wgl `
        --exclude-module tkinter --exclude-module PIL `
        --workpath build\pyinstaller --specpath build `
        --distpath dist run_questcast.py 2>&1 | ForEach-Object { "$_" } | Where-Object { $_ -match 'WARNING|ERROR' }
    if ($LASTEXITCODE) { throw "PyInstaller failed." }
} finally {
    Pop-Location
    $ErrorActionPreference = 'Stop'
}

# 4. trim Qt parts we don't use, then zip
$app = Join-Path $root 'dist\QuestCast'
$qt = Join-Path $app '_internal\PySide6'
foreach ($pattern in 'Qt6Quick*', 'Qt6Qml*', 'Qt6Pdf*', 'Qt6VirtualKeyboard*', 'opengl32sw.dll', 'Qt6Network*') {
    Get-ChildItem $qt -Filter $pattern -ErrorAction SilentlyContinue | Remove-Item -Force
}
# keep only Qt's Russian texts (Yes/No buttons etc.); the app's own texts are in questcast\i18n.py
Get-ChildItem (Join-Path $qt 'translations') -ErrorAction SilentlyContinue |
    Where-Object { $_.Name -notmatch '^qtbase_ru\.qm$' } | Remove-Item -Recurse -Force

# licenses: ours, the notices, the (L)GPL/Apache texts, and the files shipped by each package
$lic = Join-Path $app 'licenses'
New-Item -ItemType Directory $lic -Force | Out-Null
Copy-Item (Join-Path $root 'LICENSE') (Join-Path $app 'LICENSE-QuestCast.txt')
Copy-Item (Join-Path $root 'THIRD_PARTY_NOTICES.md') $app
Copy-Item (Join-Path $root 'licenses\*') $lic
$site = Join-Path $root '.venv\Lib\site-packages'
$pkgLicenses = @{
    'av-*.dist-info\licenses\LICENSE.txt'           = 'PyAV-BSD-3-Clause.txt'
    'numpy-*.dist-info\licenses\LICENSE.txt'        = 'NumPy-BSD-3-Clause.txt'
    'moderngl-*.dist-info\licenses\LICENSE'         = 'moderngl-MIT.txt'
    'glcontext-*.dist-info\licenses\LICENSE'        = 'glcontext-MIT.txt'
    'pyinstaller-*.dist-info\licenses\COPYING.txt'  = 'PyInstaller-GPL-2.0-with-bootloader-exception.txt'
}
foreach ($src in $pkgLicenses.Keys) {
    $f = Get-ChildItem (Join-Path $site $src) -ErrorAction SilentlyContinue | Select-Object -First 1
    if (-not $f) { throw "License file not found: $src" }
    Copy-Item $f.FullName (Join-Path $lic $pkgLicenses[$src])
}
$pyBase = (& $py -c "import sys; print(sys.base_prefix)").Trim()
Copy-Item (Join-Path $pyBase 'LICENSE.txt') (Join-Path $lic 'Python-PSF-2.0.txt')

# user guides + the headset app next to the exe, then zip
Get-ChildItem (Join-Path $root 'assets') -Filter *.txt | Copy-Item -Destination $app   # EN + RU guides
Copy-Item $apk (Join-Path $app 'QuestCast.apk')
Copy-Item $apk (Join-Path $root 'dist\QuestCast.apk')
$zip = Join-Path $root 'dist\QuestCast-win64.zip'
if (Test-Path $zip) { Remove-Item $zip }
Compress-Archive -Path $app -DestinationPath $zip -CompressionLevel Optimal
$mb = [math]::Round((Get-Item $zip).Length / 1MB, 1)
Write-Host "Built $zip ($mb MB) and dist\QuestCast.apk. Unzip and run QuestCast\QuestCast.exe."
