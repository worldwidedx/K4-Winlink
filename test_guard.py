"""Local-only test of the production PTT path against two loopback CAT fixtures."""
import asyncio
import contextlib
import json
from pathlib import Path
import socket
import tempfile
import unittest
from unittest.mock import patch

import bridge
import radio
import session

import k4_radio as tx


class Request(unittest.TestCase):
    def test_cw_id(self):
        q=dict(action="connect",call="N0ABC",grid="CN87",target="N0XYZ",dial=14100000,
               bandwidth="2000MAX",password="test",confirm="SEND")
        session.validate(q)
        for value in (True,False):
            session.validate(dict(q,cwId=value))
        for value in (1,0,None,"false",[]):
            with self.assertRaisesRegex(ValueError,"CW ID"):
                session.validate(dict(q,cwId=value))

    def test_call_limit(self):
        request=dict(action="connect",call="N0ABC",grid="CN87",target="N0XYZ",dial=14100000,
                     bandwidth="2000MAX",password="test",confirm="SEND")
        self.assertEqual(session.call_limit(request),3)
        for count in (2,3,5,10,15):
            session.validate(dict(request,connectRequests=count))
        for count in (None,0,1,16,100,"5",3.5,True,False):
            with self.assertRaisesRegex(ValueError,"2 to 15"):
                session.validate(dict(request,connectRequests=count))

    def test_failure_messages(self):
        ok=b"ARDOP TNC (ardopcf_1.0.4.1.3) initialized\n"
        with tempfile.TemporaryDirectory() as directory:
            work=Path(directory)
            failure=lambda error:session.connection_failure(work,error)
            self.assertNotIn("initialize",failure(ok))
            self.assertIn("initialize",failure(b"ARDOP TNC initialization failed: EOF"))
            self.assertIn("timed out",failure(ok+b"Unable to establish connection to remote: Connect timeout"))
            log=work/"events.jsonl"
            for reason,expected in (("Connect timeout","timed out"),
                                     ("aborted while waiting for clear channel","clear channel"),
                                     ("TNC closed","modem closed"),
                                     ("private example","establish")):
                log.write_text(json.dumps(dict(what="connect",success=False,error=reason)))
                self.assertIn(expected,failure(ok))
                self.assertNotIn("private example",failure(ok))
            for reason,expected in (("Secure login failed - private example","secure login"),
                                     ("EOF private example","exchange failed")):
                log.write_text(json.dumps(dict(what="connect",success=True))+"\n"+
                               json.dumps(dict(what="exchange",success=False,error=reason)))
                self.assertIn(expected,failure(ok))
                self.assertNotIn("private example",failure(ok))

    def test_band_edges(self):
        request=dict(action="connect",call="N0ABC",grid="CN87",target="N0XYZ",dial=14348000,
                     bandwidth="500MAX",password="test",confirm="SEND")
        session.validate(request)
        for change in (dict(bandwidth="2000MAX"),dict(dial=15000000),dict(dial=7299900)):
            with self.assertRaisesRegex(ValueError,"band limits"):
                session.validate(dict(request,**change))

    def test_connect_requires_operator(self):
        request=dict(action="connect",call="N0ABC",grid="CN87",target="N0XYZ",dial=14100000,
                     bandwidth="500MAX",password="test",confirm="SEND")
        for change in (dict(password=""),dict(confirm="")):
            with self.assertRaisesRegex(ValueError,"confirm transmission"):
                session.validate(dict(request,**change))


