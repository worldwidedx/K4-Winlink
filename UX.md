# K4-Pat touchscreen requirements

The native K4 panel and the Windows practice app share the 1024 × 600 mailbox and log controls. Only the K4 panel uses the live Pat engine. The operator confirmed over-the-air delivery with ARDOP and two-way mail with VARA HF. Front FAT32 drive detection and listing have been verified. Physical write testing remains pending.

## Winlink key and header controls

Tap **Winlink** in the Fn tray to open the mailbox. The mailbox, Logs and Send / Receive headers have a yellow **SETUP** key at the far right, after the mode, callsign and grid. The upper-left **Back** key returns to the previous screen. **Back** and **SETUP** are 54 pixels tall, with 36 pixels above them. The panel leaves at least 22 pixels on both sides and 24 pixels along the bottom for the LCD bezel. Leaving Setup preserves the gateway entry and scroll position without retuning. Back from the mailbox or Logs returns to Fn. **Save** keeps Setup open. Use **Station Setup** for the station identity and Winlink account, **Remote Password** for this app’s copy of the K4 Globe login, and **TX Audio Calibration** for measured per-band K4 TEST levels. When the radio is available in receive, opening Winlink, Setup or calibration selects DATA A without changing the band or dial. Calibration highlights the current band. Tap a different band to recall its frequency, then tap **Calibrate in K4 TEST** to measure. Status updates only read the radio. Practice simulation does not qualify a band. Winlink can be installed without another digital mode app. Both password fields have an inline FT8-style keyboard with **Caps**, **Symbols**, **Space** and **Backspace**. Tap **Show** to check your entry and **Hide** to mask it. Save station and password edits before switching sections.

In **SETUP → VARA HF** or **SETUP → ARDOP**, use **−** and **+** to choose **Maximum call attempts**, then tap **Save**. Each mode stores its own limit of 2–15 calls, including the first. The default is 3. **Review connection** shows the limit before transmitting. With **CW ID** enabled, VARA HF sends your callsign in Morse after the last unanswered call.

**CW ID** is checked by default, including on upgrades. With it enabled, ARDOP follows its digital IDs with your callsign in Morse. **Save** keeps both ARDOP preferences and **Cancel** restores their saved values. When a session ends normally, wait for the final ID and return to receive before leaving the session. The log shows when the digital and Morse transmissions finish. **Abort** remains available during the ID.

**SETUP → VARA HF** controls **CW ID**. It defaults to on and is independent of the ARDOP setting. On normal disconnect the modem sends your base callsign in Morse at 20 WPM. **Review connection** shows the setting.

## K4 Send / Receive

Select **ARDOP** or **VARA HF**. Each mode remembers its own directory, filter, gateway, dial and bandwidth. Tap **Refresh RMS list** while online. A successful refresh returns directly to **HF gateways** with the saved band filter and highlights the saved channel if it is still listed. If the refresh fails, read the error and tap **Done** to return to the previous list. Neither action retunes the radio. VARA HF uses the standard waveform at the selected bandwidth for every gateway.

Tap **All bands** or the current band to see the band keys in place of the gateway list. Choose a band to filter or tap **Cancel** to return to the same position. Drag the station rows to scroll at finger speed. Drag the blue scrollbar for faster movement or tap the track above or below it to move one page with a row of overlap. A drag never selects a gateway.

**Send / Receive** remembers the band filter immediately and the selected gateway after the K4 confirms the dial twice. Opening **Send / Receive** restores the callsign, dial and bandwidth. If that callsign and dial are listed in the saved band filter, Winlink scrolls to the channel. It tunes only if VFO A is already on the same band. Opening the mailbox or changing the band filter alone leaves the dial unchanged. The first time you open a mailbox from an older build, the filter starts on the saved gateway’s band if that channel is still listed.

Tap **Winlink** in Fn on one display at a time. **Compose** saves a draft or queues a message. With the radio in receive and split, XIT and TEST off, tap a gateway to fill in the remote, dial Hz and bandwidth and tune VFO A. Wait for the green **Dial confirmed** message and check DATA A. For a manually entered frequency or a saved channel outside the displayed list, tap **Tune VFO A**.

**SETUP → Station Setup → Remember Winlink Password** saves a masked entry for this callsign when you tap **Save**. Type a replacement or choose **Forget password** and **Save** to remove it. **Cancel** discards pending changes. A callsign change clears the previous login on save. Anyone operating the radio can use a remembered login.

Tapping **ARDOP** or **VARA HF** to change modes highlights the saved gateway if it is in the displayed list. If it is on a different band, tap the highlighted gateway to change bands. Choosing another row by touch or keyboard tunes the new channel. During tuning, a new selection takes priority over an earlier one. **Review connection** only checks the dial. If tuning fails, the gateway screen shows the reason and you can tap the desired row again.

**Check Outbox**, **Check RX**, **Refresh RMS list** and **Recover** never transmit. **Review connection** lists the queue and shows which callsign has a saved login. Use **Use another password** for a one-time override. With no saved password, enter it on the review page and optionally select Remember. **Transmit & connect** can key the radio for both sending and pickup.

Tap **Abort** once to stop an ARDOP or VARA HF session. Winlink finishes saving any mail already exchanged and returns directly to **HF gateways** with the same mode, band filter and station. The return leaves VFO A unchanged. Check the status below the list and verify that the K4 is in receive. Use **Recover** if the save failed. See the [radio instructions and current test limits](README.md).

