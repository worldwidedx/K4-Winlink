"""Loopback-only TEST measurement and preflight. Never touch a physical K4."""
import array
import asyncio
import math
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import calibration
import k4_radio as tx
import radio
import session
import test_guard


class TestMeterTargets(unittest.TestCase):
    def test_both_target_values_require_stability(self):
        for alc in (6,7):
            guard=tx.MeterGuard(.1,0,True)
            for at in (.2,.7,1.2,1.8):
                guard.read((at,alc,0,0))
                self.assertFalse(guard.complete)
            guard.read((2,13-alc,0,0))
            self.assertTrue(guard.complete)
            self.assertEqual(guard.gain,.1)

    def test_outside_target_restarts_timer(self):
        for alc in (0,3,4,5,8,9):
            guard=tx.MeterGuard(.1,0,True)
            guard.read((.7,6,0,0))
            guard.read((1.5,alc,0,0))
            self.assertIsNone(guard.stable)
            self.assertTrue(guard.gain>.1 if alc<6 else guard.gain<.1)
            guard.read((1.7,6,0,0))  # meter settling after the change
            guard.read((2.2,6,0,0))
            guard.read((3.1,7,0,0))
            self.assertFalse(guard.complete)
            guard.read((3.5,6,0,0))
            self.assertTrue(guard.complete)

    def test_narrow_window_between_gain_steps(self):
        guard=tx.MeterGuard(.1,0,True)
        guard.read((.7,5,0,0))
        high=guard.gain
        self.assertAlmostEqual(20*math.log10(high/.1),1)
        guard.read((1.4,8,0,0))
        self.assertAlmostEqual(guard.gain,math.sqrt(.1*high))
        for at in (2.1,2.8,3.5):
            guard.read((at,7,0,0))
        self.assertTrue(guard.complete)

    def test_live_reduction_is_independent(self):
        for alc in (6,7,8,9):
            guard=tx.MeterGuard(.1,0,False)
            guard.read((.5,5,0,10))
            self.assertEqual(guard.gain,.1)
            guard.read((1,alc,0,10))
            self.assertAlmostEqual(guard.gain,.1/math.sqrt(2))
            guard.read((2,alc,0,10))
            with self.assertRaisesRegex(tx.Fault,"stayed high"):
                guard.read((2.6,alc,0,10))

    def test_hard_limits_apply_during_settling(self):
        for test in (False,True):
            for alc,comp in ((10,0),(7,1)):
                with self.assertRaisesRegex(tx.Fault,"Excessive"):
                    tx.MeterGuard(.1,0,test).read((.1,alc,comp,0))
        for gain,alc in ((tx.MAX_GAIN,5),(tx.MIN_GAIN,8)):
            with self.assertRaises(tx.Fault):
                tx.MeterGuard(gain,0,True).read((.7,alc,0,0))


