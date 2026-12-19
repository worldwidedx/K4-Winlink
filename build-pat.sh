#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
root=$PWD
test "$(git -C research/pat rev-parse HEAD)" = 2ad31e8fc1f1748ac1b00cac9d88da54e3e0efe2
mkdir -p build/go-sdk dist/k4-pat
cd build/go-sdk
if [ ! -x go/bin/go ]; then
    case $(uname -m) in
        aarch64) arch=arm64;;
        x86_64) arch=amd64;;
    esac
    curl -fsSL 'https://go.dev/dl/?mode=json' -o releases.json
    python3 - "$arch" <<'PY' > checksum
import sys,json
f=next(f for r in json.load(open('releases.json')) if r['stable'] for f in r['files'] if f['os']=='linux' and f['arch']==sys.argv[1] and f['kind']=='archive')
print(f['sha256'], f['filename'])
PY
    archive=$(awk '{print $2}' checksum)
    curl -fsSL "https://go.dev/dl/$archive" -o "$archive"
    sha256sum -c checksum
    tar -xzf "$archive"
fi
export PATH="$PWD/go/bin:$PATH" CGO_ENABLED=0 GOARCH=amd64 GOOS=linux
cd "$root/research/pat"
go version
go build -buildvcs=false -trimpath -ldflags '-s -w' -o "$root/dist/k4-pat/pat" .
cp LICENSE "$root/dist/k4-pat/LICENSE-pat"
gofmt -w "$root"/engine/*.go
# Only the one-session adapter needs the CWID preference. Leave stock Pat
# and the Go module cache unchanged, including when reconnecting to the TNC.
vara=$(go list -m -f '{{.Dir}}' github.com/n8jja/Pat-Vara)
work=$(mktemp -d)
trap 'chmod -R u+w "$work"; rm -rf -- "$work"' EXIT
cp go.mod go.sum "$work/"
python3 "$root/engine/vara_overlay.py" "$vara" "$work/Pat-Vara"
gofmt -w "$work/Pat-Vara/vara/vara.go" "$work/Pat-Vara/vara/pubsub.go"
go mod edit -modfile="$work/go.mod" -replace="github.com/n8jja/Pat-Vara=$work/Pat-Vara"
go build -modfile="$work/go.mod" -buildvcs=false -trimpath -ldflags '-s -w' -o "$root/dist/k4-pat/k4-engine" "$root/engine/main.go" "$root/engine/panel.go"
qemu-x86_64 "$root/dist/k4-pat/pat" version
if [ "${1:-}" = "--test-telnet" ]; then
    go build -tags k4loopback -modfile="$work/go.mod" -buildvcs=false -trimpath -o "$work/test-telnet" "$root/engine/main.go" "$root/engine/panel.go" "$root/engine/telnet_loopback.go"
    cd "$work"
    python3 -B "$root/verify_telnet.py" "$root/dist/k4-pat/k4-engine" "$work/test-telnet"
fi
