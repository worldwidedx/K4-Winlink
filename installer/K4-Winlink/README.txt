K4 Winlink  |  @VERSION@  |  ARDOP, VARA HF and Telnet

FIRST INSTALL OR UPGRADE FROM THE DEVELOPMENT BUILD

1. Export any mail and logs you want backed up. Finish sessions, close
   Winlink and shut down the K4. Use a reliable power supply.
2. Use a trusted SystemRescue stick. Extract the K4-Winlink folder to the
   top level. Keep the files together. No FT8 or MIDI installation is needed.
   A stick already prepared with this folder needs no further extraction.
3. Boot the K4 from SystemRescue. At the rescue console run

   bash /run/archiso/bootmnt/K4-Winlink/start

   The longer Install-K4-Winlink command still works. A MIDI mapper
   installer can share this stick in its own K4-Install folder. When
   adding both to a clean radio, install the original mapper first so
   it can create k4user. Winlink can reuse that account.

4. Check the internal K4 disk, partition and hostname. Type the exact
   INSTALL or UPDATE phrase printed on the console. Cancel if uncertain.
   The installer verifies the files and checks any previous installation.
   Updates keep mail, logs, saved logins, settings and calibration.
5. Wait for completion. At the prompt reboot to the internal disk.
   Open Fn > Winlink > SETUP. Configure your station, Winlink account,
   K4 remote password and TX audio calibration before using HF. Calibration
   keys the K4 in TEST and can switch an amplifier relay. See README.md.

The installer reuses a compatible locked k4user or creates one if missing.
It won't repurpose another account. The stock display hosts the Fn button.
Normal app workers run as k4user. No new root daemon or sudo rules are
installed. Only installation, confirmed updates and removal change
protected system files. No firmware is flashed.

FUTURE UPDATES FROM THE FRONT USB PORT

Copy a newer signed K4-Winlink-Install.zip intact to the top level of a
single-volume FAT32 flash drive. Use the exact filename. No extraction
or reboot into SystemRescue is required. Leave the radio idle, finish
sessions, and close Winlink on the other display. Insert the drive.

Open Fn > Winlink > SETUP > Update from Front USB. Check both versions,
then select Install Update. Keep the K4 powered and the drive inserted
until the displays return or the operation finishes. Reopen Winlink to
verify the installed version. The original ZIP can also be extracted on
SystemRescue to refresh the boot installer for that version.

REMOVAL AND RECOVERY

Export important mail and logs first. Remove the drive. SETUP > Uninstall
Winlink permanently deletes Winlink and its local data, including saved
logins and calibration, after confirmation. Other apps, the K4
Globe password and USB exports are kept. If other apps share the custom
Fn row, only the Winlink button is removed. If Winlink is alone you can
keep the empty row or remove it.

Remove k4user is off by default. Select it only to remove the unused
Linux service account and its private group as well. FT8, the MIDI mapper
or other custom Fn apps keep the account. If another dependency is found
at confirmation, removal stops. Retry with Remove k4user unchecked.
Removing the account never requests deletion of a home directory.

For offline removal, append --uninstall to the SystemRescue command.
Answer the separate questions about the Fn row and the account if shown.
Press Enter at either yes/no prompt to keep that item.
For display recovery, --disable-ui disables the shared custom Fn row for
ALL apps without deleting them. Use --enable-ui to turn it back on.
Add --no-reboot to stay at the console. Keep the installer log if a check
fails and investigate the error before making further changes.
