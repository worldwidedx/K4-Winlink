#!/bin/bash
set -eu
cd "$(dirname "$0")/.."
export QT_QPA_PLATFORM=offscreen
sdk=${SDK:-/var/tmp/k4-ft8-sdk}
runtime=${RUNTIME:-"$(realpath '../K4 Firmware/analysis/kui-runtime-cache')"}
qt=$sdk/5.14.2/gcc_64
cross=$sdk/cross/usr
gcc=$cross/lib/gcc-cross/x86_64-linux-gnu/13
out=dist/k4-pat
mkdir -p "$out/plugins/generic" build/k4-ui
inc=(-I"$qt/include" -I"$qt/include/QtCore" -I"$qt/include/QtWidgets" -I"$qt/include/QtGui" -Iui -Ibuild/k4-ui)
loader=(qemu-x86_64 -L "$runtime" "$runtime/lib/ld-linux-x86-64.so.2" --library-path "$runtime/usr/lib:$runtime/lib")
"${loader[@]}" "$qt/bin/moc" "${inc[@]}" ui/plugin.cpp -o build/k4-ui/plugin.moc
target=$out/plugins/generic/libk4pat.so
LD_LIBRARY_PATH="$cross/lib/aarch64-linux-gnu" "$cross/bin/x86_64-linux-gnu-g++-13" -O2 -fPIC -shared -std=c++17 "${inc[@]}" -DQT_NO_DEBUG -DQT_CORE_LIB -DQT_WIDGETS_LIB -DQT_GUI_LIB -nostdlib "$gcc/crtbeginS.o" ui/plugin.cpp -L"$runtime/usr/lib" -L"$runtime/lib" -Wl,-z,defs -l:libQt5Widgets.so.5 -l:libQt5Gui.so.5 -l:libQt5Core.so.5 -l:libstdc++.so.6 -l:libgcc_s.so.1 -l:libc.so.6 "$gcc/crtendS.o" -o "$target"
file "$target"
"${loader[@]}" "$qt/bin/moc" "${inc[@]}" ui/fnrow.cpp -o build/k4-ui/fnrow.moc
LD_LIBRARY_PATH="$cross/lib/aarch64-linux-gnu" "$cross/bin/x86_64-linux-gnu-g++-13" -O2 -fPIC -shared -std=c++17 "${inc[@]}" -DQT_NO_DEBUG -DQT_CORE_LIB -DQT_WIDGETS_LIB -DQT_GUI_LIB -nostdlib "$gcc/crtbeginS.o" ui/fnrow.cpp -L"$runtime/usr/lib" -L"$runtime/lib" -Wl,-z,defs -l:libQt5Widgets.so.5 -l:libQt5Gui.so.5 -l:libQt5Core.so.5 -l:libstdc++.so.6 -l:libgcc_s.so.1 -l:libc.so.6 "$gcc/crtendS.o" -o "$out/libk4fnrow.so"
cp ui/{transfer.py,front_port.py,20-pat.app} "$out/"
LD_LIBRARY_PATH="$cross/lib/aarch64-linux-gnu" "$cross/bin/x86_64-linux-gnu-g++-13" -fPIC -std=c++17 "${inc[@]}" -DQT_NO_DEBUG -nostdlib "$cross/x86_64-linux-gnu/lib/Scrt1.o" "$gcc/crtbeginS.o" ui/check_plugin.cpp -L"$runtime/usr/lib" -L"$runtime/lib" -Wl,--allow-shlib-undefined -l:libQt5Core.so.5 -l:libstdc++.so.6 -l:libgcc_s.so.1 -l:libc.so.6 "$gcc/crtendS.o" -o build/k4-ui/check
QT_DEBUG_PLUGINS=1 "${loader[@]}" build/k4-ui/check "$(realpath "$target")"
LD_LIBRARY_PATH="$cross/lib/aarch64-linux-gnu" "$cross/bin/x86_64-linux-gnu-g++-13" -O1 -fPIC -std=c++17 "${inc[@]}" -DQT_NO_DEBUG -nostdlib "$cross/x86_64-linux-gnu/lib/Scrt1.o" "$gcc/crtbeginS.o" ui/radio_check.cpp -L"$runtime/usr/lib" -L"$runtime/lib" -Wl,--allow-shlib-undefined -l:libQt5Widgets.so.5 -l:libQt5Gui.so.5 -l:libQt5Core.so.5 -l:libstdc++.so.6 -l:libgcc_s.so.1 -l:libc.so.6 "$gcc/crtendS.o" -o build/k4-ui/radio_check
cp dist/ardopcf-k4 dist/LICENSE-* dist/rockliff-rrs.txt bridge.py radio.py session.py calibration.py k4_radio.py vara_hf.py "$out/"
if [ ! -f "$out/voacapl" ]; then bash build-propagation.sh; fi
cp propagation.py solar-baseline.txt "$out/"
cp install-k4.py "$out/winlink_layout.py"
cp installer/winlink_admin.py installer/winlink_update.py "$out/"
(cd "$out" && printf '%s\n' 20-pat.app *.py pat k4-engine ardopcf-k4 xara-k4 libk4fnrow.so plugins/generic/libk4pat.so LICENSE-* rockliff-rrs.txt voacapl solar-baseline.txt database/* antennas/samples/* coeffs/* | LC_ALL=C sort | xargs sha256sum > SHA256SUMS)
