# K4-Pat HF feasibility · 2026-12-17

Day-one scope includes ARDOP (ardopcf), VARA HF (XaraNext), and Telnet. Telnet uses a network connection independently of the radio modem. Keep Pat and each modem in separate processes behind the K4 Qt screen.

## Reproducible baseline

[Pat Desktop 87663fa](https://github.com/alvaroemtnez/pat-desktop/blob/87663fa/build-aux/flatpak/io.getpat.desktopapp.yml) pins [XaraNext v1.3.0](https://code.alvaroedo.io/alvaroemtnez/XaraNext) at 48a60d0df282c9d469840dfac627adcd3e202bc9. The anelson fork e39f567 lacks this waveform support. Use the pinned tree in research/xaranext.

From the workspace root with Rust 1.99.1 and the x86-64 musl target installed, run in PowerShell

~~~powershell
$env:CARGO_TARGET_X86_64_UNKNOWN_LINUX_MUSL_LINKER = 'rust-lld'
cargo test --no-run --locked --manifest-path research/xaranext/Cargo.toml --target x86_64-unknown-linux-musl -p xara --test tnc_tcp --no-default-features --features trusdx
~~~

Run the emitted Linux test executable under qemu-x86_64 with `--exact pat_style_session_over_tcp`. This upstream test passed with two simulated XaraNext stations, the legacy waveform and a simulated Pat client at 2300 Hz. The truSDX feature is a build stand-in only.

## Implementation and acceptance

The standalone `xara-k4` adapter implements XaraNext's Audio trait. It resamples between 12 kHz K4 audio and 48 kHz modem audio. The same Winlink bridge handles radio ownership, playback acknowledgments, PTT and return to receive for both modems. The K4 initialized both modems with live receiver audio under `k4user`. Pat returned 1,230 VARA HF channels in the test directory query.

The [VARA author](https://rosmodem.wordpress.com/) superseded 4.9.1 with backward-compatible 4.9.3. The K4 passes Legacy to XaraNext at every connection, regardless of the clock or earlier saved preferences. The Legacy generator in the K4 build matched the installed data from the 4.9.3 setup archive byte for byte at 500 Hz (Binary4.dat), 2300 Hz (Binary5.dat) and 2750 Hz (Binary6.dat).

The guarded Pat tests exchanged mail and attachments between two XaraNext instances over simulated K4 audio at 500, 2300 and 2750 Hz. The operator previously confirmed an over-the-air VARA HF send and receive on the K4. The remote modem version and channel bandwidth were not recorded.