## Mailbox and Logs

In **Compose**, tap **Keys** beside **To**, **Cc** or **Subject**, or tap **Body keys** for the message. Each opens the same staggered QWERTY keyboard with a number row. Tap **Shift** for one capital or a shifted number symbol. **Caps** keeps letters uppercase for callsigns. Use **Symbols** for punctuation and **Letters** to return. The main layout includes `@`, comma, period and hyphen. **Enter** starts a new message line. Hold **Backspace** to repeat. **Done** applies your edits to the selected field. **Cancel** leaves the field unchanged.

The Inbox shows unread subjects in **bold** and read subjects in regular type. Opening a message marks it read. Scrolling and highlighting leave its status alone. A smaller cyan line below the subject shows the sender, including the `SMTP:` prefix for Internet mail. Messages from older versions have no read history and start unread.

Both screens offer **Front USB** and **Manage** in the action bar. Opening a message offers **Export to Front USB** and **Move to Trash**. Messages with files separate **Save attachment** from **Export message**. The Trash list has a red **Delete All** beside **Manage**. Disable it when empty. A single message in Trash offers **Restore** and **Delete Permanently**. A log item represents one Winlink session with its associated events.

| Action | Mailbox | Logs |
|---|---|---|
| Export to Front USB | One message, current folder or all folders | One session or all completed sessions |
| Import from Front USB | Preview and select individual messages or all messages in a backup | Preview and select individual sessions or all sessions in a backup |
| Delete one | Move the message and its attachments to Trash | Delete the selected session and its events |
| Delete all | Move one folder or all active messages to Trash. Empty Trash separately. | **Delete All Logs** clears all completed Winlink sessions |

## Front USB

In Compose, **Attach** opens the front FAT32 drive. Tap a row, then **Open folder** or **Add file**. **Up one level** navigates within the drive. **Back** returns to the unsaved message. **On K4** lists previously staged files. **Files** displays names and sizes and lets you remove an individual file. A draft holds the file bytes, so the drive is unnecessary for sending. The time estimate uses the raw attachment size at an assumed 500 bit/s, excluding text, overhead, compression and retransmissions. For example, 10,000 bytes takes about 2 min 40 s at that rate. A large-file warning is advisory because the final message size depends on compression.

In a message, **Save attachment** opens a file list. Select one file and tap **Save to USB**. Write and verify a separate file under `K4-Pat/Attachments` without overwriting any earlier copy. The full-message backup remains available through **Export message**.

Use the bundled front-port detection. Show the drive name, free space and a prompt if the drive is missing. Keep dated exports under separate K4-Pat/Messages and K4-Pat/Logs folders. Preserve attachments, message headers, original folder, session timestamps and mode. Exclude credentials and redact authentication data.

Preview counts, duplicates and conflicts before import. Skip identical items, preserve local items on conflict and keep imported Outbox messages in Drafts until explicitly queued. New backups include Inbox read status. Importing an existing message keeps its local read status. Never start a radio session on import.

Verify writes before reporting success. If the disk fills or is removed, retain the originals and report incomplete items. Show when removal is safe. Exports leave the K4 copy intact.

## Deletion

Show the subject or session time when confirming a single deletion. For bulk deletion show the exact scope, count and any unsent messages. **Move All Messages to Trash** covers Inbox, Outbox, Drafts and Sent. Keep existing Trash intact. Preserve the original folder, attachments and read state in the mailbox and USB backups. Restore Outbox items to Drafts so they require explicit queuing. Older Trash items without a known source restore to Inbox. **Trash → Delete All** and **Trash → Manage → Empty Trash** both show a count and require **Delete Permanently**. Both apply only to the contents of Trash. Offer **Export First** and default to **Cancel**. Require a separate confirmation after export. Block deletion of in-use records and defer bulk deletion during transfers or active sessions.

Deleting messages leaves logs intact and vice versa. Local deletion never removes USB backups, server copies, K4-FT8 contacts or radio settings.

## Installation and maintenance

Use the SystemRescue installer for the first installation or to upgrade a development build without maintenance controls. Afterward, **SETUP → Update from Front USB** checks a newer signed `K4-Winlink-Install.zip` on a front FAT32 drive. Leave it zipped at the top level. Check the installed and proposed versions and whether the displays will restart. **Install Update** preserves mail, logs, login details, settings and calibration. **Check Again** rescans the drive. Finish sessions on both displays before making changes.

**SETUP → Uninstall Winlink** deletes the app and its local data after a second confirmation. Export any mail and logs you want to keep. If another custom app shares Fn, only Winlink’s button is removed. If Winlink is alone, **Keep Fn Row** leaves the empty row and **Remove Fn Row** removes it. Both uninstall Winlink. **Cancel** leaves everything in place. USB exports, the radio’s own Globe password and other apps stay in place.

**Remove k4user** is a separate, optional checkbox. Leave it unchecked to retain the Linux account. Select it to remove the unused account and its private group along with Winlink. The checkbox is disabled when FT8, the MIDI mapper or another Fn app needs the account. The final confirmation shows the account choice. If another dependency is detected at removal time, retry with the checkbox cleared.
