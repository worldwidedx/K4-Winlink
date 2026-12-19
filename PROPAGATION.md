# HF gateway forecasts on the K4

## Choosing a channel

Open **Winlink → Send / Receive** and choose **ARDOP** or **VARA HF**. Forecasts work offline with a saved directory, a valid station grid, the K4 UTC clock and a solar prediction for the month. Use **Refresh RMS list** in each mode to populate locations on older installations. Manual entries and channels without usable coordinates remain available.

| Indicator | Default meaning |
|---|---|
| Green | 75–100% |
| Yellow | 40–74% |
| Red | 0–39% |
| Gray dash | Awaiting a result or missing model inputs |
| ABS | Current absorption risk along this path at this frequency |

The hour in the gateway heading is UTC. Open **Propagation** for the next 24 hours and the strongest modeled hour for the saved channel. Touch an hour to preview it across the list. Use **Now** to return to the current hour. **Path %** puts higher estimates first. Results arrive in batches so the rows stay still while you scroll. Tap **Path %** again after a batch finishes to update the order. Choose **Propagation → Distance** to restore the directory order.

Changing the hour, sorting, opening forecasts, downloading updates and queuing a bulletin leave the radio alone. Opening Send / Receive or changing modes can still restore a saved dial. Tapping a gateway still tunes VFO A. Forecasts never inhibit a connection.

## Reading the estimate

