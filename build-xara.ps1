$ErrorActionPreference = 'Stop'
$originalFlags = $env:CARGO_ENCODED_RUSTFLAGS
$originalLinker = $env:CARGO_TARGET_X86_64_UNKNOWN_LINUX_MUSL_LINKER
Push-Location $PSScriptRoot
try {
    if ((git -C research/xaranext rev-parse HEAD) -ne '48a60d0df282c9d469840dfac627adcd3e202bc9') {throw 'Expected XaraNext v1.3.0'}
    # Apply K4 changes to a clean export, keeping the pinned checkout pristine.
    $source = Join-Path $PSScriptRoot 'build/xaranext-k4'
    New-Item -ItemType Directory -Force $source | Out-Null
    git -C research/xaranext archive --format=zip "--output=$source.zip" HEAD
    if ($LASTEXITCODE) {throw 'Cannot export XaraNext'}
    python -B -m zipfile -e "$source.zip" $source
    if ($LASTEXITCODE) {throw 'Cannot prepare XaraNext sources'}
    # Apply from the repository root. Applying in an ignored subdirectory
    # of a checkout can silently skip every file in the patch.
    git apply --directory=build/xaranext-k4 --whitespace=error xara-k4/cwid.patch
    if ($LASTEXITCODE) {throw 'Cannot apply the K4 HF CW ID patch'}
    git apply --reverse --check --directory=build/xaranext-k4 xara-k4/cwid.patch
    if ($LASTEXITCODE) {throw 'K4 HF CW ID patch verification failed'}
    $homePath = [Environment]::GetFolderPath('UserProfile')
    $cargoPath = if ($env:CARGO_HOME) { $env:CARGO_HOME } else { Join-Path $homePath '.cargo' }
    $flags = @("--remap-path-prefix=$homePath=/build/user",
               "--remap-path-prefix=$cargoPath=/build/cargo",
               "--remap-path-prefix=$PSScriptRoot=/build/K4-Winlink")
    if ($originalFlags) { $flags = @($originalFlags) + $flags }
    $env:CARGO_ENCODED_RUSTFLAGS = $flags -join [char]31
    $env:CARGO_TARGET_X86_64_UNKNOWN_LINUX_MUSL_LINKER = 'rust-lld'
    cargo build --release --locked --manifest-path xara-k4/Cargo.toml --target x86_64-unknown-linux-musl --target-dir build/xara
    if ($LASTEXITCODE) {throw 'XaraNext build failed'}
    New-Item -ItemType Directory -Force dist/k4-pat | Out-Null
    Copy-Item -LiteralPath build/xara/x86_64-unknown-linux-musl/release/xara-k4 -Destination dist/k4-pat/
    Copy-Item -LiteralPath research/xaranext/LICENSE -Destination dist/k4-pat/LICENSE-XaraNext
} finally {
    $env:CARGO_ENCODED_RUSTFLAGS = $originalFlags
    $env:CARGO_TARGET_X86_64_UNKNOWN_LINUX_MUSL_LINKER = $originalLinker
    Pop-Location
}
