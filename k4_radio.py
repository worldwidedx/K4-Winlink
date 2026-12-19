"""Local K4 transport, CAT readback and TEST metering for Winlink.
Adapted from our K4-FT8 receiver. No decoder, daemon or external state.
"""
import array
import asyncio
import contextlib
import datetime
import json
import math
import os
import re
import socket
import struct
import tempfile
import time
from pathlib import Path

from bridge import packet, read_frame

FRAME = 240
RATE = 12000
MIN_GAIN = 1 / 32768
MAX_GAIN = .5
STATE_KEYS = ("FA", "MD", "DT", "FT", "TS", "TQ", "XT", "MG", "CP", "LI", "TE")
BANDS = ((1800000, 2000000, "160m"), (3500000, 4000000, "80m"), (5250000, 5450000, "60m"),
         (7000000, 7300000, "40m"), (10100000, 10150000, "30m"), (14000000, 14350000, "20m"),
         (18068000, 18168000, "17m"), (21000000, 21450000, "15m"), (24890000, 24990000, "12m"),
         (28000000, 29700000, "10m"), (50000000, 54000000, "6m"))

class LoginRejected(Exception):
    def __init__(self):
        super().__init__("K4 login rejected. Check Setup → Remote Password.")


class Fault(RuntimeError):
    pass


def band_for(freq):
    return next((name for lo, hi, name in BANDS if lo <= freq <= hi), "")


def require(condition, detail):
    if not condition:
        raise Fault(detail)


def write_json(path, value):
    f = tempfile.NamedTemporaryFile(dir=str(path.parent), prefix=".k4-pat-json-", delete=False)
    tmppath = Path(f.name)
    try:
        with f:
            f.write(json.dumps(value, allow_nan=False).encode("ascii"))
            f.flush()
            os.fsync(f.fileno())
        os.replace(str(tmppath), str(path))
    finally:
        if tmppath.exists():
            tmppath.unlink()


def cat_packet(cmd):
    return packet(bytes(3) + cmd.encode("ascii"))


def frame_packet(pcm, seq, gain, previous):
    # EM1 uses coincident L/R S16LE. Smooth gain changes over five ms.
    stereo = array.array("h")
    for i, sample in enumerate(pcm):
        value = round(sample * (previous + (gain - previous) * min(1., (i + 1) / 60)))
        stereo.extend((value, value))
    assert len(stereo) == FRAME * 2
    return packet(struct.pack("<BBBBHB", 1, 1, seq % 256, 1, FRAME, 0) + stereo.tobytes())


def cat_field(field):
    # IF[f]*****+yyyyrx*00tm...; trailing fixed space may already be stripped.
    if field.startswith("IF") and len(field) in (36, 37) and field[28] in "01":
        return "IF", field[28]
    if re.fullmatch(r"[A-Z]{2}[+0-9-]{1,32}", field):
        return field[:2], field[2:]
    return "", ""


async def poll_cat(reader, writer, keys, prefix=""):
    values = {}
    async def collect():
        writer.write((prefix + "".join(key + ";" for key in keys)).encode("ascii"))
        await writer.drain()
        while len(values) != len(keys):
            field = (await reader.readuntil(b";")).decode("ascii").strip().rstrip(";")
            key, value = cat_field(field)
            if key in keys:
                values[key] = value
        return values
    try:
        return await asyncio.wait_for(collect(), .9)
    except (asyncio.TimeoutError, OSError, EOFError, ValueError) as error:
        missing = ", ".join(k for k in keys if k not in values)
        raise Fault("No fresh K4 CAT readback for " + missing) from error


async def raw_cat(keys, prefix=""):
    reader, writer = await asyncio.wait_for(asyncio.open_connection("127.0.0.1", 9200), .9)
    try:
        return await poll_cat(reader, writer, keys, prefix)
    finally:
        writer.close()


async def confirm_test(target, prefix="", query=None):
    deadline = time.monotonic() + 2.5
    while True:
        actual = (await (query or raw_cat)(("TS",), prefix))["TS"]
        if actual == target:
            return
        require(time.monotonic() < deadline, "K4 returned TS" + actual + "; expected TS" + target)
        prefix = ""
        await asyncio.sleep(.05)


