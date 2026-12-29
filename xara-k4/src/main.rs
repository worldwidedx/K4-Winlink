//! HF-only XaraNext host. Pat owns the loopback TNC connection. Only the
//! guarded K4 bridge can key, pace, drain and release the transmitter.
use std::collections::VecDeque;
use std::env;
use std::fs::File;
use std::io::{self, Read, Write};
use std::os::fd::FromRawFd;
use std::path::Path;
use xara::audio::{self, Audio, BLOCK, ratematch::Queue};
use xara::keying::{self, Choice};
use xara::resample::Resampler;
use xara::station::{Modem, Options, hf::Station};
use xara::tnc::Tnc;
use xara_arq::hf::session::Config;
use xara_host::server::Host;
use xara_phy::hf::level::Bandwidth;

struct K4 {
    fd: File,
    rx: Resampler,
    tx: Resampler,
    samples: VecDeque<i16>,
    keyed: bool,
}

impl K4 {
    fn open() -> io::Result<Self> {
        let fd: i32 = env::var("K4_AUDIO_FD")
            .ok()
            .and_then(|s| s.parse().ok())
            .filter(|&n| n >= 3)
            .ok_or_else(|| io::Error::other("missing K4 socket"))?;
        Ok(Self {
            // The launcher passes ownership of just its socketpair endpoint.
            fd: unsafe { File::from_raw_fd(fd) },
            rx: Resampler::new(12000., 48000.).map_err(io::Error::other)?,
            tx: Resampler::new(48000., 12000.).map_err(io::Error::other)?,
            samples: VecDeque::new(),
            keyed: false,
        })
    }

    fn notify(&mut self, packet: &[u8]) -> io::Result<()> {
        if self.fd.write(packet)? != packet.len() {
            return Err(io::Error::other("short K4 write"));
        }
        Ok(())
    }

    fn exchange(&mut self, packet: &[u8]) -> io::Result<()> {
        self.notify(packet)?;
        let mut buf = [0; 482];
        loop {
            match self.fd.read(&mut buf)? {
                1 if buf[0] == b'A' => return Ok(()),
                481 if buf[0] == b'R' && packet == b"K" => continue,
                _ => return Err(io::Error::other("K4 acknowledgement missing")),
            }
        }
    }

    fn send(&mut self, out: &[f64]) -> io::Result<()> {
        if out.is_empty() {
            return Ok(());
        }
        let mut packet = Vec::with_capacity(out.len() * 2 + 1);
        packet.push(b'D');
        for &v in out {
            packet.extend(audio::quantize(v).to_le_bytes());
        }
        self.exchange(&packet)
    }

    fn key(&mut self) -> io::Result<()> {
        self.exchange(b"K")?;
        self.keyed = true;
        self.samples.clear();
        // Clear the RX filter without delaying capture when the peer replies.
        self.rx.process(&[0.; 128]);
        Ok(())
    }

    fn release(&mut self) -> io::Result<()> {
        let tail = self.tx.flush();
        self.send(&tail)?;
        self.exchange(b"U")?;
        self.keyed = false;
        Ok(())
    }
}

impl Audio for K4 {
    fn read(&mut self, block: &mut [i16]) -> io::Result<()> {
        // During TX the bridge's acknowledged 20 ms playout frames provide
        // the clock. Waiting for RF capture here would deadlock half duplex.
        if self.keyed {
            block.fill(0);
            return Ok(());
        }
        while self.samples.len() < block.len() {
            let mut buf = [0; 482];
            if self.fd.read(&mut buf)? != 481 || buf[0] != b'R' {
                return Err(io::Error::other("missing K4 RX frame"));
            }
            let pcm: Vec<_> = buf[1..481]
                .chunks_exact(2)
                .map(|v| audio::sample(i16::from_le_bytes([v[0], v[1]])))
                .collect();
            self.samples
                .extend(self.rx.process(&pcm).into_iter().map(audio::quantize));
        }
        for v in block {
            *v = self.samples.pop_front().unwrap();
        }
        Ok(())
    }
    fn write(&mut self, block: &[i16]) -> io::Result<()> {
        if !self.keyed {
            return Err(io::Error::other("unkeyed K4 audio"));
        }
        let pcm: Vec<_> = block.iter().copied().map(audio::sample).collect();
        let out = self.tx.process(&pcm);
        self.send(&out)
    }
    fn queued(&mut self) -> io::Result<Option<Queue>> {
        Ok(None)
    }
    fn backlog(&mut self) -> io::Result<Option<usize>> {
        Ok(Some(self.samples.len()))
    }
    fn path(&mut self) -> io::Result<audio::Path> {
        Ok(audio::Path {
            capture: Some(2 * BLOCK),
            out: 2 * BLOCK,
            ..Default::default()
        })
    }
}

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let argv: Vec<_> = env::args().collect();
    let [_, port, call, bw, wave, dir, attempts] = argv.as_slice() else {
        return Err("invalid arguments".into());
    };
    let attempts = attempts.parse::<u32>()?;
    if !(2..=15).contains(&attempts) {
        return Err("invalid call limit".into());
    }
    let bw = Bandwidth::ALL
        .into_iter()
        .find(|b| b.hz().to_string() == *bw)
        .ok_or("invalid bandwidth")?;
    let selection = match wave.as_str() {
        "Legacy" => Choice::Legacy,
        "2027" => Choice::Y2027,
        _ => return Err("resolve waveform before starting modem".into()),
    };
    let tables = (selection == Choice::Y2027).then_some(Path::new(dir));
    if keying::select(tables, selection)? != tables.is_some() {
        return Err("waveform unavailable".into());
    }
    let mut k4 = K4::open()?;
    let path = k4.path()?;
    let lag = path.capture.unwrap_or(0) as i64;
    let opts = Options {
        tx_latency: lag + path.out as i64,
        rx_lag: lag,
        ptt_tail: 7200,
        ..Default::default()
    };
    let mut cfg = Config::new(bw, call);
    // The K4 defaults to ID on for every callsign. Pat sets CWID before CONNECT.
    cfg.cwid = true;
    cfg.host.registered = false;
    // HF Calling counts the initial request toward this limit.
    cfg.host.retries = attempts;
    let station = Station::new(cfg, opts);
    let mut tnc = Tnc::new(station, Host::bind("127.0.0.1", port.parse()?)?);
    k4.notify(b"B")?;
    let mut rx = [0; BLOCK];
    let mut out = [0.; BLOCK];
    let mut active = false;
    loop {
        k4.read(&mut rx)?;
        tnc.process(&rx.map(audio::sample), &mut out);
        if tnc.keyed() && !k4.keyed {
            k4.key()?;
        }
        if k4.keyed {
            k4.write(&out.map(audio::quantize))?;
            if !tnc.keyed() {
                k4.release()?;
            }
        }
        let busy = k4.keyed || !tnc.station().idle();
        if active && !busy {
            k4.notify(b"V")?;
        }
        active = busy;
    }
}
