"""Offline checks for the forecast worker and its private cache."""
import datetime as dt
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import propagation as p

NOW = p.stamp(dt.datetime(2026,12,18,2,15))
WWV = """:Issued: 2026 Dec 18 0005 UTC
Solar flux 86 and estimated planetary A-index 5.
The estimated planetary K-index at 0000 UTC on 18 December was 2.33."""
OUTLOOK = """:Issued: 2026 Dec 18 0030 UTC
NOAA Kp index breakdown Dec 18-Dec 20 2026
"""+ "\n".join("%02d-%02dUT    1.67   5.00 (G1)   3.33"%(i,(i+3)%24) for i in range(0,24,3))
REGIONAL = """:Product: 3-day Space Weather Predictions daypre.txt
:Issued: 2026 Dec 17 2200 UTC
:Prediction_dates:   2026 Dec 18   2026 Dec 19   2026 Dec 20
A_Planetary 10 10 25
Mid/Minor_Storm 5 10 25
Mid/Major-Severe_Storm 1 1 5
High/Minor_Storm 30 30 25
High/Major-Severe_Storm 25 35 65
:10cm_flux:
   88 92 92
""" + "\n".join("%s/%02d-%02dUT   2 3 4"%(region,i,(i+3)%24)
                for region in ("Mid","High") for i in range(0,24,3)) + "\n=====\nService footer\n"