async def receive_confirmed(query=None, owner=None):
    consecutive = 0
    # TQ includes the K4 S-meter holdoff after RX. Allow that and remote
    # playback to settle before resorting to a different client's RX command.
    deadline = time.monotonic() + 1.5
    while time.monotonic() < deadline:
        reading = await (query or raw_cat)(("TQ",))
        idle = reading["TQ"] == "0" and (owner is None or (await owner())["TQ"] == "0")
        consecutive = consecutive + 1 if idle else 0
        if consecutive == 2:
            return
        await asyncio.sleep(.10)
    raise Fault("Receive was not confirmed. Check the K4 front panel.")


class Ownership:
    """Keep unresolved PTT or TEST changes across sessions until restored."""
    def __init__(self, root):
        self.path = root / "live-ptt-owner.json"
        self.flag = {"keyed": False, "restore_test": False}

    def set(self, **changes):
        self.flag.update(changes)
        if any(self.flag.values()):
            write_json(self.path, self.flag)
        elif self.path.exists():
            self.path.unlink()

    async def recover(self, radio=None):
        if not self.path.exists():
            return
        flags = json.loads(self.path.read_text())
        require(isinstance(flags, dict) and set(flags) == set(self.flag)
                and all(isinstance(v, bool) for v in flags.values()), "Invalid TX ownership record")
        self.flag = flags
        query = radio.cross if radio is not None else raw_cat
        if flags["keyed"]:
            released = False
            # Release PTT on its owning connection. The second client only
            # observes this normal release, as the K4 arbitrates PTT by source.
            if radio is not None:
                with contextlib.suppress(OSError, EOFError, ValueError, Fault, asyncio.TimeoutError):
                    await radio.command("RX;TM0;")
                    await receive_confirmed(query, radio.owner_state)
                    released = True
            if not released:
                # Independent release survives loss of the audio owner or daemon.
                query = raw_cat
                for attempt in range(3):
                    try:
                        await query(("TQ",), "RX;")
                        await receive_confirmed(query)
                        if radio is not None:
                            try:
                                owner = await radio.owner_state()
                            except (OSError, EOFError, ValueError, Fault, asyncio.TimeoutError):
                                owner = None
                            require(owner is None or owner["TQ"] == "0", "Audio owner still reports transmit")
                        break
                    except (OSError, asyncio.TimeoutError, EOFError, Fault):
                        if attempt == 2:
                            raise
            self.set(keyed=False)
        if self.flag["restore_test"]:
            try:
                await receive_confirmed(query)
                await confirm_test("0", "TS0;", query)
            except (Fault, OSError, EOFError, asyncio.TimeoutError):
                if query is raw_cat:
                    raise
                await receive_confirmed()
                await confirm_test("0", "TS0;")
            self.set(restore_test=False)


