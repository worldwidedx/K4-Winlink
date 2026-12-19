"""Exercise the production tune action with loopback CAT only."""
import asyncio
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import k4_radio as tx
import radio
import session


class Tune(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        self.request=dict(action="tune",call="N0ABC",grid="CN87",target="N0XYZ",
                          dial=7066500,bandwidth="2000MAX")
        self.values=dict(FA="00007074000",TQ="0",TS="0",MD="6",FT="0",XT="0",BN="03",DT="0")
        self.commands=[]
        self.writes=[]
        self.accept=True
        self.readbacks=[]
        self.cat=await asyncio.start_server(self.handle,"127.0.0.1",0)
        connect=asyncio.open_connection
        def local(host,port):
            self.assertEqual((host,port),("127.0.0.1",9200))
            return connect(*self.cat.sockets[0].getsockname())
        for mock in (patch.object(asyncio,"open_connection",local),
                     patch.object(radio,"connections",return_value=0),
                     patch.object(session,"WORK",self.root)):
            mock.start()
            self.addCleanup(mock.stop)

    async def handle(self,reader,writer):
        try:
            while True:
                key=(await reader.readuntil(b";"))[:-1].decode()
                self.commands.append(key)
                if key=="FA" and self.writes and self.readbacks:
                    writer.write((key+self.readbacks.pop(0)+";").encode())
                elif key in self.values:
                    writer.write((key+self.values[key]+";").encode())
                else:
                    self.writes.append(key)
                    if self.accept and key.startswith("FA"):
                        self.values["FA"]=key[2:]
                        self.values["BN"]=f"{radio._BAND_NUMBER[tx.band_for(int(key[2:]))]:02d}"
                    elif self.accept and key.startswith("BN"):
                        dial={"01":"00003591000","03":"00007074000","05":"00014250000"}[key[2:]]
                        self.values.update(BN=key[2:],FA=dial,MD="2",DT="1")
                    elif self.accept and key in ("MD6","DT0"):
                        self.values[key[:2]]=key[2:]
        except (EOFError,ConnectionError):pass
        finally:writer.close()

    async def asyncTearDown(self):
        self.cat.close()
        await self.cat.wait_closed()
        for key in self.writes:self.assertRegex(key,r"^(?:FA[0-9]{11}|BN[0-9]{2}|MD6|DT0)$")

    async def test_entry_and_calibration_preserve_current_band(self):
        self.values.update(FA="00003591000",BN="01",MD="1",DT="1")
        for _ in range(2):
            result=await session.execute(dict(action="prepareData"))
            self.assertEqual((result["dial"],result["band"]),(3591000,"80m"))
        self.assertLess(self.commands.index("MD6"),self.commands.index("DT"))
        self.assertEqual(self.writes,["MD6","DT0"])
        result=await session.execute(dict(action="prepareData",band="20m",expected=3591000))
        self.assertEqual((result["dial"],result["band"]),(14250000,"20m"))
        await session.execute(dict(action="prepareData",band="20m",expected=14250000))
        self.assertEqual(self.writes,["MD6","DT0","BN05","MD6","DT0"])

    async def test_restoring_saved_gateways_cannot_change_band(self):
        self.values.update(FA="00003591000",BN="01",MD="1")
        for mode,bw in (("VARA HF","2300"),("ARDOP","500MAX")):
            q=dict(self.request,mode=mode,bandwidth=bw,sameBand=True)
            result=await session.execute(q)
            self.assertTrue(result["held"])
            self.assertEqual(result["dial"],3591000)
        self.assertFalse(self.writes)
        self.assertEqual((await session.execute(self.request))["dial"],7066500)
        self.assertEqual(self.writes,["FA00007066500","MD6","DT0"])

    async def test_calibration_rejects_stale_or_unsafe_requests(self):
        q=dict(action="prepareData",band="80m",expected=7074000)
        with self.assertRaises(ValueError):await session.execute(dict(q,band="2m"))
        with self.assertRaises(ValueError):await session.execute(dict(q,expected=None))
        with self.assertRaises(tx.Fault):await session.execute(dict(q,expected=14250000))
        for key in ("TQ","TS","FT","XT"):
            self.values[key]="1"
            with self.assertRaises(tx.Fault):await session.execute(q)
            self.values[key]="0"
        with patch.object(radio,"connections",return_value=1):
            with self.assertRaises(tx.Fault):await session.execute(q)
        tx.Ownership(self.root).set(keyed=True)
        with self.assertRaises(tx.Fault):await session.execute(q)
        self.assertFalse(self.writes)

    async def test_tune_once_and_verify_exact_dial(self):
        for _ in range(2):
            result=await session.execute(self.request)
            self.assertEqual(result["dial"],7066500)
        self.assertEqual(self.writes,["FA00007066500"])
        self.assertGreaterEqual(self.commands.count("FA"),4)
        self.assertFalse(list(self.root.iterdir()))

    async def test_refused_write_does_not_retry(self):
        self.accept=False
        with self.assertRaisesRegex(tx.Fault,"7074000.*7066500"):
            await session.execute(self.request)
        self.assertEqual(len(self.writes),1)

    async def test_vara_to_ardop_late_dial(self):
        self.values["FA"]="00007100500"
        self.readbacks=["00007100500","00007100500"]
        q=dict(self.request,mode="ARDOP",target="KO0OOO",dial=7090000,
               bandwidth="500MAX")
        for _ in range(2):
            self.assertEqual((await session.execute(q))["dial"],7090000)
        self.assertEqual(self.writes,["FA00007090000"])

    async def test_ardop_to_vara_and_another_gateway(self):
        q=dict(self.request,mode="VARA HF",target="AJ7C",dial=7100500,
               bandwidth="2750")
        self.values["FA"]="00007090000"
        self.assertEqual((await session.execute(q))["dial"],7100500)
        q.update(target="N0XYZ",dial=14101200,bandwidth="2300")
        self.assertEqual((await session.execute(q))["dial"],14101200)
        self.assertEqual(self.writes,["FA00007100500","FA00014101200"])

    async def test_unstable_dial_is_not_confirmed(self):
        self.readbacks=["00007066500","00007074000"]
        with self.assertRaisesRegex(tx.Fault,"Could not confirm"):
            await session.execute(self.request)
        self.assertEqual(self.writes,["FA00007066500"])

    async def test_busy_and_unresolved(self):
        for key in ("TQ","TS","FT","XT"):
            self.values[key]="1"
            with self.assertRaises(tx.Fault):await session.execute(self.request)
            self.values[key]="0"
        with patch.object(radio,"connections",return_value=1):
            with self.assertRaises(tx.Fault):await session.execute(self.request)
        tx.Ownership(self.root).set(keyed=True)
        with self.assertRaises(tx.Fault):await session.execute(self.request)
        self.assertFalse(self.writes)

    async def test_invalid(self):
        for update in (dict(dial=7299900),dict(dial=3350000),dict(dial="7066500;TX;"),
                       dict(target=""),dict(bandwidth="999MAX")):
            with self.assertRaises(ValueError):await session.execute(dict(self.request,**update))
        self.assertFalse(self.commands)


if __name__=="__main__":
    unittest.main()