class Measure(unittest.IsolatedAsyncioTestCase):
    cat_io = test_guard.Guard.cat_io
    audio_io = test_guard.Guard.audio_io

    async def asyncSetUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.auth = self.root/"remote-auth"
        self.auth.write_bytes(b"0"*96)
        self.auth.chmod(0o600)
        self.values = dict(FA="00007074000",MD="6",DT="0",FT="0",XT="0",TQ="0",TS="0",
                           MG="061",CP="020",LI="0000001",TE="+06-12-08-06+02+10+14+16",BG="000")
        self.cmds, self.frames, self.events = [], [], []
        self.job = calibration.Measurement(self.root,7074000,lambda **msg:self.events.append(msg))
        self.output = 0
        self.accept = True
        self.cat = await asyncio.start_server(self.cat_io,"127.0.0.1",0)
        self.audio = await asyncio.start_server(self.audio_io,"127.0.0.1",0)
        original = asyncio.open_connection
        def local(host,port):
            self.assertEqual(host,"127.0.0.1")
            return original(*{9200:self.cat,9205:self.audio}[port].sockets[0].getsockname())
        for mock in (patch.object(asyncio,"open_connection",local),
                     patch.object(radio,"connections",lambda port:int(self.job.radio.writer is not None))):
            mock.start()
            self.addCleanup(mock.stop)

    async def asyncTearDown(self):
        for server in (self.audio,self.cat):
            server.close()
            await server.wait_closed()
        self.assertEqual(self.values["TQ"],"0")
        self.assertFalse(self.job.ownership.path.exists())

    def reply(self,key):
        if key in ("TS1","TS0") and self.accept:
            self.values["TS"] = key[-1]
        if key=="TX":
            self.assertEqual(self.values["TS"],"1")
        if key=="TM":
            # Read the actual stereo samples after the 7-byte audio header.
            # The initial 1500 Hz tone peaks at 819, then at 919 after +1 dB.
            alc=0
            if self.frames:
                peak=max(array.array("h",self.frames[-1][7:]))
                alc=7 if peak>=900 else 5
            return "TM%03d000%03d000;" % (alc,self.output)
        return test_guard.Guard.reply(self,key)

    async def test_success(self):
        answer = await self.job.run()
        self.assertIn("40m",answer["status"])
        self.assertEqual(self.values["TS"],"0")
        self.assertEqual(answer["alc"],7)
        self.assertAlmostEqual(tx.calibrated(self.root,"40m",self.job.inputs),10**(1/20)/32)
        self.assertFalse(tx.calibrated(self.root,"20m"))
        self.assertTrue(any("alc" in item for item in self.events))
        self.assertGreater(len(self.frames),50)

    async def test_stop(self):
        tx.save_cal(self.root,"40m",{},.125)
        task = asyncio.create_task(self.job.run())
        for _ in range(150):
            if self.frames: break
            await asyncio.sleep(.02)
        self.assertTrue(self.frames)
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):await task
        self.assertEqual(self.values["TS"],"0")
        self.assertEqual(tx.calibrated(self.root,"40m"),.125)

    async def test_lost_audio(self):
        task = asyncio.create_task(self.job.run())
        while not self.frames and not task.done():await asyncio.sleep(.02)
        self.job.radio.writer.close()
        with self.assertRaises((EOFError,ConnectionError,tx.Fault)):await task
        self.assertEqual(self.values["TS"],"0")
        self.assertFalse(tx.calibrated(self.root,"40m"))

    async def test_rf_readback(self):
        self.output=1
        self.values["TS"]="1"
        with self.assertRaisesRegex(tx.Fault,"RF output"):await self.job.run()
        self.assertEqual(self.values["TS"],"1")
        self.assertFalse(tx.calibrated(self.root,"40m"))

    async def test_denied_test(self):
        self.accept=False
        with self.assertRaises(tx.Fault):await self.job.run()
        self.assertNotIn("TX",self.cmds)
        self.assertFalse(self.frames)

    async def test_manual_band_change_only_reads_dial(self):
        self.values.update(FA="00003591000",MD="1")
        for _ in range(3):
            result=await calibration.status(self.root)
            self.assertEqual(result["band"],"80m")
            self.assertFalse(result["ready"] or result["dataA"])
            self.assertIn("current band",result["reason"])
        self.assertNotIn("DT",self.cmds)
        self.assertEqual(self.cmds.count("FA"),3)
        self.assertFalse(any(key.startswith(("FA0","BN","MD6","DT0","TX")) for key in self.cmds))

    async def test_review(self):
        self.auth.unlink()
        result=await calibration.status(self.root,7100000)
        self.assertFalse(result["ready"])
        for hint in ("7100000","40m","Remote Password"):
            self.assertIn(hint,result["reason"])
        self.assertEqual(result["dial"],7074000)
        with self.assertRaisesRegex(tx.Fault,"Globe"):await self.job.run()
        self.assertNotIn("TX",self.cmds)
        self.assertNotIn("TS1",self.cmds)
        with self.assertRaises(ValueError):session.validate(dict(action="calibrate",dial=7074000))


if __name__=="__main__":
    unittest.main()