class Disconnect(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.work=Path(temp.name)
        self.ready=asyncio.Event()
        self.closed=asyncio.Event()
        self.failure=None
        self.q=dict(action="connect",target="N0XYZ",dial=14100000,bandwidth="500MAX")
        async def serve(root,command,port,dial,live,report,ready,final_id,vara_idle=None):
            self.id=final_id
            ready.set()
            try:
                await asyncio.Future()
            finally:
                self.closed.set()
        async def invoke(*args):
            self.id.notify(b"P")
            self.ready.set()
            if self.failure:
                raise self.failure
            return {}
        stack=contextlib.ExitStack()
        self.addCleanup(stack.close)
        stack.enter_context(patch.object(session,"WORK",self.work))
        stack.enter_context(patch.object(session,"invoke",invoke))
        stack.enter_context(patch.object(session,"progress"))
        stack.enter_context(patch.object(radio,"serve",serve))

    async def test_pat_exits_before_delayed_final_id(self):
        task=asyncio.create_task(session.exchange(self.work,self.q))
        await asyncio.wait_for(self.ready.wait(),1)
        self.assertTrue(self.id.cw)
        for marker in (b"I",b"C",b"F"):
            await asyncio.sleep(.02)
            self.assertFalse(task.done() or self.closed.is_set())
            self.id.notify(marker)
        self.assertEqual(await asyncio.wait_for(task,1),{})
        self.assertTrue(self.closed.is_set())

    async def test_login_failure_waits_for_clean_disconnect(self):
        self.failure=RuntimeError("secure login failed")
        task=asyncio.create_task(session.exchange(self.work,dict(self.q,cwId=False)))
        await asyncio.wait_for(self.ready.wait(),1)
        await asyncio.sleep(.02)
        self.assertFalse(self.id.cw or self.closed.is_set())
        self.id.notify(b"I")
        self.id.notify(b"F")
        with self.assertRaisesRegex(RuntimeError,"secure login failed"):
            await asyncio.wait_for(task,1)
        self.assertTrue(self.closed.is_set())

    async def test_abort_does_not_wait_for_id(self):
        task=asyncio.create_task(session.exchange(self.work,self.q))
        await asyncio.wait_for(self.ready.wait(),1)
        self.id.notify(b"I")
        self.id.notify(b"C")
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await asyncio.wait_for(task,1)
        self.assertTrue(self.closed.is_set())

    async def test_missing_id_is_not_reported_as_complete(self):
        final=radio.FinalID(True,lambda text:None)
        self.assertIn("unconfirmed",await final.wait())
        final.notify(b"P")
        wait_for=asyncio.wait_for
        with patch.object(asyncio,"wait_for",lambda coro,timeout:wait_for(coro,.01)):
            self.assertIn("timed out",await final.wait())
            final.notify(b"I")
            self.assertIn("timed out",await final.wait())
        final.notify(b"F")
        self.assertEqual(await final.wait(),"CW ID unconfirmed.")


class Guard(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        self.values=dict(FA="00014074000",MD="6",DT="0",FT="0",XT="0",TQ="0",TS="0",
                         MG="061",CP="020",LI="0000001",TE="+06-12-08-06+02+10+14+16",BG="000")
        tx.save_cal(self.root,"20m",tx.context(self.values,14074000,False),.125)
        self.cmds=[]
        self.frames=[]
        self.parent,self.peer=socket.socketpair(socket.AF_UNIX,socket.SOCK_SEQPACKET)
        self.peer.setblocking(False)
        self.link=radio.Link(self.parent,self.root,14074000,True,lambda text:None,tx)
        self.cat=await asyncio.start_server(self.cat_io,"127.0.0.1",0)
        self.audio=await asyncio.start_server(self.audio_io,"127.0.0.1",0)
        real=asyncio.open_connection
        def open_mock(host,port):
            assert host=="127.0.0.1"
            return real(*{9200:self.cat,9205:self.audio}[port].sockets[0].getsockname())
        self.mocks=contextlib.ExitStack()
        self.mocks.enter_context(patch.object(asyncio,"open_connection",open_mock))
        self.mocks.enter_context(patch.object(radio,"connections",lambda p:int(self.link.owner.writer is not None)))
        self.job=asyncio.create_task(self.link.run(b"0"*96))
        await asyncio.wait_for(self.link.ready.wait(),2)
        await asyncio.sleep(.08)

    async def asyncTearDown(self):
        self.job.cancel()
        await asyncio.gather(self.job,return_exceptions=True)
        self.peer.close()
        for server in (self.audio,self.cat):
            server.close()
            await server.wait_closed()
        self.mocks.close()

    def reply(self,c):
        self.cmds.append(c)
        if c in ("TX","RX"):
            self.values["TQ"]="1" if c=="TX" else "0"
        if c=="TM":return "TM003000010010;"
        return c+self.values[c]+";" if c in self.values else ""

    async def cat_io(self,reader,writer):
        try:
            while True:
                c=await reader.readuntil(b";")
                writer.write(self.reply(c[:-1].decode()).encode())
        except (EOFError,ConnectionError):pass
        finally:writer.close()

    async def audio_io(self,reader,writer):
        async def feed():
            i=0
            while True:
                writer.write(bridge.packet(bridge.stereo(bytes(480),i,.1)))
                i+=1
                await asyncio.sleep(.02)
        task=None
        try:
            self.assertEqual(await reader.readexactly(96),b"0"*96)
            writer.write(bridge.packet(bytes(3)+b"TS0;"))
            while True:
                p=await bridge.read_frame(reader)
                if p[0]==1:
                    self.frames.append(p)
                    continue
                text="".join(self.reply(c) for c in p[3:].decode().split(";"))
                if text:writer.write(bridge.packet(bytes(3)+text.encode()))
                if b"SL0;" in p:task=asyncio.create_task(feed())
        except (EOFError,ConnectionError):pass
        finally:
            if task:task.cancel()
            writer.close()

    async def send(self,data):
        self.peer.send(data)
        while True:
            p=await asyncio.wait_for(asyncio.get_running_loop().sock_recv(self.peer,2500),2)
            if p==b"A":return
            if not p:return await self.job

    async def test_guarded_bursts(self):
        for _ in range(2):
            await self.send(b"K")
            for n in range(6):await self.send(b"D"+b"\x10\x32"*1200)
            await self.send(b"U")
            self.assertEqual(self.values["TQ"],"0")
            self.assertFalse(self.link.ownership.path.exists())
            await asyncio.sleep(.1)
        self.assertEqual(len(self.frames),60)
        self.assertEqual(self.cmds.count("TX"),2)

    async def test_id_requires_final_unkey(self):
        events=[]
        final=self.link.final_id=radio.FinalID(True,events.append)
        for packet in (b"I",b"C",b"F"):  # periodic, before disconnect
            self.peer.send(packet)
        await self.send(b"P")
        self.assertTrue(final.pending)
        self.assertFalse(final.started.is_set() or final.finished.is_set())
        for msg in (b"I",b"C"):
            self.peer.send(msg)
            await self.send(b"K")
            for _ in range(6):
                await self.send(b"D"+b"\x10\x32"*1200)
            await self.send(b"U")
            self.assertEqual(self.values["TQ"],"0")
            self.assertFalse(final.finished.is_set())
        self.peer.send(b"F")
        self.assertEqual(await asyncio.wait_for(final.wait(),1),"")
        self.assertIn("CW ID complete",events[-1])
        self.assertEqual(self.cmds.count("TX"),2)
        self.assertFalse(self.link.ownership.path.exists())

    async def test_turnaround_preserves_audio_after_ack(self):
        await self.send(b"K")
        for n in range(5):
            await self.send(b"D"+b"\x10\x32"*1200)
        # Tag audio that arrives after RX and while the TQ checks are pending.
        original=self.link.owner.publish
        def tagged(frame):
            if frame[0]==1:
                marker=8 if self.values["TQ"]=="0" else 12
                frame=bridge.stereo(bytes([marker,0])*240,frame[2],.5)
            original(frame)
        self.link.owner.publish=tagged
        self.peer.send(b"U")
        read=asyncio.get_running_loop().sock_recv
        self.assertEqual(await asyncio.wait_for(read(self.peer,500),2),b"A")
        # No capture from the TX tail. Multiple frames are ready immediately.
        for _ in range(3):
            self.assertEqual(self.peer.recv(500),b"R"+bytes([64,0])*240)

    async def test_turnaround_gap_and_overflow(self):
        self.link.last_seq=None
        self.link.turnaround=[bridge.stereo(bytes(480),n,.5) for n in (255,0,2)]
        with self.assertRaisesRegex(ValueError,"audio gap"):
            self.link.resume_capture()
        self.link.turnaround=[b""]*101
        with self.assertRaisesRegex(tx.Fault,"overflow"):
            self.link.resume_capture()

    async def test_retune_releases(self):
        await self.send(b"K")
        self.values["FA"]="00014075000"
        with self.assertRaisesRegex(tx.Fault,"Dial frequency"):
            await asyncio.wait_for(self.job,2)
        self.assertEqual(self.values["TQ"],"0")

    async def test_changed_audio_settings(self):
        self.values["MG"]="010"
        with self.assertRaises(tx.Fault):await self.send(b"K")
        self.assertNotIn("TX",self.cmds)

    async def test_receive_only(self):
        self.link.transmit=False
        with self.assertRaises(PermissionError):await self.send(b"K")
        self.assertNotIn("TX",self.cmds)

    async def test_watchdog(self):
        await self.send(b"K")
        with self.assertRaises(asyncio.TimeoutError):await asyncio.wait_for(self.job,2)
        self.assertEqual(self.values["TQ"],"0")
        self.assertFalse(self.link.ownership.path.exists())


if __name__=="__main__":
    unittest.main()
