# Builds QuestCast.apk without Gradle, straight from the Android SDK tools.
# Needs: Android SDK (build-tools + a platform >= 34) and JDK 17.
#   .\build.ps1                       # -> headset-app\build\QuestCast.apk
#   .\build.ps1 -Sdk <android-sdk folder> -Jdk <jdk-17 folder>
# Without -Sdk/-Jdk the usual places are tried: ANDROID_HOME / ANDROID_SDK_ROOT, the folder of
# adb on PATH, Android Studio's default SDK; JAVA_HOME, javac on PATH, Android Studio's bundled JDK.
param(
    [string]$Sdk,
    [string]$Jdk,
    [int]$Platform = 34
)
$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
$out = Join-Path $root 'build'

function Find-Sdk {
    $candidates = @($env:ANDROID_HOME, $env:ANDROID_SDK_ROOT)
    $adb = Get-Command adb -ErrorAction SilentlyContinue
    if ($adb) { $candidates += Split-Path (Split-Path $adb.Source) }          # <sdk>\platform-tools\adb.exe
    $candidates += Join-Path $env:LOCALAPPDATA 'Android\Sdk'
    foreach ($c in $candidates) { if ($c -and (Test-Path (Join-Path $c 'build-tools'))) { return $c } }
    throw "Android SDK not found. Pass -Sdk <folder> or set ANDROID_HOME."
}

function Find-Jdk {
    $candidates = @($env:JAVA_HOME)
    $javac = Get-Command javac -ErrorAction SilentlyContinue
    if ($javac) { $candidates += Split-Path (Split-Path $javac.Source) }      # <jdk>\bin\javac.exe
    $candidates += 'C:\Program Files\Android\Android Studio\jbr'
    foreach ($c in $candidates) { if ($c -and (Test-Path (Join-Path $c 'bin\javac.exe'))) { return $c } }
    throw "JDK 17+ not found. Pass -Jdk <folder> or set JAVA_HOME."
}

if (-not $Sdk) { $Sdk = Find-Sdk }
if (-not $Jdk) { $Jdk = Find-Jdk }

$bt = Get-ChildItem "$Sdk\build-tools" | Sort-Object { [version]$_.Name } | Select-Object -Last 1
if (-not $bt) { throw "No build-tools in $Sdk" }
$bt = $bt.FullName
$androidJar = "$Sdk\platforms\android-$Platform\android.jar"
if (-not (Test-Path $androidJar)) { throw "Missing $androidJar (install platform android-$Platform)" }
$env:JAVA_HOME = $Jdk
$env:PATH = "$Jdk\bin;$env:PATH"

function Invoke-Tool([string]$exe, [string[]]$toolArgs) {
    # Windows PowerShell turns any native stderr line into an error; judge by exit code instead.
    $prev = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try { & $exe @toolArgs 2>&1 | ForEach-Object { "$_" } | Where-Object { $_ -notmatch '^Note: ' } }
    finally { $ErrorActionPreference = $prev }
    if ($LASTEXITCODE) { throw "$([IO.Path]::GetFileName($exe)) failed ($LASTEXITCODE)" }
}

if (Test-Path $out) { Remove-Item $out -Recurse -Force }
New-Item -ItemType Directory "$out\gen", "$out\classes", "$out\dex" | Out-Null

# 1. resources + manifest
Invoke-Tool "$bt\aapt2.exe" @('compile', '--dir', "$root\res", '-o', "$out\res.zip")
Invoke-Tool "$bt\aapt2.exe" @('link', '-o', "$out\unsigned.apk", '-I', $androidJar,
    '--manifest', "$root\AndroidManifest.xml", '--java', "$out\gen", "$out\res.zip", '--auto-add-overlay')

# 2. Java -> class files -> dex
$sources = @(Get-ChildItem "$root\src", "$out\gen" -Recurse -Filter *.java | ForEach-Object FullName)
Invoke-Tool "$Jdk\bin\javac.exe" (@('-source', '11', '-target', '11', '-encoding', 'UTF-8', '-nowarn', '-Xlint:-options',
    '-classpath', $androidJar, '-d', "$out\classes") + $sources)
$classes = @(Get-ChildItem "$out\classes" -Recurse -Filter *.class | ForEach-Object FullName)
Invoke-Tool "$bt\d8.bat" (@('--release', '--min-api', '29', '--lib', $androidJar, '--output', "$out\dex") + $classes)

# 3. put classes.dex into the APK
Add-Type -AssemblyName System.IO.Compression, System.IO.Compression.FileSystem
$zip = [IO.Compression.ZipFile]::Open("$out\unsigned.apk", 'Update')
try { [void][IO.Compression.ZipFileExtensions]::CreateEntryFromFile($zip, "$out\dex\classes.dex", 'classes.dex') }
finally { $zip.Dispose() }

# 4. align + sign (a fixed key in the repo so updates install over older versions)
$ks = Join-Path $root 'questcast.keystore'
if (-not (Test-Path $ks)) {
    Invoke-Tool "$Jdk\bin\keytool.exe" @('-genkeypair', '-keystore', $ks, '-storepass', 'questcast', '-keypass', 'questcast',
        '-alias', 'questcast', '-keyalg', 'RSA', '-keysize', '2048', '-validity', '10000', '-dname', 'CN=QuestCast')
}
Invoke-Tool "$bt\zipalign.exe" @('-p', '-f', '4', "$out\unsigned.apk", "$out\aligned.apk")
Invoke-Tool "$bt\apksigner.bat" @('sign', '--ks', $ks, '--ks-pass', 'pass:questcast', '--ks-key-alias', 'questcast',
    '--out', "$out\QuestCast.apk", "$out\aligned.apk")
Write-Host "Built $out\QuestCast.apk"
