#!/bin/bash
# Run build.sh first to populate the x86_64 Linux toolchain.
set -euo pipefail
cd "$(dirname "$0")"
root=$PWD
sdk=$root/build/toolchain
out=$root/dist/k4-pat
mkdir -p build/voa "$out/coeffs"
cd build/voa
if ! test -f voacapl.tar.gz; then
    curl -fsSL https://deb.debian.org/debian/pool/main/v/voacapl/voacapl_0.7.6.orig.tar.gz -o voacapl.tar.gz
fi
echo "e89ec4b05f05168c3dd9b9883e313a31c9f06095e9b0a0d2e7ea1e1687f7d83e  voacapl.tar.gz" | sha256sum -c -
if ! test -x "$sdk/usr/bin/x86_64-linux-gnu-gfortran-13"; then
    apt-get download gfortran-13-x86-64-linux-gnu libgfortran-13-dev-amd64-cross
    for f in gfortran-*.deb libgfortran-*.deb; do dpkg-deb -x "$f" "$sdk"; done
fi
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
tar xzf voacapl.tar.gz -C "$work" --strip-components=1
mkdir -p reference
cp "$work"/tests/p2p/test01.{dat,out} reference/
cd "$work"
export PATH="$sdk/usr/bin:$PATH"
export LD_LIBRARY_PATH="$sdk/usr/lib/aarch64-linux-gnu"
export CC=x86_64-linux-gnu-gcc-13 F77=x86_64-linux-gnu-gfortran-13 FC=x86_64-linux-gnu-gfortran-13
export LDFLAGS="--sysroot=$sdk -static -s"
export FFLAGS="-O2 -std=legacy" FCFLAGS="-O2 -std=legacy"
bash configure --host=x86_64-linux-gnu --build=aarch64-linux-gnu
for part in src/modules src/hfmufesw src/voa_lib src/wp10dwin src/voacapw voacapl/itshfbc/coeffs; do
    make -C "$part" -j3
done
install -m755 src/voacapw/voacapl "$out/voacapl"
cp LICENSE "$out/LICENSE-voacapl"
mkdir -p "$out/database" "$out/antennas/samples"
cp voacapl/itshfbc/database/{version.w32,voacap.def} "$out/database/"
cp voacapl/itshfbc/antennas/samples/sample.{00,23} "$out/antennas/samples/"
cd voacapl/itshfbc/coeffs
for exe in coeffbin coefbinw fof2bin fof2binw; do qemu-x86_64 "./$exe"; done
cp *.bin *.da *.daw "$out/coeffs/"
file "$out/voacapl"
