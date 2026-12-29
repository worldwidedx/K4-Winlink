# Building K4-Winlink

For a radio installation, use the [signed USB installer](README.md#installation). This guide is for developers. The source includes the K4 integration, build scripts and tests. It excludes Elecraft firmware, the radio runtime, operator data and signing credentials.

## Toolchain

Run commands from the repository root. The tested configuration uses Windows PowerShell with Rust 1.99.1 for XaraNext and Ubuntu 24.04 on ARM64 for Linux cross-compilation. Install the Rust target with `rustup target add x86_64-unknown-linux-musl`.

| Setting | Expected layout |
| --- | --- |
| `SDK` | Qt 5.14.2 in `5.14.2/gcc_64` and a GCC 13 x86-64 cross compiler in `cross/usr`. The build script defaults to `/var/tmp/k4-ft8-sdk`. |
| `RUNTIME` | A compatible x86-64 Linux library tree with the Qt 5.14.2 K4 display ABI in `usr/lib` and the loader in `lib`. Supply your own runtime and set the variable to its absolute path. |
| Linux tools | Python 3, Git, Make, tar, curl, native GCC, static x86-64 libc, a Fortran cross compiler and QEMU user emulation. The build downloads the Go SDK and checks its digest. |

The K4-FT8 SDK name is a development convention. The radio does not require an FT8 installation. See [the component notices](LICENSES/NOTICE.md).

## Build and verify

Use Linux with Python 3.8+, git, make, native GCC, GCC 13 for x86-64 Linux with static libc and qemu-x86_64. On Ubuntu 24.04 arm64 the build script can unpack the cross packages under build/toolchain using apt-get download. From a fresh checkout, fetch the pinned upstream versions.

~~~sh
git clone --depth 1 --branch 1.0.4.1.3 https://github.com/pflarue/ardop.git research/ardopcf
git clone --depth 1 --branch v1.0.1 https://github.com/la5nta/pat.git research/pat
git clone --depth 1 --branch v1.3.0 https://code.alvaroedo.io/alvaroemtnez/XaraNext.git research/xaranext
~~~

Build the static XaraNext adapter from the [pinned source](FEASIBILITY.md) with `./build-xara.ps1` in PowerShell and Rust's x86_64-unknown-linux-musl target. Then run the following from the project root in Linux.

~~~sh
bash build.sh
bash build-pat.sh --test-telnet
bash ui/build-k4.sh
python3 -B -m unittest -v test_guard test_bridge test_transfer test_telnet test_propagation
python3 verify.py
python3 verify_arq.py
python3 verify_pat.py
python3 verify_password.py
python3 -B -m unittest test_install test_calibration test_tuning test_vara
python3 verify_guarded.py --vara 500
python3 verify_guarded.py --vara 2300
python3 verify_guarded.py --vara 2750
python3 verify_guarded.py
python3 verify_guarded.py --no-cw
python3 verify_guarded.py --peer-first
python3 verify_guarded.py --unanswered 5
python3 verify_guarded.py --vara 500 --unanswered 2 --no-cw
python3 verify_guarded.py --vara 2300 --unanswered 4
python3 verify_guarded.py --vara 2750 --unanswered 15 --no-cw
~~~

The modem build checks the commit, stages a git archive under build/ardop, adapts the Linux sound layer and binds the host sockets to loopback. The upstream checkout stays unchanged. The static glibc linker warns about name resolution for the unused web server. The supplied launcher does not enable that server or USB HID PTT.

The Pat build checks commit `2ad31e8fc1f1748ac1b00cac9d88da54e3e0efe2`, fetches a checksum-verified Go SDK if needed and builds both Linux amd64 executables with cgo disabled. The Qt build assembles `dist/k4-pat` and its SHA-256 manifest. The guarded tests use the local `k4_radio.py` and `calibration.py` modules. Run these tests on the development host. The test stations use loopback and local socket pairs.

## Release packaging

Use `installer/build.py` for the signed SystemRescue and front-port package. The legacy `package-k4.py` builds an SSH development archive. The experimental `prepare-vara.py` helper is outside the release workflow. The standard modem needs no external VARA installer files.

To publish a new release, increment VERSION in installer/winlink_update.py, rebuild with `bash ui/build-k4.sh` and use Python 3.10+ and OpenSSL 3 to run `python -B installer/build.py --sign-key PATH_TO_PRIVATE_PEM`. Keep the original Ed25519 key outside the project, radio and USB drive. Copy dist/K4-Winlink to the root of a trusted SystemRescue stick for boot installation. For front USB updates copy dist/K4-Winlink-Install.zip intact to a single-volume FAT32 drive. Keep only one release under that filename. The recovery scripts on boot media must come from a trusted copy. A checksum detects accidental damage, but does not establish who created a boot stick.

For an installer-only revision, reuse the unchanged application payload and version. Update the release links in the README and pass the new GitHub tag to the packaging command, for example `--tag v0.1.4-beta-installer.2`. This keeps the bundled guides linked to the matching installer source. The front USB updater still checks the application version.

The signing key is external to the repository. A development build must use its own key pair and matching public key in `installer/winlink_update.py`. Installed radios accept only updates signed by their configured publisher. Keep the signing key private.

With the assembled program and signed ZIP under `dist`, run `python3 -B -m unittest discover -v -s installer/tests` in a disposable Linux test environment. The installer tests that check file ownership require UID 0 and use temporary files and mocked account and disk commands. The development-build migration test also requires the original development archive.

## Display checks

Run local Windows Qt tests with `QT_QPA_PLATFORM=offscreen`. The Windows practice build uses `build-ui.ps1` and Qt 6.11.1 MinGW. Keep any visible GUI tests out of a local noninteractive run.

The front LCD bezel covers part of the 1024 × 600 framebuffer. For layout work, measure controls, text and hit areas against the 36 px top, 24 px bottom and 22 px side clearances. Preserve larger clearances. Include dialogs and keyboards in those checks and confirm physical access on a K4. A screenshot alone cannot establish clearance.

Run `build/k4-ui/radio_check` as `k4user` with `QT_QPA_PLATFORM=offscreen`, the K4 runtime and the plug-in path. With Winlink closed and an existing mailbox, use `--fn-only` to test the real Fn tap, hold, release and Back actions offscreen without editing settings. Add `--sandbox` from a staging directory with `k4-engine` to use synthetic credentials and a temporary mailbox only. With `--no-rx` it opens the installed Fn action and validates a temporary Outbox without touching audio. Without either flag it additionally checks live receiver audio when idle.

For a separate receive-only bench test, use `--rx-restore-7090000` on an idle K4 with Winlink closed. **This changes the real VFO A to 7.090000 MHz.** The test opens a temporary mailbox with KO0OOO already selected, enters **Send / Receive** and checks the live dial in **Review connection** without tapping a gateway, starting a session or transmitting. Use `--sandbox` alone for the simulated version.

## Runtime

The Qt plug-in runs in the existing KUI display host. When KUI is privileged it drops to the locked `k4user` account before starting workers. From an unprivileged panel the workers run directly. The mailbox worker refuses UID 0 and locks the panel directory across both displays. It owns live mailbox, attachment and login operations. The session worker uses a private pipe, heartbeat and session lock. It invokes `k4-engine`, which links Pat's own app, mailbox, directory and ARDOP code. The stock `pat` CLI is packaged separately. There is no web server. The adapter assumes an existing account for offline HF use and skips the preliminary Internet account check. Winlink authentication still applies.

The live mailbox and logs are under `/var/local/k4-pat/panel`. The worker keeps its pending mailbox in `/var/local/k4-pat/engine/pending` until the panel acknowledges an atomic save. Keep both directories private. Each modem binds its two host sockets to loopback ports 8515 and 8516 for the duration of one session. Modem file logging is disabled for panel sessions.

The installer supplies the Fn host and the restricted service account on radios without them. All radio code runs from `/opt/k4-pat`. The K4 login digest and measured TEST profiles are stored in `engine/remote-auth` and `engine/live-calibrations.json` under `/var/local/k4-pat`, outside the mailbox and USB exports. Treat the digest as a secret because the radio accepts it directly. K4-Pat rejects conflicting audio sessions, stale or discontinuous audio, band-edge violations, mismatched tuning or audio settings, TEST and reported inhibit. It monitors the owning 9205 connection, independent CAT readback on 9200 and the TX meters.

## Bridge contract

The launcher starts one modem per session. A private inherited Unix SOCK_SEQPACKET descriptor (K4_AUDIO_FD) carries one message per packet. All samples are signed 16-bit little-endian mono at 12 kHz. The XaraNext adapter resamples to and from 48 kHz and uses acknowledged playback to pace the modem while keyed.

| Packet | Direction | Meaning |
|---|---|---|
| R + 480 bytes | Bridge to modem | One main-receiver frame, 20 ms |
| K | Modem to bridge | Request PTT |
| D + 1–1200 samples | Modem to bridge | Transmit audio |
| U | Modem to bridge | Pad and drain the final frame and release PTT |
| B, V | Modem to bridge | XaraNext host sockets bound, then station idle after the last audio drain |
| P | Modem to bridge | Arm the final ID wait before notifying Pat of a normal disconnect |
| I, C, F | Modem to bridge | Digital ID starting, Morse starting, ID finished after the last U acknowledgement |
| A | Bridge to modem | Acknowledge K, D, U or P |

The bridge tracks final identification separately from Pat. After Pat returns, it allows up to 20 seconds for the modem to start a pending final ID while the peer finishes and the channel clears. Once the ID starts, the bridge allows up to 30 seconds for completion. An ID that finishes before Pat returns needs no extra delay. The operator's Abort, heartbeat and radio guards remain active throughout. The bridge never schedules its own transmission or retries an ID.

The guarded simulator checks the Morse marks, spaces and full tail in the K4 audio stream. The peer-first test closes both host sockets as soon as the gateway disconnects to exercise the delayed ID path.

When releasing PTT, the bridge buffers incoming audio from the RX command through receive confirmation. It acknowledges U before forwarding those frames in order because the modem discards capture packets while waiting for that acknowledgement. The session log reports the buffered duration and distinguishes modem startup failure, connection timeout, login rejection and exchange failure without copying raw protocol traffic. The guarded test simulates a 450 ms K4 status delay. The unanswered-call test counts actual simulated key-ups.

Only the bridge owns PTT. The modem waits for each acknowledgement. The bridge splits blocks into 240-sample frames and duplicates mono into both K4 channels. It uses K4-FT8's 9205 handshake, framing, main-channel scaling and sequence checks. There is a 500 ms input watchdog while keyed and a 30 second burst limit. The standalone `bridge.py` launcher remains receive-only on hardware. The panel uses the guarded `radio.py` path for explicit live connections.
