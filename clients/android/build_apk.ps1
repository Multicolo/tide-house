param(
  [string]$Sdk = "C:\Android\sdk",
  [string]$Jdk = "C:\Android\jdk\zulu17.48.15-ca-jdk17.0.10-win_x64"
)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
& "C:\Users\Administrator\.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\python\python.exe" "$root\..\shared\build_login.py"
$bt = Join-Path $Sdk "build-tools\34.0.0"
$platform = Join-Path $Sdk "platforms\android-34\android.jar"
$src = Join-Path $root "java"
$build = Join-Path $root "build"
$outDir = Join-Path $root "dist"
New-Item -ItemType Directory -Force $build, $outDir | Out-Null
$obj = Join-Path $build "obj"
$dex = Join-Path $build "dex"
New-Item -ItemType Directory -Force $obj, $dex | Out-Null

$env:JAVA_HOME = $Jdk
$env:PATH = "$Jdk\bin;$env:PATH"

Write-Host "[0/6] aapt2 compile res"
& "$bt\aapt2.exe" compile --dir "$root\res" -o "$build\res.zip"
if ($LASTEXITCODE -ne 0) { throw "aapt2 compile failed" }

Write-Host "[1/6] aapt2 link"
& "$bt\aapt2.exe" link -o "$build\base.apk" -I $platform -R "$build\res.zip" `
  --manifest "$root\AndroidManifest.xml" --min-sdk-version 24 --target-sdk-version 34
if ($LASTEXITCODE -ne 0) { throw "aapt2 link failed" }

Write-Host "[2/6] javac"
$sources = Get-ChildItem $src -Recurse -Filter *.java | ForEach-Object { $_.FullName }
& "$Jdk\bin\javac.exe" -source 8 -target 8 -encoding UTF-8 -bootclasspath $platform -d $obj $sources
if ($LASTEXITCODE -ne 0) { throw "javac failed" }

Write-Host "[3/6] d8"
$classes = Get-ChildItem $obj -Recurse -Filter *.class | ForEach-Object { $_.FullName }
& "$bt\d8.bat" --lib $platform --min-api 24 --output $dex $classes
if ($LASTEXITCODE -ne 0) { throw "d8 failed" }

Write-Host "[4/6] add classes.dex"
$py = "C:\Users\Administrator\.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\python\python.exe"
& $py "$root\inject_dex.py" "$build\base.apk" "$dex\classes.dex" "$build\unsigned.apk"
if ($LASTEXITCODE -ne 0) { throw "inject dex failed" }

Write-Host "[5/6] zipalign"
& "$bt\zipalign.exe" -f 4 "$build\unsigned.apk" "$build\aligned.apk"
if ($LASTEXITCODE -ne 0) { throw "zipalign failed" }

Write-Host "[6/6] sign"
$ks = "$root\tidehouse.jks"
if (-not (Test-Path $ks)) {
  & "$Jdk\bin\keytool.exe" -genkeypair -keystore $ks -alias tidehouse -storepass tidehouse `
    -keypass tidehouse -keyalg RSA -keysize 2048 -validity 10000 `
    -dname "CN=TideHouse, OU=Fish, O=TideHouse, L=Shanghai, C=CN"
}
& "$bt\apksigner.bat" sign --ks $ks --ks-pass pass:tidehouse --key-pass pass:tidehouse `
  --out "$outDir\TideHouse.apk" "$build\aligned.apk"
if ($LASTEXITCODE -ne 0) { throw "apksigner failed" }

Write-Host "APK OK:" (Get-Item "$outDir\TideHouse.apk").Length "bytes"
