"""Two real x86-64 ardopcf processes on a simulated, noiseless 12 kHz channel."""
import asyncio
from collections import deque
import os
from pathlib import Path
import socket
import tempfile
import bridge as b

HERE = Path(__file__).resolve().parent
MODEM = HERE / "ardopcf-k4" if (HERE/"ardopcf-k4").exists() else HERE/"dist/ardopcf-k4"
EMULATE = [] if os.uname().machine=="x86_64" else ["qemu-x86_64"]
BLANK = b.stereo(bytes(480), 0, .5)


class Station:
    modem_command = None
    def __init__(self, call, port):
        self.call, self.port = call, port
        self.audio = deque()
        self.keys = 0
        self.keyed = False
        self.playing = False
        self.underruns = 0
        self.hosts = []

    async def radio(self):
        local, remote = socket.socketpair()
        reader, writer = await asyncio.open_connection(sock=local)
        source, self.link = await asyncio.open_connection(sock=remote)
        auth = b"a" * 96
        modem = asyncio.create_task(b.session(reader, writer, auth,
            EMULATE+(self.modem_command or [str(MODEM)]), None if self.modem_command else self.port, test_gain=1/16))
        try:
            assert await source.readexactly(96) == auth
            self.link.write(b.packet(bytes(3) + b"OK;"))
            for _ in range(6):
                await b.read_frame(source)
            while True:
                data = await b.read_frame(source)
                if data == bytes(3) + b"TM1;TM;TX;":
                    assert not self.keyed
                    self.keyed = True
                    self.keys += 1
                elif data == bytes(3) + b"RX;TM0;":
                    assert self.keyed
                    self.keyed = False
                else:
                    assert self.keyed
                    b.main_pcm(data)
                    self.audio.append(data)
        finally:
            modem.cancel()
            await asyncio.gather(modem, return_exceptions=True)
            self.link.close()
            for w in self.hosts:
                w.close()

    async def attach(self):
        for _ in range(100):
            try:
                self.ctrl, self.cmd = await asyncio.open_connection("127.0.0.1", self.port)
                break
            except ConnectionRefusedError:
                await asyncio.sleep(.02)
        else:
            raise TimeoutError("modem did not listen")
        self.data, self.out = await asyncio.open_connection("127.0.0.1", self.port + 1)
        self.hosts = [self.cmd, self.out]
        await asyncio.sleep(.2)
        for command in ("MYCALL " + self.call, "GRIDSQUARE CN87", "ARQBW 500MAX", "LISTEN TRUE"):
            self.command(command)
            await asyncio.sleep(.05)

    def command(self, cmd):
        self.cmd.write(cmd.encode() + b"\r")

    async def expect(self, event):
        while True:
            reply = (await self.ctrl.readuntil(b"\r")).strip()
            if reply.startswith(b"FAULT"):
                raise ValueError(reply)
            if reply.startswith(event):
                print(self.call, reply, flush=True)
                return

    async def transfer(self, peer, payload):
        self.out.write(len(payload).to_bytes(2, "big") + payload)
        received = bytearray()
        while len(received) < len(payload):
            size = int.from_bytes(await peer.data.readexactly(2), "big")
            record = await peer.data.readexactly(size)
            if record.startswith(b"ARQ"):
                received.extend(record[3:])
        assert received == payload
        print(self.call, "->", peer.call, received, flush=True)


async def channel(a, bstation):
    seq = 0
    loop = asyncio.get_running_loop()
    due = loop.time()
    while not all(hasattr(s, "link") for s in (a, bstation)):
        await asyncio.sleep(.001)
    while True:
        for dest, src in ((a, bstation), (bstation, a)):
            # Buffer 60 ms at burst start so scheduler jitter cannot splice silence
            # into a continuous modem symbol when the two clocks are out of phase.
            if len(src.audio) >= 3 or not src.keyed:
                src.playing = bool(src.audio)
            if src.playing and not src.audio:
                src.underruns += 1
                src.playing = False
            frame = src.audio.popleft() if src.playing else BLANK
            if dest.link is None or dest.link.is_closing():
                continue
            dest.link.write(b.packet(frame[:2] + bytes([seq % 256]) + frame[3:]))
            await dest.link.drain()
        seq += 1
        due += .02
        await asyncio.sleep(max(0, due-loop.time()))


async def exchange(a, other):
    await asyncio.gather(a.attach(), other.attach())
    await asyncio.sleep(.5)
    a.command("ARQCALL " + other.call + " 3")
    await asyncio.gather(a.expect(b"CONNECTED "), other.expect(b"CONNECTED "))
    await a.transfer(other, b"K4-Pat test")
    await other.transfer(a, b"Reply OK")
    a.command("DISCONNECT")
    await asyncio.gather(a.expect(b"DISCONNECTED"), other.expect(b"DISCONNECTED"))
    # Let both stations finish their automatic end-of-session IDs.
    await asyncio.sleep(3)
    assert not a.keyed and not other.keyed
    assert a.underruns == other.underruns == 0
    print("PTT cycles", a.keys, other.keys, flush=True)


async def run():
    port = 24000 + os.getpid() % 16000
    a, other = Station("N0ABC", port), Station("N0XYZ", port+10)
    tasks = [asyncio.create_task(t) for t in
             (a.radio(), other.radio(), channel(a, other), exchange(a, other))]
    try:
        done, _ = await asyncio.wait(tasks, timeout=65, return_when=asyncio.FIRST_COMPLETED)
        for task in done:
            task.result()
        assert tasks[-1] in done, "ARQ session timed out"
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder:
        os.chdir(folder)
        asyncio.run(run())
