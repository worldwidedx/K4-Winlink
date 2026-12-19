#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
root=$PWD
mkdir -p build/toolchain build/ardop dist
if ! command -v x86_64-linux-gnu-gcc-13 >/dev/null; then
    sdk=$root/build/toolchain
    cd "$sdk"
    if ! test -f .ready; then
        if ! compgen -G '*.deb' >/dev/null; then
            apt-get download gcc-13-x86-64-linux-gnu cpp-13-x86-64-linux-gnu binutils-x86-64-linux-gnu libgcc-13-dev-amd64-cross libc6-dev-amd64-cross linux-libc-dev-amd64-cross libc6-amd64-cross
        fi
        for f in *.deb; do dpkg-deb -x "$f" .; done
        touch .ready
    fi
    export PATH="$sdk/usr/bin:$PATH"
    export LD_LIBRARY_PATH="$sdk/usr/lib/aarch64-linux-gnu"
    linkroot="--sysroot=$sdk"
    cd "$root"
fi
src=research/ardopcf
test "$(git -C "$src" rev-parse HEAD)" = 96dec85fc96d7e6d3dd90379fd809ba6cf83b6cc
git -C "$src" archive HEAD | tar -x -C build/ardop
python3 adapt.py
cd build/ardop
make -j4 CC_NATIVE=gcc CC=x86_64-linux-gnu-gcc-13 CFLAGS="-O2 -MMD" LDFLAGS="${linkroot:-} -static -s" LDLIBS="-lm -lpthread -lrt"
cp ardopcf "$root/dist/ardopcf-k4"
cp LICENSE "$root/dist/LICENSE-ardopcf"
cp lib/hid/LICENSE-orig.txt "$root/dist/LICENSE-hidapi"
cp lib/rockliff/rrs.txt "$root/dist/rockliff-rrs.txt"
cp lib/zf_log/LICENSE "$root/dist/LICENSE-zf_log"
cp "$root/bridge.py" "$root/dist/bridge.py"
file "$root/dist/ardopcf-k4"
