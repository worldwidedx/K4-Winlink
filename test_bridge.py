import asyncio
import socket
import unittest
from unittest.mock import Mock

import bridge as b


class Transport(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.sock, self.peer = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
        self.peer.setblocking(False)
        self.radio, self.remote = socket.socketpair()
        r, w = await asyncio.open_connection(sock=self.radio)
        self.reader, self.writer = await asyncio.open_connection(sock=self.remote)
        self.bridge = b.Bridge(r, w, self.sock, test_gain=.1)
        self.task = asyncio.create_task(self.bridge.run(b"a"*96))
        self.assertEqual(await self.reader.readexactly(96), b"a"*96)
        self.writer.write(b.packet(b"OK"))
        for _ in range(6):
            await b.read_frame(self.reader)
        await self.frame(255)
        await asyncio.wait_for(self.bridge.ready.wait(), 1)
        self.assertEqual(self.peer.recv(500), b"R" + bytes(480))

    async def frame(self, seq):
        self.writer.write(b.packet(b.stereo(bytes(480), seq, .5)))
        await self.writer.drain()

    async def asyncTearDown(self):
        self.task.cancel()
        await asyncio.gather(self.task, return_exceptions=True)
        self.peer.close()
        self.writer.close()
        await self.writer.wait_closed()

    async def test_gap_and_wrap(self):
        await self.frame(0)
        await self.frame(2)
        with self.assertRaisesRegex(ValueError, "sequence gap"):
            await asyncio.wait_for(self.task, 1)
        self.assertEqual(self.peer.recv(500), b"R" + bytes(480))

    async def test_stalled_transmit(self):
        self.peer.send(b"K")
        self.assertTrue((await b.read_frame(self.reader)).endswith(b"TX;"))
        with self.assertRaises(asyncio.TimeoutError):
            await self.task
        self.assertEqual(await b.read_frame(self.reader), bytes(3)+b"RX;TM0;")

    async def test_receive_only(self):
        self.bridge.test_gain = None
        self.peer.send(b"K")
        with self.assertRaises(PermissionError):
            await self.task
        self.assertEqual(await self.reader.read(), b"")

    async def test_tcp_refuses_test_gain(self):
        writer = Mock()
        writer.get_extra_info.return_value.family = socket.AF_INET
        with self.assertRaises(PermissionError):
            b.Bridge(None, writer, self.sock, test_gain=.1)

    async def test_modem_disconnect(self):
        self.peer.send(b"K")
        await b.read_frame(self.reader)
        await asyncio.get_running_loop().sock_recv(self.peer, 1)
        self.peer.close()
        with self.assertRaises(EOFError):
            await self.task
        self.assertEqual(await b.read_frame(self.reader), bytes(3)+b"RX;TM0;")


if __name__ == "__main__":
    unittest.main()