class Radio:
    def __init__(self, root):
        self.root = root
        self.writer = self.reader_task = None
        self.format_time = 0.
        self.seq = 0
        self.meters = []
        self.dial = 0
        self.cross_writer = None
        self.cross_lock = asyncio.Lock()
        self.owner_lock = asyncio.Lock()
        self.pending = None
        self.inhibit = None
        self.test_status = None
        self.error_code = None
        self.publish = None

    async def connect_audio(self, auth, publish):
        """Authenticate once per decoder session, before any operation may borrow it."""
        self.publish = publish
        reader, self.writer = await asyncio.wait_for(asyncio.open_connection("127.0.0.1", 9205), 2)
        self.writer.get_extra_info("socket").setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        self.writer.write(auth)
        await self.writer.drain()
        try:
            await asyncio.wait_for(read_frame(reader), 3)
        except (EOFError, ValueError) as error:
            raise LoginRejected() from error
        self.reader_task = asyncio.ensure_future(self.read(reader))
        # Match the K4 remote client's login. RDY starts the state dump before
        # separate requests select the audio format and latency for this socket.
        for cmd in ("RDY;", "K41;", "ER1;", "EM1;", "SL0;", "AI2;"):
            await self.command(cmd)
        until = time.monotonic() + 3
        while not self.format_time:
            self.check()
            require(time.monotonic() < until, "K4 did not confirm the 12 kHz PCM16 audio link")
            await asyncio.sleep(.025)

    async def open(self):
        """Attach an operation to the active receiver without restarting audio."""
        self.check()
        require(time.monotonic() - self.format_time < 1.5, "Wait for fresh K4 receiver audio")
        self.error_code = None
        self.meters.clear()
        # Keep the independent CAT socket alive for the entire PTT operation.
        self.cross_reader, self.cross_writer = await asyncio.wait_for(asyncio.open_connection("127.0.0.1", 9200), .9)
        self.check()
        require(self.publish is not None, "Receiver 9205 connection lost")

    async def read(self, reader):
        while True:
            payload = await read_frame(reader)
            if payload[0] == 1:
                valid = len(payload) == 7 + 4 * FRAME and payload[1] == 1 and payload[3:7] == bytes((1, 240, 0, 0))
                if valid:
                    self.format_time = time.monotonic()
                    if self.publish:
                        self.publish(payload)
                elif self.format_time:
                    raise Fault("K4 PCM format changed on the transmit connection")
            elif payload[0] == 0:
                for field in payload[3:].split(b";"):
                    field = field.strip()
                    if self.publish and re.fullmatch(rb"FA[0-9]{1,11}", field):
                        self.publish(bytes(3) + field + b";")
                    if field in (b"TS0", b"TS1"):
                        self.test_status = field[-1:].decode("ascii")
                    if field in (b"IN0", b"IN1"):
                        self.inhibit = int(field[-1:])
                    if re.fullmatch(rb"ER[0-9]{2}(:.*)?", field):
                        self.error_code = field[:4].decode("ascii")
                    if self.pending is not None:
                        keys, found, ready = self.pending
                        k, v = cat_field(field.decode("ascii", "replace"))
                        if k in keys:
                            found[k] = v
                            if "TQ" in found and "TS" in found:
                                ready.set()
                    if field.startswith(b"TM") and field not in (b"TM0", b"TM1"):
                        require(re.fullmatch(rb"TM[0-9]{12}", field), "Invalid TX meter readback")
                        self.meters.append((time.monotonic(), *(int(field[i:i+3]) for i in (2, 5, 8))))
                        self.meters = self.meters[-128:]

    def check(self):
        if self.reader_task is None or self.reader_task.done():
            if self.reader_task is not None:
                self.reader_task.result()
            raise Fault("9205 transmit audio link disconnected")

    async def send(self, data):
        self.check()
        require(self.writer.transport.get_write_buffer_size() < 8192, "Audio socket is backlogged")
        self.writer.write(data)
        await asyncio.wait_for(self.writer.drain(), .2)

    async def command(self, cmd):
        await self.send(cat_packet(cmd))

    async def cross(self, keys, prefix=""):
        async with self.cross_lock:
            require(self.cross_writer is not None, "Independent K4 CAT link is unavailable")
            return await poll_cat(self.cross_reader, self.cross_writer, keys, prefix)

    async def owner_state(self):
        # The monitor and an RX confirmation can briefly overlap at unkey.
        async with self.owner_lock:
            keys = ("TQ", "TS", "BG", "IF")
            found, ready = {}, asyncio.Event()
            self.pending = keys, found, ready
            try:
                await self.command("BG;IF;TS;TQ;")
                try:
                    await asyncio.wait_for(ready.wait(), .7)
                except asyncio.TimeoutError as error:
                    raise Fault("No fresh owner-session TEST/PTT reply") from error
                return found
            finally:
                self.pending = None

    async def close(self):
        """Release the operation's CAT readback, keeping the receiver connected."""
        if self.cross_writer is not None:
            writer, self.cross_writer = self.cross_writer, None
            writer.close()
            with contextlib.suppress(OSError, asyncio.TimeoutError):
                await asyncio.wait_for(writer.wait_closed(), .7)

    async def shutdown(self):
        await self.close()
        if self.writer is not None:
            self.writer.close()
        if self.reader_task is not None:
            self.reader_task.cancel()
            await asyncio.gather(self.reader_task, return_exceptions=True)
        if self.writer is not None:
            with contextlib.suppress(OSError, asyncio.TimeoutError):
                await asyncio.wait_for(self.writer.wait_closed(), .7)

    async def audio(self, pcm, gain, previous):
        await self.send(frame_packet(pcm, self.seq, gain, previous))
        self.seq += 1


