# K4-Winlink

**Winlink mail on the Elecraft K4 touchscreen** · First release · **v0.1.4-beta**

[**Download K4-Winlink-Install.zip**](https://github.com/worldwidedx/K4-Winlink/releases/download/v0.1.4-beta/K4-Winlink-Install.zip) · [SHA-256 checksum](https://github.com/worldwidedx/K4-Winlink/releases/download/v0.1.4-beta/K4-Winlink-Install.zip.sha256) · [Release notes](https://github.com/worldwidedx/K4-Winlink/releases/tag/v0.1.4-beta)

Send and receive mail over **ARDOP** or **VARA HF** by radio, or use **Telnet** over the K4’s Internet connection. Pat, both HF modems and the audio bridge run on the K4. You can operate without an external computer, sound card or FT8 installation.

| Start here | How to use the same signed ZIP |
| --- | --- |
| [First installation](#installation) | **Extract** the ZIP to a bootable SystemRescue USB drive. Boot the K4 from it. |
| [Update from Front USB](#updating-an-existing-installation) | Leave the ZIP **intact** at the top level of a single-volume FAT32 drive. Install from Winlink Setup. |
| [Older build without the updater](#updating-from-systemrescue) | Use the extracted folder on SystemRescue and confirm **UPDATE**. |
| Already running **v0.1.4-beta** | You have this build. Go straight to [station setup](#station-setup). |

> **Before you install**
>
> This independent add-on changes files on the internal K4 Linux disk. It adds a display plug-in and a Winlink button to a shared Fn row. It leaves the Elecraft firmware and programs in place. Keep a bootable recovery drive. Compatibility with every K4 firmware version has not been verified.

[Station setup](#station-setup) · [Internet mail](#internet-mail) · [HF setup](#hf-setup) · [Sending over HF](#sending-over-hf) · [Propagation](#propagation) · [Backups](#backups-and-deletion) · [Troubleshooting](#troubleshooting) · [Removal and recovery](#removal-and-recovery)

![K4-PAT mailbox with sample messages and the yellow SETUP button at the upper right](screenshots/mailbox.png)

## Installation

### Download and verify

Use the **K4-Winlink-Install.zip** release asset above. GitHub’s automatic **Source code** archives omit the compiled radio programs. Download the matching `.sha256` file to the same folder. Keep the original filenames.

Run one of these commands in the download folder. On Windows, compare the displayed hash with the value in the checksum file. On Linux, look for **OK**. If verification fails, stop and download both files again.

**Windows PowerShell**

```powershell
Get-FileHash .\K4-Winlink-Install.zip -Algorithm SHA256
Get-Content .\K4-Winlink-Install.zip.sha256
```

**Linux**

```bash
sha256sum -c K4-Winlink-Install.zip.sha256
```

### Prepare the installer

You need a computer to prepare the drive, a USB keyboard, a display that shows the K4 boot menu and a writable SystemRescue USB drive. Installation requires no K4 Linux password, SSH setup or compiler.

**Already have the MIDI and Keyboard Mapper stick?** Reuse it without reformatting. Leave the mapper’s `K4-Install` folder alone and put `K4-Winlink` alongside it. If you plan to install both on a clean radio, install the [original mapper](https://github.com/worldwidedx/K4-MIDI-Keyboard-Mapper/blob/main/K4-Install/offline.py) first. Its installer expects to create `k4user`. Winlink can create the account itself or reuse a compatible one. The mapper is optional.

1. If you already have a working, writable SystemRescue stick, skip to step 3. Otherwise, back up a spare USB drive of at least 2 GB. **Creating the boot drive erases the selected USB drive.**
2. Download the [SystemRescue amd64 ISO](https://www.system-rescue.org/Download/) and verify its checksum. Follow the [official USB instructions](https://www.system-rescue.org/Installing-SystemRescue-on-a-USB-memory-stick/). On Windows, use [Rufus](https://rufus.ie/), select the correct USB drive and ISO, choose **MBR**, **BIOS or UEFI** and **FAT32**, keep the ISO’s volume label and select **ISO Image mode** when prompted. On Linux, use a writable method from the same guide.
3. Extract the complete Winlink ZIP to the top level of the boot drive. Keep the inner `payload.zip` compressed. The `K4-Winlink` folder can sit alongside other K4 installers.
4. Check the folder layout below. If you see an extra `K4-Winlink-Install` folder, move the inner `K4-Winlink` folder to the drive root. Eject the drive.

```text
USB drive/
└── K4-Winlink/
    ├── start
    ├── Install-K4-Winlink
    ├── install.sh
    ├── payload.zip
    ├── SHA256SUMS
    ├── README.txt
    └── other installer files and guides
```

### Boot and install

1. Finish any sessions, save your work and shut down the K4 normally. Connect the keyboard, display and SystemRescue drive.
2. Power on the K4, select the USB drive from the one-time boot menu and start SystemRescue with its default options.
3. At the SystemRescue root console, run this command exactly.

   ```bash
   bash /run/archiso/bootmnt/K4-Winlink/start
   ```

   The longer command `bash /run/archiso/bootmnt/K4-Winlink/Install-K4-Winlink` still works. Both launch the same installer. The mapper’s separate `K4-Install/start` command installs the mapper.

4. Review the disk list. Enter the full path of the **internal K4 ext4 root partition**. The largest eligible partition is a suggestion. Check the selected device and hostname after the installer’s read-only check. Type `q` at the partition prompt or press **Ctrl+C** before confirmation if uncertain.
5. For a new installation, type the complete **INSTALL** phrase shown, including the device path. An existing installation should prompt for **UPDATE**. Stop if the action or disk differs from what you expect.
6. Leave the radio powered until the installer reports completion. On failure, record the log location printed by the installer. Copy a log under `/tmp` before rebooting if you need it.
7. Press **Enter** at the reboot prompt. Boot from the internal K4 disk. Open **Fn → Winlink** and verify the mailbox appears. Keep the boot stick for recovery.

The installer reuses a compatible locked `k4user` account or creates one if missing. Normal Winlink workers use that account. The stock display hosts the plug-in. Confirmed maintenance operations use a temporary job. Winlink adds no permanent administrator service.

## Updating an existing installation

**Keep Winlink installed.** An update preserves mail, logs, contacts, saved logins, preferences and band calibrations. Make a [USB backup](#backups-and-deletion) of important mail and logs first.

1. [Download and verify](#download-and-verify) the newer release. Copy the **unopened** `K4-Winlink-Install.zip` to the root of a single-volume **FAT32** flash drive. Keep the exact name. A renamed copy such as `K4-Winlink-Install (1).zip` will not be found. This drive need not be bootable.
2. Finish sessions and save edits on both displays. Leave the K4 in receive, stop scanning, close other remote audio clients and close Winlink on the other display.
3. Insert the drive in the **front USB port**. Tap **Fn → Winlink → SETUP → Update from Front USB**. Tap **Check Again** if needed.
4. Check the installed and USB versions, signature confirmation and display restart notice. Tap **Install Update**. Leave power on and the drive inserted until the operation completes. This release changes the display plug-in, so both displays restart when upgrading from the prior prerelease.
5. Reopen **Winlink → SETUP → Update from Front USB** and verify **Installed v0.1.4-beta**. The updater rejects modified, unsigned, older and already installed builds.

### Updating from SystemRescue

If Setup has no updater, replace only the previous `K4-Winlink` installer folder on the boot drive with the newly extracted folder. Follow [Boot and install](#boot-and-install). Expect **UPDATE**. If you see **INSTALL**, cancel and check the disk selection.

## Station setup

Open **Fn → Winlink** on one display. **K4-PAT** is the Winlink screen. The LCD and HDMI displays share one mailbox. **Back** is at the upper left. The yellow **SETUP** key is at the far right of the mailbox, Logs and Send / Receive headers.

1. Open **SETUP → Station Setup**. Enter your existing Winlink callsign and a four- or six-character Maidenhead grid.
2. Optionally check **Remember Winlink Password**, enter your **Winlink account password** and tap **Save**. Leave it unchecked to enter the password at connection time. Anyone using the radio can connect with a saved login.
3. Tap **Save** before changing setup sections. **Show** reveals the entry you are typing. To replace a saved password, enter a new one and save. To remove it, tap **Forget password → Save**.

The **K4 Globe password** is a separate radio login for HF audio. Winlink stores its own copy and its own calibrations. Telnet needs only the Winlink login.

## Compose a message

1. Tap **Compose**. Enter a callsign or email address in **To**, add optional **Cc** recipients and enter a subject and message. Separate multiple addresses with commas. Use **Keys**, **Body keys** or a USB keyboard.
2. Optional tools include **Contacts**, **Attach** and **Forms**. **SETUP → Signature** adds text to new messages, replies and forwards.
3. Tap **Save Draft** to finish later or **Queue in Outbox** to prepare for sending. Queuing alone leaves the radio in receive.
4. Review the **entire Outbox** before connecting. A session can send all queued messages. With an empty Outbox you can still pick up mail.

## Internet mail

Tap **Telnet** in the mailbox or on **Send / Receive**. Review the queue, use **Check Outbox**, enter your Winlink password if prompted and tap **Connect via Internet**. Pat connects to `cms.winlink.org` on TCP port 8772. The exchange uses no RF and requires no HF calibration. Telnet message traffic is unencrypted.

After the session, check **Sent**, **Inbox** and **Logs**. Unread subjects are bold. Opening a message marks it read.

## HF setup

### Radio login and calibration

1. Close other K4 remote audio clients. Put the radio in receive with **split, XIT and TEST off**. Opening Winlink or Setup selects **DATA A** on the current VFO A frequency when the radio is available.
2. Open **SETUP → Remote Password**. Enter the K4 remote password from the radio’s **Globe** menu and tap **Save Password**. Return to **Send / Receive** and use **Check RX** to verify login and receiver audio without transmitting. The app connects locally inside the K4.
3. Open **SETUP → TX Audio Calibration**. The current band is highlighted. To calibrate another band, tap it and verify the recalled VFO A frequency. Check the intended transmit power and audio configuration.
4. **Calibration keys the K4 in TEST and may switch an external amplifier relay.** Check your station before tapping **Calibrate in K4 TEST**. Wait for the saved result and verify the K4 returns to receive. **Stop** cancels the measurement. **Practice simulation** does not save a calibration.
5. Repeat for each band you plan to use. The TEST tone targets 6–7 ALC bars. This target applies to calibration only. Recalibrate if the audio settings change or the review screen requests it.

### ARDOP and VARA HF

Open **SETUP → ARDOP** or **SETUP → VARA HF**. Each mode saves its own settings.

- **Maximum call attempts** counts the first call. Use **−** or **+** to choose 2–15 calls. The default is **3**. Calling stops when the gateway answers. The limit does not affect data retries during an established link.
- **CW ID** defaults to on. ARDOP follows digital station IDs with Morse. VARA HF sends your base callsign at 20 WPM after a normal disconnect or the final unanswered call. That last Morse transmission is separate from the call count.
- Tap **Save** to keep changes or **Cancel** to restore the saved settings. The review screen shows the call limit before you transmit.

![VARA HF setup with a maximum of three calls and CW ID enabled](screenshots/vara-setup.png)

The bundled XaraNext modem uses the standard VARA HF waveform at 500, 2300 or 2750 Hz with unregistered speed limits. No Windows VARA installation, table import or separate waveform selection is required.

## Sending over HF

1. Open **Send / Receive**. Choose **ARDOP** or **VARA HF**. While online, tap **Refresh RMS list** once for each mode you plan to use. Each mode keeps its own gateway directory, band filter, favorites and last confirmed channel. Saved directories work offline.
2. Choose a band and tap a gateway. Winlink tunes **VFO A** to its dial frequency. Wait for **Dial confirmed**. Changing the filter alone leaves the dial alone. Reopening the list or switching modes can restore a saved gateway on the current band. Tap the desired row explicitly to change bands.
3. Without a directory, enter the gateway callsign, **dial frequency in Hz** and bandwidth, then tap **Tune VFO A**. Use the gateway’s published dial setting. **Star** saves a selected channel. **Favorites** narrows the list and **Show all** removes that filter.
4. Tap **Check Outbox** to validate queued mail without transmitting. Choose **Review connection**, confirm the gateway, dial, DATA A mode, bandwidth, transmit power, call limit and queue. Enter your Winlink password if prompted. Listen for a clear channel.
5. **Transmit & connect starts an RF session even with an empty Outbox.** Let the session and any final CW ID finish. **Abort** stops the session and returns to the gateway list after mailbox cleanup.
6. Verify the radio is back in receive. Check **Sent**, **Inbox**, any remaining **Outbox** items and **Logs**. A modem handshake alone does not confirm mail delivery.

![HF gateways with the band filter, path estimates, dial and review controls](screenshots/hf-gateways.png)

## Propagation

Tap **Propagation** on the gateway screen to see the next 24 hours. A tile such as **02Z 98%** means a modeled path score of 98% for the hour starting at **02:00 UTC**. The score helps compare paths. It cannot predict whether a gateway is listening or whether a login will succeed.

- Tap an hour to preview the list at that time. **Now** returns to the current hour. **Path %** ranks the gateways by score. **Distance** restores the usual order.
- By default, green means 75–100%, yellow 40–74% and red below 40%. A gray dash means an estimate is unavailable. **ABS** flags current absorption risk.
- **Online** — tap **Update via Internet** for a manual refresh. **SETUP → Propagation → Auto internet updates** checks for due updates when you view the gateway list. The power, antenna and noise settings affect the model only.
- **Over the air** — choose **WWV via radio** or **3-day via radio**, review the generated request and tap **Queue in Outbox**. Send it during a normal session, then reconnect later for the reply. Winlink processes matching valid SERVICE replies automatically. Use **Keep in Inbox** to retain a copy.
- The writable cache is limited to 4 MiB. **SETUP → Propagation → Clear propagation cache → Confirm clear** removes disposable forecasts and keeps your mail, settings and saved directories.

## Attachments and forms

- **Send a file** — insert a single-volume FAT32 drive in the front port. In Compose, tap **Attach**, open the folder, select the file and tap **Add file**. Review or remove files with **Files**. The editor allows up to five attachments of 1 MiB each. Keep HF attachments small. The compressed message can still exceed Winlink’s message limit.
- **Save a received file** — open the message and tap **Save attachment**. Select the file, tap **Save to USB** and wait for the safe removal notice. Find the file under `K4-Pat/Attachments`.
- **Send a form** — choose **Compose → Forms**. Select ICS 213, 213RR, 214, 205 or Form 309. Complete the pages, tap **Use form**, review the text and recipients, then queue it. The XML occupies one attachment slot. Reopen **Forms** to edit its fields. Recognized ICS 213 messages offer **213 Reply**.

## Backups and deletion

| Task | On the K4 |
| --- | --- |
| Back up mail and logs | Insert a writable FAT32 drive in front. Use **Mailbox → Front USB → Export All Messages** and separately **Logs → Front USB → Export All Logs**. Wait for verification and safe removal. |
| Restore a backup | From the matching **Front USB** page, select a dated backup, tap **Preview Import**, then **Import Selected** or **Import All**. Duplicate or conflicting records are skipped. Restored Outbox messages go to Drafts for review. |
| Remove messages | Open one and tap **Move to Trash**, or use **Manage** for a folder or all active mail. Open a trashed message to restore it or delete it permanently. **Trash → Delete All → Delete Permanently** empties Trash. |
| Remove logs | Open a log and tap **Delete**, or choose **Logs → Manage → Delete All Logs** and confirm. Deleted logs cannot be restored from Trash. |

USB backups in `K4-Pat/Messages` and `K4-Pat/Logs` contain readable data. Protect the drive. These exports cover mail, attachments and logs. They do not back up credentials, contacts, calibration or station preferences.

## Troubleshooting

| Symptom | What to check |
| --- | --- |
| Installer command cannot be found | Check that the boot drive contains `K4-Winlink/start` and `K4-Winlink/Install-K4-Winlink` under its root. Extract the release asset, keeping the inner payload zipped. |
| Winlink is missing from Fn | Check that the K4 booted from the internal disk and that the installer reported success. Check whether the shared Fn row was disabled during recovery. |
| Mailbox in use | Save your work and exit Winlink on the other display. |
| **Check RX** fails | Recheck the **K4 Globe** password, close other remote audio sessions and retry in receive. |
| **Transmit & connect** is disabled | Read the reason on Review. Verify the Winlink password, saved Globe login, DATA A, matching VFO A dial, current band calibration, split, XIT and TEST. Retap the gateway to tune. |
| Secure login failed after a handshake | Check the **Winlink account** callsign and password. Try **Use another password** on Review. Replace the saved login in Station Setup if needed. |
| Recover the last session | Use **Recover** under Send / Receive or Telnet with the original callsign. It reconciles sent and received mail without making a new connection. Check the Outbox before trying again. If PTT release was unconfirmed, verify receive on the radio immediately. |
| USB update rejected | Check the front port, FAT32 format, exact filename, signature and version. Download the original ZIP again if it was extracted, modified or recompressed. Use **Check Again**. |

## Removal and recovery

**To uninstall**, export any mail and logs you need, remove the USB drive and close Winlink on the other display. Choose **SETUP → Uninstall Winlink**. Review the warning before tapping **Yes, Uninstall Winlink**.

- If other apps use the custom Fn row, **Remove Winlink** removes only Winlink’s button from the row. Other apps keep their buttons.
- If Winlink is the last custom app, choose **Keep Fn Row** or **Remove Fn Row**. Both choices permanently uninstall Winlink.
- **Remove k4user** starts unchecked. Leave it unchecked to retain the account. The option is disabled when another app or service needs it or the installer cannot verify removal is safe.

**Uninstall permanently deletes local Winlink mail, attachments, logs, contacts, saved logins, settings and calibration.** The K4’s own Globe password and USB exports stay intact.

**If the displays fail to start**, boot the SystemRescue stick and run the following command. Confirm the correct partition. This disables the shared Fn row for **all custom apps** and preserves their data.

```bash
bash /run/archiso/bootmnt/K4-Winlink/start --disable-ui
```

Use `--enable-ui` in place of `--disable-ui` to restore the row. Use `--uninstall` for permanent offline removal. Follow the console prompts and reboot to the internal disk.

## Release validation and further reading

The v0.1.4-beta application was installed on a K4 over SSH. Both display processes loaded it, and the existing Winlink data and other Fn registrations were preserved. The new VARA HF call limits, final CW ID and two-way mail exchange were tested with simulated radio audio. Earlier K4 testing confirmed over-the-air ARDOP delivery and two-way VARA HF mail. The screenshots use sample accounts and mail.

First installation on a bare radio, an actual upgrade through the front USB port, permanent removal and physical bezel clearance still need hardware verification. The software tests check control geometry offscreen.

[Operating guide](OPERATING.md) · [Mailbox and USB reference](UX.md) · [Propagation details](PROPAGATION.md) · [Installer details](installer/README.md) · [Build and tests](BUILDING.md) · [Modem integration](FEASIBILITY.md) · [Third-party notices](LICENSES/NOTICE.md) · [Tagged source](https://github.com/worldwidedx/K4-Winlink/tree/v0.1.4-beta)
