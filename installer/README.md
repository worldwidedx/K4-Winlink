# K4-Winlink USB installer

Start with the [release download and installation steps](../README.md#installation). This directory contains the installer **source**. The prebuilt ZIP includes the signed program payload and the checksums needed to run it.

| Task | Media and action |
| --- | --- |
| First install, or upgrade a development build | Extract the release ZIP to a writable SystemRescue stick. Boot it and run `bash /run/archiso/bootmnt/K4-Winlink/start`. |
| Upgrade from the touchscreen | Place the intact signed `K4-Winlink-Install.zip` at the top level of a single-volume FAT32 drive. Use **Fn → Winlink → SETUP → Update from Front USB**. |
| Remove the app | Export important data first. Use **SETUP → Uninstall Winlink**, or append `--uninstall` to the rescue command. |
| Disable or restore the shared Fn row | Append `--disable-ui` or `--enable-ui` to the rescue command. Both options affect all custom Fn apps. |

The short `start` command launches `Install-K4-Winlink` with the same options, disk checks, confirmation prompts and logging. Both names work. Keep Winlink in its own `K4-Winlink` folder beside the mapper’s `K4-Install` folder. If installing both on a clean K4, install the original mapper first so it can create the shared account.

## What changes on the radio

The boot installer checks the internal partition and K4 files before accepting a typed confirmation. It installs the program under `/opt/k4-pat`, adds `20-pat.app` to the shared Fn row and configures on-demand access to the front USB drive. An existing compatible Fn host and locked `k4user` are reused. A clean installation provisions missing components.

The stock display loads the Winlink plug-in. Normal Winlink workers run as `k4user`. A confirmed update or removal uses a temporary maintenance job. No Winlink administrator daemon or sudo rule is installed.

The front-port installer verifies the publisher signature and version before unpacking the program. It checks the drive and installation again at confirmation, stages the replacement on the same filesystem and checks the active program. If display verification fails, it attempts to restore the previous version. A normal update leaves `/var/local/k4-pat` in place.

## If a check fails

- Keep the current app installed. Record the exact error or save the rescue console log. Avoid sharing passwords, mailbox data and radio login files.
- If the app requests **Recover**, complete recovery under the original station callsign before retrying.
- If the front USB check rejects a ZIP, confirm the exact name, version, checksum, drive format and port. Download the release asset again if needed. Recompressing it invalidates the signature.
- If the display fails to start, use [display recovery](../README.md#removal-and-recovery).

The [operator reference](K4-Winlink/README.txt) ships in the installer. The release builder fills in the version. See [release packaging](../BUILDING.md#release-packaging) for developer instructions.