def context(values, dial, test, tx=None):
    require(int(values["FA"]) == dial, f"Dial frequency mismatch. VFO A is {int(values['FA'])} Hz. Tune to {dial} Hz.")
    require(values["MD"] == "6" and values["DT"] == "0", "Select DATA-A on VFO A")
    require(values["FT"] == "0" and values["XT"] == "0", "Turn off split and XIT")
    if test is not None:
        require(values["TS"] == str(int(test)), "K4 returned TS%s; expected TS%d" % (values["TS"], test))
    if tx is not None:
        require(values["TQ"] == str(int(tx)), "K4 returned TQ%s; expected TQ%d" % (values["TQ"], tx))
    return {k: values[k] for k in ("MG", "CP", "LI", "TE")}


def calibrated(root, band, inputs=None):
    path = root / "live-calibrations.json"
    record = json.loads(path.read_text()).get(band, {}) if path.exists() else {}
    gain = record.get("gain", 0)
    if (record.get("kind") == "k4-test-pcm16-v1" and isinstance(gain, (float, int)) and MIN_GAIN <= gain <= MAX_GAIN
            and (inputs is None or record.get("inputs") == inputs)):
        return gain
    return None


def save_cal(root, band, inputs, gain):
    path = root / "live-calibrations.json"
    records = json.loads(path.read_text()) if path.exists() else {}
    records[band] = dict(kind="k4-test-pcm16-v1", inputs=inputs, gain=gain,
                         utc=datetime.datetime.now(datetime.timezone.utc).isoformat())
    write_json(path, records)


def calibration_info(root, band, inputs):
    if not band:
        return "unknown", "Waiting for the current K4 band"
    try:
        previous = calibrated(root, band)
        if previous is None:
            return "missing", "No measured calibration saved for " + band
        if inputs is None:
            return "unknown", "Waiting to verify K4 audio settings"
        if calibrated(root, band, inputs) is None:
            return "mismatch", "K4 audio settings differ from the saved calibration"
        return "measured", "Measured calibration matches " + band
    except (OSError, ValueError, TypeError, AttributeError):
        return "unknown", "Could not read the measured calibration file"



TEST_ALC_MIN, TEST_ALC_MAX = 6, 7
LIVE_ALC_REDUCE = 6


class MeterGuard:
    def __init__(self, gain, now, calibration):
        self.gain = gain
        self.last = self.adjusted = now
        self.stable = self.high = None
        self.below_gain = self.above_gain = None
        self.calibration = calibration
        self.alc = 0
        self.complete = False

    def read(self, reading):
        at, self.alc, comp, power = reading
        require(not self.calibration or power == 0, "RF output reported during TEST calibration")
        require(comp == 0 and self.alc < 10, "Excessive ALC or compression. Check K4 levels.")
        require(at - self.last < 1.5, "K4 ALC meter timed out")
        self.last = at
        if self.calibration:
            if at - self.adjusted >= .6:
                self._adjust_test(at)
            return
        # Live bursts keep their independent, reduction-only limit.
        if self.alc >= LIVE_ALC_REDUCE:
            if self.high is None:
                self.high = at
            require(at - self.high < 1.5, "ALC stayed high after drive reduction")
            if at - self.adjusted >= .4:
                self.gain = max(MIN_GAIN, self.gain / math.sqrt(2))
                self.adjusted = at
        else:
            self.high = None

    def _adjust_test(self, at):
        if TEST_ALC_MIN <= self.alc <= TEST_ALC_MAX:
            if self.stable is None:
                self.stable = at
            self.complete = at - self.stable >= 1.2
            return

        self.stable = None
        self.complete = False
        if self.alc < TEST_ALC_MIN:
            require(self.gain < MAX_GAIN, "ALC below target at maximum test drive")
            self.below_gain = self.gain
            # Approach the two-bar window in 1 dB steps once ALC reaches 4.
            step = 10**(1/20) if self.alc >= 4 else math.sqrt(2)
            next_gain = min(MAX_GAIN, self.gain * step)
        else:
            require(self.gain > MIN_GAIN, "ALC above target at minimum test drive")
            self.above_gain = self.gain
            next_gain = max(MIN_GAIN, self.gain / math.sqrt(2))
        # If a step skipped the window, bisect in dB instead of oscillating.
        if self.below_gain is not None and self.above_gain is not None:
            next_gain = math.sqrt(self.below_gain * self.above_gain)
        self.gain = next_gain
        self.adjusted = at
