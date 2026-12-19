$ErrorActionPreference = 'Stop'
$env:QT_QPA_PLATFORM = 'offscreen'
$env:QT_QPA_FONTDIR = 'C:\Windows\Fonts'
$qt='C:\Qt\6.11.1\mingw_64\bin'
$env:Path="$qt;C:\Qt\Tools\mingw1310_64\bin;$env:Path"
New-Item -ItemType Directory -Force build/ui,build/desktop | Out-Null
Copy-Item ui/transfer.py build/desktop/
Push-Location build/ui
try {
    qmake.exe ../../ui/pat.pro
    if ($LASTEXITCODE) {throw 'qmake failed'}
    mingw32-make.exe -j2 -s
    if ($LASTEXITCODE) {throw 'build failed'}
    windeployqt.exe --release --no-translations --no-opengl-sw --no-system-d3d-compiler --no-compiler-runtime ../desktop/K4-Pat.exe | Out-Null
    if ($LASTEXITCODE) {throw 'Qt deployment failed'}
    foreach ($dll in 'libgcc_s_seh-1.dll','libstdc++-6.dll','libwinpthread-1.dll') {
        Copy-Item "$qt\$dll" ../desktop/
    }
    Copy-Item "$qt\..\plugins\platforms\qoffscreen.dll" ../desktop/platforms/
    & ../desktop/K4-Pat.exe --check | Out-Host
    Get-Content checks.log
    if ($LASTEXITCODE) {throw 'checks failed'}
} finally {Pop-Location}
