"""Linux offline integration test. No connection to radio hardware."""
import asyncio
import contextlib
import os
from pathlib import Path
import socket
import tempfile
import time
import bridge as b

MODEM = Path(__file__).resolve().parent / "dist/ardopcf-k4"


async def exercise():
    client, peer = socket.socketpair()
    reader, writer = await asyncio.open_connection(sock=client)
    radio, link = await asyncio.open_connection(sock=peer)
    auth = b"a"*96
    port = 20000 + os.getpid() % 20000
    session = asyncio.create_task(b.session(reader, writer, auth,
        ["qemu-x86_64", str(MODEM)], port, test_gain=1/16))
    try:
        assert await radio.readexactly(96) == auth
        link.write(b.packet(b"\0\0\0OK;"))
        for cmd in (b"RDY;", b"K41;", b"ER1;", b"EM1;", b"SL0;", b"AI2;"):
            assert await b.read_frame(radio) == bytes(3) + cmd
        seq = 0
        async def feed(packets):
            nonlocal seq
            for p in packets:
                link.write(b.packet(p[:2] + bytes([seq % 256]) + p[3:]))
                await link.drain()
                seq += 1
                await asyncio.sleep(.02)
        blank = b.stereo(bytes(480), 0, .5)
        for _ in range(60):
            await feed([blank])
            if session.done():
                session.result()
            try:
                control, send = await asyncio.open_connection("127.0.0.1", port)
                break
            except ConnectionRefusedError:
                pass
        else:
            raise RuntimeError("modem did not start")
        data, stream = await asyncio.open_connection("127.0.0.1", port+1)
        await feed([blank]*10)
        for cmd in (b"MYCALL N0ABC", b"GRIDSQUARE CN87", b"SENDID"):
            send.write(cmd + b"\r")
            await send.drain()
            await feed([blank]*3)
        assert await b.read_frame(radio) == bytes(3)+b"TM1;TM;TX;"
        frames = []
        start = time.monotonic()
        while True:
            payload = await b.read_frame(radio)
            if payload == bytes(3) + b"RX;TM0;":
                break
            assert payload[2] == len(frames) % 256
            b.main_pcm(payload)
            frames.append(payload)
        elapsed = time.monotonic()-start
        assert len(frames) > 20 and abs(elapsed - len(frames)*.02) < .2
        async def record():
            size = int.from_bytes(await data.readexactly(2), "big")
            return await data.readexactly(size)
        sent = await record()  # ardopcf echoes the outbound ID before modulation
        print("sent", sent, len(frames), "frames", round(elapsed,3), "s", flush=True)
        assert b"N0ABC" in sent
        await feed([blank]*25 + frames + [blank]*30)
        decoded = await record()
        print("decoded", decoded, flush=True)
        assert decoded.startswith(b"IDF") and b"N0ABC" in decoded and b"CN87" in decoded
        send.close()
        stream.close()
    finally:
        session.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await session
        link.close()


with tempfile.TemporaryDirectory() as folder:
    os.chdir(folder)
    asyncio.run(asyncio.wait_for(exercise(), 15))