A monthly baseline of 75% means VOACAP expects the outbound path to meet the reference signal level on about three quarters of the days in the modeled month at that UTC hour. [VOACAP circuit reliability (REL)](https://www.voacap.com/2023/documents/VOACAP_Online_User_Manual_16_July_2024.pdf#page=23) is rounded to the nearest percentage point. Gateway availability, interference, modem negotiation, the return path and authentication can all change the result of a particular connection. Winlink collects no per-station success history for these estimates.

Tap **Fn → Winlink → SETUP → Propagation** to adjust the forecast settings. The shared reference starts at 50 W at the antenna, a half-wave dipole a quarter wavelength high with a 90° reference azimuth, an isotropic receiving antenna, residential noise and a 20 dB-Hz signal requirement. Change the assumed power, antenna, noise or color thresholds and save. These settings have no effect on transmitter power or modem configuration. The same reference applies to ARDOP and both VARA HF waveforms.

[VOACAPL 0.7.6](https://github.com/jawatson/voacapl) runs locally using method 30 and CCIR coefficients. The calculation uses Maidenhead grid centers and RF center frequency. CAT continues to use the original dial. The worker groups up to eleven frequencies per destination grid and uses the current and following UTC months as needed.

### Storm adjustment

When the [NOAA regional forecast](https://services.swpc.noaa.gov/text/3-day-solar-geomag-predictions.txt) covers the chosen UTC day, **Path %** is a planning score. Multiply the hourly VOACAP baseline by the forecast chance of a day without a regional storm. For example, if the two storm categories (minor and major/severe) are 5% and 1%, the remaining fraction is 94%. A 93% baseline scores 87% after rounding. Colors, sorting, best hour and all hourly values use the same score. The Propagation screen shows the baseline and the daily adjustment. This conservative ranking rule has no calibration against actual logins. Monthly reliability already includes typical variability, and a daily storm probability cannot tell you exactly when a storm will affect the link.

The app estimates magnetic latitude from the [NOAA WMM2025 centered dipole pole](https://www.ncei.noaa.gov/products/wandering-geomagnetic-poles). A route uses high-latitude predictions if the short great-circle path reaches 60° north or south in magnetic latitude. Other routes use the middle-latitude forecast as a proxy. This boundary is an app assumption. Each hour uses its own UTC date. When the report expires the monthly percentage returns. Only the original monthly values are cached for each path.

## Updates and offline use

The bundled [SILSO monthly sunspot forecast](https://www.sidc.be/SILSO/FORECASTS/KFprediCM.txt) from the Royal Observatory of Belgium covers June 2026 through November 2027. A successful online update extends available coverage. Missing months show a dash. The model uses [smoothed sunspot numbers](https://www.voacap.com/2023/understanding/choosingssn.html). Regional three-hour K, predicted planetary A and predicted solar flux appear alongside the storm risk. They stay distinct from WWV observations and planetary Kp. They do not contribute a second correction.

**Update via Internet** checks all five public feeds over HTTPS. With **Auto internet updates** enabled, viewing the gateway list checks for due updates after local estimates. The downloads use fixed public URLs without sending your grid, password or selected gateway. Failed downloads preserve valid data. Turn off automatic updates for radio-only use.

| Product | Automatic check interval | Retention |
|---|---|---|
| SILSO monthly table | Seven days | Current month and up to twelve future months |
| [NOAA WWV](https://services.swpc.noaa.gov/text/wwv.txt) | One hour | SFI, A and Kp become stale after six hours and expire at 24 hours |
| [NOAA regional three-day forecast](https://services.swpc.noaa.gov/text/3-day-solar-geomag-predictions.txt) | Three hours | Each day expires at the following UTC midnight |
| [NOAA three-day outlook](https://services.swpc.noaa.gov/text/3-day-forecast.txt) | Three hours | Expired Kp intervals drop out. The panel shows up to eight upcoming three-hour values |
| [NOAA D-region absorption](https://services.swpc.noaa.gov/text/drap_global_frequencies.txt) | Ten minutes | Expires in 15 minutes. ABS applies only to the current hour |

Winlink can also retain a time-stamped solar flux value from a recognized RMS greeting. Only the number and timestamp enter the cache.

## Requesting a bulletin over Winlink

1. Choose **Propagation → WWV via radio** or **3-day via radio**. Check the message to `INQUIRY@winlink.org` with subject `REQUEST` and body `PROP_WWV` or `PROP_3DAY`.
2. **Queue in Outbox** creates the request. Review the entire Outbox before sending through a gateway connected to CMS. Reconnect later to collect mail. No automatic RF retries occur.
3. A matching, valid service reply to an outstanding app request updates the forecast cache. Choose **Keep in Inbox** to save a permanent copy of the available reports. Ambiguous, malformed, older and unrequested messages stay in the normal mail flow. An unanswered request stops blocking a new request after 24 hours.

The [Winlink FAQ](https://winlink.org/sites/default/files/download/wl2k_faq_20230311.pdf#page=46) describes the request format. The [Pat catalog script](https://github.com/km4ack/pi-scripts/blob/master/catalog) lists the product IDs. The parser was verified against an actual HF SERVICE response to PROP_3DAY. The subject used INQUIRY followed by a dash and the NOAA regional product URL. The worker matches known product URLs without following email links. Real WWV reply formatting still needs an over-the-air check.

## Space and cleanup

Both modes share one private directory at `/var/local/k4-pat/engine/propagation`. A low-priority worker runs as `k4user` without a new service. It prunes expired data on startup, hourly while the app is open and during forecast operations. It invalidates paths when a profile or monthly sunspot input changes and drops obsolete channel keys when the lists are recalculated. The worker removes abandoned scratch files on the next run.

The writable forecast budget is **4 MiB** including the active and replacement snapshots (up to 1,700 KiB each), one bounded model output (384 KiB) and space for the input and filesystem overhead. Downloads are bounded in memory. A file lock serializes workers. A replacement is flushed and atomically renamed. Old path tables can be recomputed. The cache accumulates no dated archives.

**SETUP → Propagation → Clear propagation cache → Confirm clear** removes disposable forecasts and cached bulletins. It preserves the bundled baseline, station settings, queued requests, mailbox, logs, credentials, RMS lists, calibration and recovery state.

## Build and checks

After the base toolchain build, run `bash build-propagation.sh` in the WSL build environment to rebuild the checksum-pinned model and coefficient files. Run `bash ui/build-k4.sh` to build the panel and regenerate the manifest. Run `python3 -B -m unittest -v test_propagation` with qemu-x86_64 available for the reference calculation. The K4 offscreen test uses the sandbox mailbox and a temporary cache, simulated session controls and the actual K4 model.
