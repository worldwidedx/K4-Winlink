# Third-party components

The installer carries the upstream notices beside the programs in its payload. The K4 code in this repository integrates the following components.

| Component | Use in K4-Winlink | Notice |
| --- | --- | --- |
| [Pat 1.0.1](https://github.com/la5nta/pat/tree/2ad31e8fc1f1748ac1b00cac9d88da54e3e0efe2) | Winlink mail, gateway directory and protocol engine | [Pat](LICENSE-pat) |
| [ardopcf 1.0.4.1.3](https://github.com/pflarue/ardop/tree/96dec85fc96d7e6d3dd90379fd809ba6cf83b6cc) | ARDOP modem with a K4 audio adapter | [ardopcf](LICENSE-ardopcf), [HIDAPI](LICENSE-hidapi), [zf_log](LICENSE-zf_log), [Reed–Solomon code](rockliff-rrs.txt) |
| [XaraNext 1.3.0](https://code.alvaroedo.io/alvaroemtnez/XaraNext) | Compatible HF modem and K4 CW identification changes | [XaraNext](LICENSE-XaraNext) |
| [VOACAPL 0.7.6](https://deb.debian.org/debian/pool/main/v/voacapl/) | HF path predictions and model data | [VOACAPL](LICENSE-voacapl) |

The monthly solar baseline comes from [SILSO, Royal Observatory of Belgium, Brussels](https://www.sidc.be/SILSO/FORECASTS/KFprediCM.txt). See [forecast sources](../PROPAGATION.md) for the NOAA Space Weather Prediction Center products and how the app uses them.

See [build instructions](../BUILDING.md) for pinned versions, build flags and the local adapters. The K4 supplies the Linux system and Qt runtime. The installer excludes Elecraft firmware, the proprietary VARA Windows installer and private waveform files.
