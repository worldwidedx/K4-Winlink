"""Offline VARA HF tests. No installer data or radio required."""
import asyncio
import contextlib
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import AsyncMock,patch

import session
import vara_hf
from ui import front_port


class Vara(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        self.q=dict(mode="VARA HF",action="connect",call="N0ABC",grid="CN87",target="N0XYZ",
                    dial=14100000,bandwidth="2300",wave="Auto",useSaved=True,confirm="SEND",rows=[])
        stack=contextlib.ExitStack()
        self.addCleanup(stack.close)
        stack.enter_context(patch.object(session,"WORK",self.root))
        stack.enter_context(patch.dict(sys.modules,{"front_port":front_port}))

    def test_width_and_guards(self):
        for width in ("500","2300","2750"):
            session.validate(dict(self.q,bandwidth=width))
            for enabled in (True,False):
                session.validate(dict(self.q,bandwidth=width,cwId=enabled))
        for bad in (None,0,"off",[]):
            with self.assertRaisesRegex(ValueError,"CW ID"):
                session.validate(dict(self.q,cwId=bad))
        for bad in (dict(mode="VARA FM"),dict(bandwidth="500MAX"),dict(bandwidth="2000"),
                    dict(dial=14348000),dict(confirm=""),dict(useSaved=False),dict(wave="other")):
            with self.assertRaises(ValueError):
                session.validate(dict(self.q,**bad))

    async def test_call_limits(self):
        with patch.object(session,"invoke") as engine,patch.object(session.radio,"serve") as modem:
            for count in (None,True,1,16,2.0,"4",[]):
                with self.subTest(count=count),self.assertRaisesRegex(ValueError,"VARA HF call attempts"):
                    await session.execute(dict(self.q,connectRequests=count))
            engine.assert_not_called()
            modem.assert_not_called()
        for settings,expected in (({},3),({"connectRequests":2},2),({"connectRequests":15},15)):
            q=dict(self.q,**settings)
            session.validate(q)
            async def serve(root,command,port,dial,live,report,ready,final_id,idle):
                self.assertEqual(Path(command[0]).name,"xara-k4")
                self.assertEqual(command[-1],str(expected))
                ready.set()
                await asyncio.Event().wait()
            with patch.object(session.radio,"serve",serve),patch.object(session,"invoke",AsyncMock(return_value={})):
                self.assertEqual(await session.exchange(self.root,q),{})

    async def test_unanswered_waits_for_final_id(self):
        idle=asyncio.Event()
        async def serve(root,command,port,dial,live,report,ready,final_id,modem_idle):
            modem_idle.clear()
            ready.set()
            await idle.wait()
            modem_idle.set()
            await asyncio.Event().wait()
        async def failed(*args):
            asyncio.get_running_loop().call_later(.02,idle.set)
            raise RuntimeError("VARA HF could not establish the link.")
        with patch.object(session.radio,"serve",serve),patch.object(session,"invoke",failed):
            with self.assertRaisesRegex(RuntimeError,"could not establish"):
                await asyncio.wait_for(session.exchange(self.root,self.q),2)
            self.assertTrue(idle.is_set())

    async def test_2027_missing_stops_before_spool_or_modem(self):
        self.assertEqual(vara_hf.waveform(self.root,"Auto"),"Legacy")
        self.assertEqual(vara_hf.waveform(self.root,"Legacy"),"Legacy")
        with patch.object(session,"invoke") as engine,patch.object(session.radio,"serve") as modem:
            for action in ("connect","probe"):
                with self.assertRaisesRegex(ValueError,"4.9.1"):
                    await session.execute(dict(self.q,action=action,wave="2027"))
            engine.assert_not_called()
            modem.assert_not_called()
        self.assertFalse((self.root/"pending").exists())
        with patch.object(session.calibration,"status",AsyncMock(return_value=dict(ready=True))):
            state=await session.execute(dict(action="radioStatus",wave="2027",dial=14100000))
        self.assertFalse(state["ready"])

    async def test_front_drive_commit_and_revalidation(self):
        drive=self.root/"usb"
        source=drive/"K4-Pat/VARA-HF"
        source.mkdir(parents=True)
        files={name:hashlib.sha256(name.encode()).hexdigest() for name in vara_hf.TABLES}
        for name in files:
            (source/name).write_bytes(name.encode())
        @contextlib.contextmanager
        def front(writing):
            self.assertFalse(writing)
            yield drive,"test","Front USB"
        with patch.object(front_port,"front",front):
            with self.assertRaises(ValueError):
                vara_hf.import_usb(self.root)
            with patch.object(vara_hf,"TABLES",files):
                self.assertTrue((await session.execute(dict(action="varaImport")))["tables"])
                self.assertEqual(vara_hf.waveform(self.root,"2027"),"2027")
                (source/"Mod1.dat").write_bytes(b"bad")
                with self.assertRaisesRegex(ValueError,"Mod1.dat"):
                    vara_hf.import_usb(self.root)
                self.assertTrue(vara_hf.ready(self.root))
                source.rename(drive/"VARA")
                (drive/"VARA/Mod1.dat").write_bytes(b"Mod1.dat")
                vara_hf.import_usb(self.root)
                (drive/"VARA/Mod1.dat").unlink()
                with self.assertRaisesRegex(ValueError,"No complete"):
                    vara_hf.import_usb(self.root)
                self.assertTrue(vara_hf.ready(self.root))
                installed=self.root/"vara-2027"
                (installed/"xara-keying.txt").touch()
                self.assertFalse(vara_hf.ready(self.root))
                (installed/"xara-keying.txt").unlink()
                (installed/"Mod2.dat").write_bytes(b"damaged")
                self.assertFalse((await session.execute(dict(action="varaStatus")))["tables"])

    async def test_rms_widths_and_fm(self):
        rows=[dict(callsign="N0ABC",modes=m,dial=dict(hz=14100000)) for m in
              ("VARA","VARA 500","VARA 2750","VARA FM WIDE")]
        with patch.object(session,"invoke",AsyncMock(return_value=dict(stations=rows))):
            result=await session.execute(dict(self.q,action="stations"))
            self.assertEqual([s["bw"] for s in result["stations"]],["2300","500","2750"])

    async def test_recovery_preserves_transport_without_login_or_tx(self):
        spool=self.root/"pending"
        spool.mkdir()
        request={k:self.q[k] for k in ("mode","call","grid","target","bandwidth","rows")}
        (spool/"request.json").write_text(json.dumps(request))
        with patch.object(session,"invoke",AsyncMock(return_value={})) as op:
            result=await session.execute(dict(action="recover",call="N0ABC",grid="CN87",bandwidth="500MAX"))
            self.assertEqual(result["mode"],"VARA HF")
            op.assert_awaited_once_with(spool,request,"collect")

    def test_failure_text(self):
        (self.root/"events.jsonl").write_text(json.dumps(dict(what="exchange",success=False,error="secure login failed private")))
        self.assertEqual(session.connection_failure(self.root,b"","VARA HF"),
                         "VARA HF connected. Winlink secure login failed.")
