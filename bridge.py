"""K4-Pat modem transport. Standalone launcher is RX only. See radio.py for guarded sessions."""
import argparse
import array
import asyncio
import contextlib
import fcntl
import os
from pathlib import Path
import re
import signal
import socket
import stat
import struct
import time

START = bytes.fromhex("fe fd fc fb")
END = START[::-1]
FRAME = 240
PERIOD = .020
HEADER = struct.Struct("<BBBBHB")


def packet(payload):
    return START + struct.pack(">I", len(payload)) + payload + END


async def read_frame(reader):
    head = await reader.readexactly(8)
    size = int.from_bytes(head[4:], "big")
    if head[:4] != START or not 1 <= size <= 1048576:
        raise ValueError("invalid K4 frame or login")
    data = await reader.readexactly(size)
    if await reader.readexactly(4) != END:
        raise ValueError("invalid K4 trailer")
    return data


def main_pcm(data):
    # EM1 is coincident S16LE stereo. Match K4-FT8's main receiver scaling.
    if len(data) != 967 or HEADER.unpack_from(data) != (1, 1, data[2], 1, FRAME, 0):
        raise ValueError("expected 240 stereo EM1 samples")
    left = array.array("h", data[7:])[::2]
    return array.array("h", (max(-32768, min(32767, x * 16)) for x in left)).tobytes()


def stereo(pcm, seq, gain):
    if len(pcm) != 480 or not 0 < gain <= .5:
        raise ValueError("invalid audio frame or gain")
    samples = array.array("h")
    for x in array.array("h", pcm):
        v = round(x * gain)
        samples.extend((v, v))
    return HEADER.pack(1, 1, seq % 256, 1, FRAME, 0) + samples.tobytes()


class Bridge:
    def __init__(self, reader, writer, audio, *, test_gain=None):
        self.reader, self.writer, self.audio = reader, writer, audio
        self.audio.setblocking(False)
        if test_gain is not None and writer.get_extra_info("socket").family != socket.AF_UNIX:
            raise PermissionError("test TX requires a local simulator socket")
        self.test_gain = test_gain
        self.ready = asyncio.Event()
        self.modem_ready = asyncio.Event()
        self.modem_idle = asyncio.Event()
        self.keyed = False
        self.last_seq = None
        self.received = 0
        self.pending = bytearray()

    async def send(self, payload):
        self.writer.write(packet(payload))
        await asyncio.wait_for(self.writer.drain(), .25)

    async def command(self, cmd):
        await self.send(bytes(3) + cmd)

    async def login(self, auth):
        self.writer.write(auth)
        await asyncio.wait_for(self.writer.drain(), 1)
        await asyncio.wait_for(read_frame(self.reader), 3)
        for cmd in (b"RDY;", b"K41;", b"ER1;", b"EM1;", b"SL0;", b"AI2;"):
            await self.command(cmd)

    async def capture(self):
        last = time.monotonic()
        while True:
            payload = await asyncio.wait_for(read_frame(self.reader), 2)
            if payload[0] == 1 and not self.keyed:
                if (not self.ready.is_set() and payload[3:7] != b"\x01\xf0\0\0"
                        and time.monotonic() - last < 2):
                    continue
                pcm = main_pcm(payload)
                if self.last_seq is not None and payload[2] != (self.last_seq + 1) % 256:
                    raise ValueError("K4 capture sequence gap")
                self.last_seq = payload[2]
                last = time.monotonic()
                if self.audio.send(b"R" + pcm) != 481:
                    raise RuntimeError("modem capture stalled")
                self.received += 1
                self.ready.set()
            if not self.keyed and time.monotonic() - last > 2:
                raise TimeoutError("K4 audio stopped")
            if self.keyed:
                last = time.monotonic()

    async def release(self):
        if self.keyed:
            await self.command(b"RX;TM0;")
            self.keyed = False
            self.last_seq = None

    async def key(self):
        if self.test_gain is None or not self.ready.is_set():
            raise PermissionError("transmit disabled")
        self.keyed = True
        await self.command(b"TM1;TM;TX;")

    async def output(self, pcm):
        await self.send(stereo(pcm, self.seq, self.test_gain))

    def resume_capture(self):
        """Release any held receive audio after the modem's unkey acknowledgement."""

    def id_event(self, msg):
        """ID notifications are informational. Only K can request PTT."""

    async def play(self, pcm):
        self.pending.extend(pcm)
        while len(self.pending) >= 480:
            if self.seq == 0:
                self.due = time.monotonic()
            await asyncio.sleep(max(0, self.due - time.monotonic()))
            if time.monotonic() > min(self.due + .08, self.deadline):
                raise TimeoutError("TX underrun or keying timeout")
            await self.output(self.pending[:480])
            del self.pending[:480]
            self.seq += 1
            self.due += PERIOD

    async def playback(self):
        loop = asyncio.get_running_loop()
        while True:
            receive = loop.sock_recv(self.audio, 2402)
            msg = await asyncio.wait_for(receive, .5) if self.keyed else await receive
            if not msg:
                raise EOFError("modem disconnected")
            if not self.keyed and msg in (b"B",b"V"):
                # XaraNext binds both loopback sockets before B. V follows
                # the final audio drain and confirmed return to receive.
                (self.modem_ready if msg==b"B" else self.modem_idle).set()
                continue
            if not self.keyed and msg in (b"P", b"I", b"C", b"F"):
                self.id_event(msg)
                if msg != b"P":
                    continue  # Only the pre-disconnect notification needs an ACK.
            elif msg == b"K" and not self.keyed:
                self.modem_idle.clear()
                self.deadline = time.monotonic() + 30
                self.seq = 0
                await self.key()
            elif self.keyed and msg[:1] == b"D" and 3 <= len(msg) <= 2401 and len(msg) % 2:
                await self.play(msg[1:])
            elif self.keyed and msg == b"U":
                if self.pending:
                    await self.play(bytes(480 - len(self.pending)))
                if self.seq:
                    await asyncio.sleep(max(0, self.due - time.monotonic()))
                await self.release()
            else:
                raise ValueError("invalid modem operation")
            if self.audio.send(b"A") != 1:
                raise RuntimeError("modem stalled")
            if msg == b"U":
                # bridge_exchange in k4_audio.c discards R packets before A.
                self.resume_capture()

    async def run(self, auth):
        tasks = []
        try:
            await self.login(auth)
            tasks = [asyncio.ensure_future(f()) for f in (self.capture, self.playback)]
            done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            for task in done:
                task.result()
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            try:
                await self.release()
            finally:
                self.audio.close()
                self.writer.close()