class Forecast(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.row = dict(id="test",subject="INQUIRY: PROP_WWV",body=WWV,**{"from":"SERVICE"})
        self.regional = dict(self.row,subject="INQUIRY - "+p.URL["regional"],body=REGIONAL)

    def test_feeds(self):
        data = {k:p.parse_feed(k,text,NOW) for k,text in [("wwv",WWV),("outlook",OUTLOOK)]}
        self.assertEqual(data["wwv"]["kp"],2.33)
        self.assertEqual(len(data["outlook"]["kp"]),24)
        p.trim(data,NOW+86400)
        self.assertNotIn("wwv",data)
        self.assertEqual(len(data["outlook"]["kp"]),16)
        p.trim(data,NOW+3*86400)
        self.assertNotIn("outlook",data)
        for text in (WWV.replace("86","990"),WWV.replace("2.33","9.99"),"invalid"):
            with self.assertRaises(ValueError):
                p.parse_feed("wwv",text,NOW)
        with self.assertRaises(ValueError):
            p.parse_feed("outlook",OUTLOOK[:-15],NOW)

    def test_offline(self):
        data = {"wwv":p.parse_feed("wwv",WWV,NOW)}
        with patch.object(p,"fetch",side_effect=OSError):
            ok,failed=p.refresh(data,NOW)
            self.assertFalse(ok)
            self.assertEqual(len(failed),len(p.URL))
            self.assertEqual(data["wwv"]["sfi"],86)
            self.assertEqual(p.refresh(data,NOW+60),([],[]))

    def test_solar_horizon_and_bad_clock(self):
        months={"%04d-%02d"%(y,m):70 for y in [2026,2027,2028] for m in range(1,13)}
        data={"solar":{"values":months,"at":NOW},"wwv":p.parse_feed("wwv",WWV,NOW)}
        p.trim(data,12345)
        self.assertEqual(len(data["solar"]["values"]),36)
        self.assertIn("wwv",data)
        p.trim(data,NOW)
        self.assertEqual(len(data["solar"]["values"]),13)
        self.assertEqual(max(data["solar"]["values"]),"2027-12")
        self.assertEqual(p.summary(data,NOW,months)["solarAt"],NOW)

    def test_catalog_outlook_and_ambiguous_mail(self):
        row=dict(self.row,subject="PROP_3DAY",body=OUTLOOK)
        self.assertFalse(p.ingest(self.root,[dict(row,cc="N0XYZ")],["PROP_3DAY"],now=NOW))
        self.assertEqual(p.ingest(self.root,[row],["PROP_3DAY"],now=NOW),{"PROP_3DAY":"test"})
        replies=[]
        p.worker(dict(action="report",code="PROP_3DAY"),self.root,replies.append,NOW)
        self.assertEqual(replies,[{"row":row}])
        with p.Cache(self.root) as c:
            self.assertEqual(p.summary(c.data,NOW,{})["kpHours"][:2],[1.67,1.67])

    def test_grid_absorption(self):
        self.assertEqual(p.position("CN87"),(47.5,-123))
        with self.assertRaises(ValueError):
            p.position("ZZ99")
        text="# Product Valid At : 2026-12-18 02:08 UTC\n"
        text+="\n".join(str(n)+" | "+" ".join(["8.0"]*90) for n in range(89,-90,-2))
        drap=p.parse_feed("drap",text,NOW)
        self.assertEqual(p.absorption(drap,(25,178),(25,-179)),8)
        self.assertTrue(all(abs(x)>175 for _,x in p.path_points((25,178),(25,-179))))
        with self.assertRaises(ValueError):
            p.parse_feed("drap",text,NOW+920)

    def test_regional_service_reply_and_expiry(self):
        row=self.regional
        with p.Cache(self.root) as cache:
            cache.data["outlook"]=dict(p.parse_feed("outlook",OUTLOOK,NOW),source="Internet")
            cache.save()
        self.assertEqual(p.ingest(self.root,[row],["PROP_3DAY"],now=NOW),{"PROP_3DAY":"test"})
        with p.Cache(self.root) as cache:
            data=cache.data
            info=p.summary(data,NOW,{})
            self.assertEqual(info["kpHours"][0],1.67)
            self.assertEqual(info["outlookSource"],"Internet")
            today=info["regional"]["2026-12-18"]
            self.assertEqual((today["sfi"],today["a"],today["Mid"]["storm"],today["High"]["storm"]),(88,10,6,55))
            self.assertEqual(today["High"]["k"],[2]*8)
            self.assertNotIn("sfi",info)
            self.assertEqual(data["reports"]["PROP_3DAY"]["row"],row)
            p.apply_reading(data,"regional",p.parse_feed("regional",REGIONAL,NOW),"Internet")
            self.assertEqual(data["regional"]["days"]["2026-12-18"]["source"],"Radio")
            p.trim(data,NOW+86400)
            self.assertNotIn("2026-12-18",data["regional"]["days"])
            p.trim(data,NOW+3*86400)
            self.assertNotIn("regional",data)
            self.assertNotIn("PROP_3DAY",data["reports"])

    def test_reject_wrong_incomplete_or_unrequested_regional(self):
        for row in [dict(self.regional,subject=self.regional["subject"]+"?redirect"),
                    dict(self.regional,**{"from":"other"}),dict(self.regional,files=[1]),
                    dict(self.regional,cc="N0ABC")]+[
                dict(self.regional,body=REGIONAL.replace(k,v)) for k,v in (
                  ("2026 Dec 19","2026 Dec 21"),("Mid/00-03UT","Mid/03-06UT"),
                  ("High/21-00UT","High/21-01UT"),("88 92","4 92"),
                  ("30 30 25","90 30 25"),("Mid/15-18UT   2","Mid/15-18UT   12"))]:
            self.assertFalse(p.ingest(self.root,[row],["PROP_3DAY"],now=NOW))
        self.assertFalse(p.ingest(self.root,[self.regional],["PROP_WWV"],now=NOW))
        self.assertFalse(p.ingest(self.root,[self.regional],["PROP_3DAY"],now=NOW+3*86400))
        self.assertFalse(p.ingest(self.root,[self.regional],[],now=NOW))
        wwv=dict(self.row,subject="INQUIRY - "+p.URL["wwv"])
        self.assertTrue(p.ingest(self.root,[wwv],["PROP_WWV"],now=NOW))

    def test_storm_weighted_scores_and_fallback(self):
        self.assertEqual(p.forecast_region((40,-115),(40,-95)),"Mid")
        self.assertEqual(p.forecast_region((48,-120),(52,12)),"High")
        self.assertEqual(p.forecast_region((-69,130),(-74,140)),"High")
        self.assertEqual(p.score_paths([100,0,255,80],[{"Mid":{"storm":6}}]*3+[None],"Mid"),[94,0,255,80])
        p.ingest(self.root,[self.regional],["PROP_3DAY"],now=NOW)
        keys=["DM13/7100000","BP64/14103000"]
        q=dict(grid="CN87",keys=keys)
        output={}
        def read(v):
            output.update(v["paths"])
        def model(c,deck,n):
            return [bytes([93]*24).hex()]*n
        with p.Cache(self.root) as cache:
            for _ in range(2):
                p.estimate(cache,q,NOW,{"2026-12":72},read,model)
                self.assertEqual(output[keys[0]][0][0],87)
                self.assertEqual(output[keys[0]][0][-1],83)
                self.assertEqual(output[keys[1]][0][0],42)
                self.assertEqual(output[keys[0]][2],[93]*24)
            p.trim(cache.data,NOW+3*86400)
            p.estimate(cache,q,NOW+3*86400,{"2026-12":72},read,model)
            self.assertEqual(output[keys[0]][0],[93]*24)

    def test_service(self):
        for message in [dict(self.row,body="junk"),dict(self.row,files=[1]),
                        dict(self.row,**{"from":"SERVICE@example.org"}),dict(self.row,subject="ignored")]:
            self.assertEqual(p.ingest(self.root,[message],["PROP_WWV"],now=NOW),{})
        self.assertEqual(p.ingest(self.root,[self.row],[],now=NOW),{})
        self.assertEqual(p.ingest(self.root,[self.row],["PROP_WWV"],now=NOW),{"PROP_WWV":"test"})
        with p.Cache(self.root) as cache:
            self.assertEqual(cache.data["reports"]["PROP_WWV"]["row"],self.row)
            self.assertEqual(cache.data["wwv"]["source"],"Radio")
        self.assertEqual(p.ingest(self.root,[self.row],["PROP_WWV"],now=NOW+86400),{})
        with p.Cache(self.root) as cache:
            self.assertNotIn("PROP_WWV",cache.data["reports"])

    def test_greeting(self):
        data=b"{SFI = 102 On 2026-12-18 01:00 UTC}\r\n[WL2K-5.0]\r\n;PQ: private"
        self.assertEqual(set(p.greeting(data,NOW)),{"at","sfi"})
        self.assertIsNone(p.greeting(b";PQ: private\n"+data,NOW))
        self.assertIsNone(p.greeting(data,NOW+86400))

    def test_model(self):
        reference=Path("build/voa/reference")
        if not reference.is_dir():
            reference=Path("build/voa/voacapl-v.0.7.6/tests/p2p")
        if not reference.is_dir():
            self.skipTest("Optional upstream reference deck missing")
        app=Path("dist/k4-pat").resolve()
        with p.Cache(self.root) as c:
            actual=p.run_model(c,(reference/"test01.dat").read_text(),9,app,["qemu-x86_64"])
            expected=p.reliability((reference/"test01.out").read_text(),9)
            differences=[abs(a-b) for a,b in zip(bytes.fromhex("".join(actual)),bytes.fromhex("".join(expected)))]
            self.assertEqual(len(differences),216)
            self.assertLessEqual(max(differences),2)
            self.assertLess(sum(differences),20)
            self.assertEqual(list(c.root.iterdir()),[])

    def test_rollover_and_invalidation(self):
        now=p.stamp(dt.datetime(2026,12,31,23))
        key="FN31/14103000"
        calls=[]
        def predict(c,deck,count):
            calls.append(deck)
            return [bytes(range(24)).hex()]*count
        q=dict(grid="CN87",keys=[key,key,"INVALID/7000000"],universe=[key])
        out=[]
        with p.Cache(self.root) as c:
            for w in (10,10,50):
                p.estimate(c,dict(q,watts=w),now,{"2026-12":72,"2027-01":71},out.append,predict)
            self.assertEqual(len(calls),4)
            self.assertEqual(out[-1]["paths"][key][0][:3],[23,0,1])
            p.trim(c.data,now+3600)
            self.assertEqual(list(c.data["paths"]),["2027-01"])
            p.estimate(c,dict(q,keys=[],universe=[]),now+3600,{"2027-01":71},out.append,predict)
            self.assertFalse(c.data["paths"]["2027-01"])

    def test_cache_budget_atomicity_and_clear(self):
        sibling=self.root/"mail.json"
        sibling.write_text("untouched")
        with p.Cache(self.root) as c:
            c.data["paths"]={"2026-12":{str(i):"aa"*24 for i in range(40000)}}
            c.save()
            old=c.state.read_bytes()
            self.assertLess(len(old),p.SNAPSHOT)
            self.assertLess(p.SNAPSHOT*2+p.SCRATCH+65536,p.LIMIT)
            with patch.object(p.os,"replace",side_effect=OSError):
                c.data["test"]=1
                with self.assertRaises(OSError):
                    c.save()
                self.assertEqual(c.state.read_bytes(),old)
            c.tmp.write_text("interrupted write")
            for path in c.scratch:
                path.write_text("orphan")
        p.worker(dict(action="clear"),self.root,lambda r:None,NOW)
        self.assertEqual(list(c.root.iterdir()),[])
        self.assertEqual(sibling.read_text(),"untouched")

    def test_year(self):
        with p.Cache(self.root) as cache:
            for i in range(366):
                now=NOW+i*86400
                m=p.utc(now).strftime("%Y-%m")
                cache.data.setdefault("paths",{})[m]={"path":"ff"*24}
                p.trim(cache.data,now)
                cache.save()
                self.assertEqual(list(cache.data["paths"]),[m])
                self.assertLess(len(cache.last),256)


if __name__=="__main__":
    unittest.main()
