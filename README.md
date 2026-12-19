# K4-Winlink

**Send and receive Winlink mail on the Elecraft K4 touchscreen.** Tap **Fn → Winlink** to open the mailbox. Use ARDOP or VARA HF over the air, or Telnet over the K4’s Internet connection. The K4 runs Pat, the modems and the audio bridge internally. No separate computer, sound card or FT8 installation is required to operate it.

**[Download v0.1.3-beta](https://github.com/worldwidedx/K4-Winlink/releases/download/v0.1.3-beta/K4-Winlink-Install.zip)** · [SHA-256 checksum](https://github.com/worldwidedx/K4-Winlink/releases/download/v0.1.3-beta/K4-Winlink-Install.zip.sha256) · [Release notes](https://github.com/worldwidedx/K4-Winlink/releases/tag/v0.1.3-beta)

| What you want to do | What to put on the USB drive |
| --- | --- |
| [Install for the first time](#installation) | **Extract** the release ZIP to a bootable SystemRescue drive. |
| [Update from Winlink Setup](#updating-an-existing-installation) | Copy the **unopened ZIP** to the top level of a single-volume FAT32 drive. |
| [Update a development build without the Setup updater](#updating-from-systemrescue) | Use the extracted folder on the SystemRescue drive. Expect **UPDATE** on the console. |
| [Recover the display or remove Winlink](#removal-and-recovery) | Keep your SystemRescue drive available. |

> **Beta software.** This independent add-on installs files on the internal Linux disk. It adds a Qt plug-in to the stock display and a Winlink button to a shared Fn row. It does not flash firmware or replace Elecraft programs. Keep a recovery drive. Compatibility with every K4 firmware version is unverified.

## On the K4 screen

The **K4-PAT** heading identifies the Winlink application. **Back** is at the upper left. The yellow **SETUP** key sits at the far right of the mailbox, Logs and Send / Receive headers.

![Winlink Inbox with sample mail, Compose, Logs, Contacts, Telnet and the SETUP key](screenshots/mailbox.png)

Compose messages with attachments from the front USB drive, use the address book or fill out a supported ICS form. Read mail uses a normal subject line and unread mail uses bold. **Front USB** exports and imports mail and logs.

![HF gateways with ARDOP selected, a band filter and a confirmed VFO A dial](screenshots/hf-gateways.png)

The ARDOP and VARA HF lists remember separate bands and gateways. Tap a gateway to tune VFO A. **Propagation** estimates the path by UTC hour. Actual success also depends on the gateway, channel and return path.

These 1024 × 600 captures use sample stations and mail. **Front-panel limitation** — the current header starts 16 pixels from the edge. The physical bezel may obscure parts of the display or make edge controls difficult to tap. A mouse or the HDMI display can help. Physical clearance across all pages, dialogs and keyboards remains unverified.

## Installation

### Prepare the installer

1. Have a USB keyboard, a display that can show the K4 boot menu and a writable SystemRescue USB stick. To make a new one, download [SystemRescue for amd64](https://www.system-rescue.org/Download/) and follow the [USB preparation instructions](https://www.system-rescue.org/Installing-SystemRescue-on-a-USB-memory-stick/). **Creating a new bootable drive erases the selected drive.** Skip that step if your existing stick already boots SystemRescue.
2. Download **[K4-Winlink-Install.zip](https://github.com/worldwidedx/K4-Winlink/releases/download/v0.1.3-beta/K4-Winlink-Install.zip)** and its [checksum](https://github.com/worldwidedx/K4-Winlink/releases/download/v0.1.3-beta/K4-Winlink-Install.zip.sha256). GitHub’s automatically generated source archives lack the prebuilt programs.
3. In the download directory, run `Get-FileHash .\K4-Winlink-Install.zip -Algorithm SHA256` in PowerShell and compare the hash to the checksum file. On Linux, run `sha256sum -c K4-Winlink-Install.zip.sha256`. Stop if the hashes differ.
4. Extract the ZIP to the top level of the SystemRescue drive. You should see **K4-Winlink/Install-K4-Winlink**, **K4-Winlink/payload.zip** and **K4-Winlink/SHA256SUMS**. Leave the inner payload zipped. The folder can sit beside the other K4 installers. Eject the drive.

### Boot and install

1. Close any sessions and shut down the K4 normally. Connect the keyboard, display and installer drive. Use the one-time boot menu to boot SystemRescue from USB.
2. At the rescue console, run

   ```bash
   bash /run/archiso/bootmnt/K4-Winlink/Install-K4-Winlink
   ```

3. Identify the **internal K4 ext4 root partition**. Review the suggested device and the hostname shown after the read-only check. If you are unsure, cancel with **Ctrl+C**.
4. Type the exact **INSTALL** or **UPDATE** confirmation shown with the partition path. Leave the radio powered until the installer reports completion. If a check fails, keep the log and investigate before retrying.
5. Press **Enter** when prompted to reboot. Start from the internal K4 disk and open **Fn → Winlink**. Keep the installer drive for recovery.

The installer creates a locked `k4user` account if missing or reuses a compatible one. Normal Winlink workers run under that account. A confirmed update or removal uses a temporary maintenance job. No SSH login or new administrator service is needed during normal use.

### First connection

1. In **SETUP → Station Setup**, save your Winlink callsign and grid. **Remember Winlink Password** is optional. Anyone operating the radio can use a saved login.
2. For **Internet mail**, choose **Telnet** and review the Outbox before connecting. Telnet traffic is unencrypted.
3. For **HF**, enter the K4’s own Globe password under **Remote Password**. Use **Send / Receive → Check RX**. The radio password and the Winlink account password serve different purposes.
4. In **TX Audio Calibration**, check VFO A and the selected band before starting. **Calibration keys the radio in TEST and can switch an amplifier relay.** Calibrate each band you plan to use.
5. With Internet access, select ARDOP or VARA HF and tap **Refresh RMS list**. Choose a gateway and verify the dial, mode, power and Outbox. **Transmit & connect** starts an RF session even with an empty Outbox.

[Operating guide](OPERATING.md) · [Mailbox, forms and USB backups](UX.md) · [Propagation data and radio requests](PROPAGATION.md)

## Updating an existing installation

**Keep Winlink installed.** Updates preserve mail, logs, saved logins, settings and calibration. For an extra backup, use **Mailbox → Front USB → Export All Messages**, then **Logs → Front USB → Export All Logs**. Backups contain readable messages and attachments.

1. Copy a **newer signed** `K4-Winlink-Install.zip` to the top level of a single-volume FAT32 flash drive. Keep the exact filename and leave the ZIP intact. This drive does not need to be bootable.
2. Finish all sessions. Keep the radio in receive, close other remote audio clients and leave Winlink closed on the other display. Insert the drive in the **front USB port**.
3. Open **Fn → Winlink → SETUP → Update from Front USB**. Tap **Check Again** if needed. Review the installed and proposed versions and the display restart notice.
4. Tap **Install Update**. Keep the radio on and the drive connected. If the display plug-in changes, wait for both displays to return. Otherwise wait for **Update complete**.
5. Reopen **Update from Front USB** to verify the installed version. The check rejects unsigned, altered, older and already installed releases.

### Updating from SystemRescue

If the installed version lacks **Update from Front USB**, extract the new release onto the boot stick, replacing only the previous **K4-Winlink** installer files. Follow the [boot instructions](#boot-and-install). Expect **UPDATE** for an existing installation. If the console offers **INSTALL** unexpectedly, cancel and check the target disk.

## Removal and recovery

- **Interrupted mail session** — use **Recover** with the original callsign before reconnecting. It reconciles the pending mail without starting a new connection.
- **Remove Winlink** — export your data, remove the drive and choose **SETUP → Uninstall Winlink**. Confirmation permanently deletes the app’s internal mail, attachments, logs, contacts, saved logins, preferences and calibrations. The radio’s Globe password and USB exports remain intact.
- **Shared Fn row** — other apps keep their buttons. If Winlink is the last app, choose **Keep Fn Row** or **Remove Fn Row**. Both uninstall Winlink.
- **Remove k4user** — this separate option starts unchecked. FT8, the MIDI mapper and other dependencies protect the account from removal.
- **Display recovery** — boot the SystemRescue stick and run the command below to disable the shared Fn row for **all** custom apps while keeping their data.

```bash
bash /run/archiso/bootmnt/K4-Winlink/Install-K4-Winlink --disable-ui
```

Use `--enable-ui` in place of `--disable-ui` to restore the row, or `--uninstall` for permanent offline removal. An uninstall is unnecessary for a normal update.

## Source and testing

[Build and test instructions](BUILDING.md) · [Installer details](installer/README.md) · [Modem integration](FEASIBILITY.md) · [Third-party notices](LICENSES/NOTICE.md) · [Tagged source](https://github.com/worldwidedx/K4-Winlink/tree/v0.1.3-beta)

The client uses Pat, ardopcf, XaraNext and VOACAPL. Earlier K4 testing confirmed over-the-air ARDOP delivery and two-way VARA HF mail. Telnet was exercised against a local test peer. Fresh SystemRescue installation on a bare radio, a physical front-port upgrade and destructive uninstall remain hardware acceptance checks.