def login_file(path):
    with os.fdopen(os.open(str(path), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as f:
        info = os.fstat(f.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_mode & 0o077 or info.st_uid != os.geteuid():
            raise PermissionError("use a private, owner-only login file")
        data = f.read(98)
        if not re.fullmatch(rb"[0-9a-f]{96}\n?", data):
            raise ValueError("invalid K4 login file")
        return data[:96]


async def session(reader, writer, auth, command, port, test_gain=None):
    if port is not None:
        command=[*command,str(port),"K4","K4"]
    parent, child = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
    bridge = Bridge(reader, writer, parent, test_gain=test_gain)
    with child:
        fd = child.fileno()
        proc = await asyncio.create_subprocess_exec(
            *command, pass_fds=(fd,),
            env=dict(os.environ, K4_AUDIO_FD=str(fd)))
    try:
        await bridge.run(auth)
    finally:
        if proc.returncode is None:
            with contextlib.suppress(ProcessLookupError):
                proc.terminate()
        try:
            await asyncio.wait_for(proc.wait(), 2)
        except asyncio.TimeoutError:
            proc.kill()
            await proc.wait()


async def receive(args):
    auth = login_file(args.auth)
    # Share the unprivileged session lock with the touchscreen when installed.
    engine = Path("/var/local/k4-pat/engine")
    path = engine / "session.lock" if engine.is_dir() else args.auth.parent / ".k4-pat-audio.lock"
    with os.fdopen(os.open(str(path), os.O_CREAT | os.O_WRONLY | os.O_NOFOLLOW, 0o600), "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        reader, writer = await asyncio.wait_for(asyncio.open_connection("127.0.0.1", 9205), 2)
        writer.get_extra_info("socket").setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        asyncio.get_running_loop().add_signal_handler(signal.SIGTERM, asyncio.current_task().cancel)
        await session(reader, writer, auth, [str(args.modem.resolve()), "--nologfile"], 8515)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="K4-Pat receive-only ARDOP bridge")
    parser.add_argument("--auth", required=True, type=Path)
    parser.add_argument("--modem", type=Path, default=Path(__file__).with_name("ardopcf-k4"))
    asyncio.run(receive(parser.parse_args()))
