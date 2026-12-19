"""K4 HF path estimates. Unprivileged worker. No CAT, modem or mailbox access."""
import calendar
import datetime as dt
import fcntl
import http.client
import json
import math
import os
from pathlib import Path
import re
import resource
import subprocess
import sys
import time
import urllib.request

APP = Path(__file__).resolve().parent
WORK = Path("/var/local/k4-pat/engine")
# Two generations of the snapshot at most, plus a single bounded Fortran run.
LIMIT = 4 * 1024**2
SNAPSHOT = 1700 * 1024
SCRATCH = 384 * 1024
GRID = re.compile(r"[A-R]{2}\d{2}(?:[A-X]{2})?", re.ASCII)
SERVICE = {"PROP_WWV":"wwv", "PROP_3DAY":"outlook"}
NOAA = "https://services.swpc.noaa.gov/text/"
URL = {"wwv":NOAA+"wwv.txt", "outlook":NOAA+"3-day-forecast.txt",
       "regional":NOAA+"3-day-solar-geomag-predictions.txt",
       "drap":NOAA+"drap_global_frequencies.txt",
       "solar":"https://www.sidc.be/SILSO/FORECASTS/KFprediCM.txt"}


def encode(data):
    return json.dumps(data, separators=(",",":"), allow_nan=False).encode()


def stamp(t):
    return calendar.timegm(t.timetuple())


def utc(n):
    return dt.datetime.fromtimestamp(n,dt.timezone.utc)


def sane(now):
    return 2025 <= utc(now).year <= 2099


def position(grid):
    if not GRID.fullmatch(grid):
        raise ValueError("Invalid grid")
    lon = (ord(grid[0])-65)*20 + int(grid[2])*2 - 180
    lat = (ord(grid[1])-65)*10 + int(grid[3]) - 90
    if len(grid)==4:
        return lat+.5, lon+1
    return lat+(ord(grid[5])-64.5)/24, lon+(ord(grid[4])-64.5)/12


def path_points(a,b):
    def xyz(pt):
        lat,lon = map(math.radians,pt)
        return math.cos(lat)*math.cos(lon), math.cos(lat)*math.sin(lon), math.sin(lat)
    p,q = xyz(a),xyz(b)
    angle = math.acos(min(1,max(-1,sum(x*y for x,y in zip(p,q)))))
    # Sample along the short great-circle path, including the date line.
    steps = max(1,math.ceil(math.degrees(angle)))
    for i in range(steps+1):
        f = i/steps
        x,y,z = [u*math.sin(angle*(1-f))+v*math.sin(angle*f) for u,v in zip(p,q)]
        if abs(x)+abs(y)+abs(z)>1e-10:
            yield math.degrees(math.atan2(z,math.hypot(x,y))),math.degrees(math.atan2(y,x))


def absorption(drap, a, b):
    if not drap:
        return 0
    return max((drap["map"][min(89,int((90-lat)/2))][int((180+lon)/4)%90]
                for lat,lon in path_points(a,b)),default=0)


def forecast_months(now):
    # Index by full year/month so a December forecast never leaks into January.
    day = utc(now)
    return {(day+dt.timedelta(hours=i)).strftime("%Y-%m") for i in (0,23)}


def solar_table(text):
    table = {}
    for line in text.splitlines():
        f = line.split()
        if len(f)>=5 and f[3]==":" and re.fullmatch(r"\d{4}",f[0]):
            month = dt.datetime(int(f[0]),int(f[1]),1)
            ssn = float(f[4])
            if not 0<=ssn<=500:
                raise ValueError("Invalid sunspot number")
            table[month.strftime("%Y-%m")] = round(ssn)
    return table


def issuance(text,now):
    m = re.search(r"(?i)Issued\s*:\s*(\d{4}\s+[A-Za-z]{3}\s+\d{1,2}\s+\d{4})\s+UTC",text)
    if not m:
        raise ValueError("Missing NOAA timestamp")
    issued = stamp(dt.datetime.strptime(m[1],"%Y %b %d %H%M"))
    if not now-4*86400 < issued <= now+300:
        raise ValueError("Bulletin outside valid time")
    return issued


def regional_forecast(text, issued, now):
    """SWPC daypre.txt. Regional K is distinct from the planetary Kp product."""
    text = text.split("=====", 1)[0]
    lines = [s.strip() for s in text.splitlines() if s.strip() and not s.lstrip().startswith("#")]
    if not lines or not re.fullmatch(r":Product:\s*3-day Space Weather Predictions\s+daypre\.txt",
                                     lines[0], re.I):
        raise ValueError("Unrecognized regional forecast")
    fields = {}
    for n,line in enumerate(lines):
        # Flux occupies the next line. Other tables have one label and three columns.
        key, *values = line.split()
        if key == ":10cm_flux:" and not values and n+1 < len(lines):
            values = lines[n+1].split()
        if key in (":Prediction_dates:", "A_Planetary", ":10cm_flux:") or key.startswith(("Mid/", "High/")):
            if key in fields:
                raise ValueError("Duplicate forecast field")
            fields[key] = values
    dates = fields.get(":Prediction_dates:", [])
    if len(dates)!=9:
        raise ValueError("Missing forecast dates")
    starts = [stamp(dt.datetime.strptime(" ".join(dates[i:i+3]),"%Y %b %d")) for i in (0,3,6)]
    if (starts != [starts[0]+d*86400 for d in range(3)] or
            abs(starts[0]-issued)>86400 or starts[-1]+86400<=now):
        raise ValueError("Invalid or expired prediction dates")

    def column(name, low, high):
        values = fields.get(name, [])
        if len(values)!=3 or not all(re.fullmatch(r"\d{1,3}",v) and low<=int(v)<=high for v in values):
            raise ValueError("Invalid forecast field: "+name)
        return list(map(int,values))

    flux = column(":10cm_flux:",40,500)
    ap = column("A_Planetary",0,400)
    days = [dict(sfi=flux[i],a=ap[i]) for i in range(3)]
    for region in ("Mid","High"):
        k = [column("%s/%02d-%02dUT"%(region,h,(h+3)%24),0,9) for h in range(0,24,3)]
        minor = column(region+"/Minor_Storm",0,100)
        major = column(region+"/Major-Severe_Storm",0,100)
        for i,day in enumerate(days):
            storm = minor[i]+major[i]
            if storm>100:
                raise ValueError("Invalid regional storm probabilities")
            day[region] = dict(k=[row[i] for row in k],storm=storm)
    return dict(at=issued,days={utc(t).date().isoformat():d for t,d in zip(starts,days) if t+86400>now})


def apply_reading(data,kind,reading,source):
    previous = data.get(kind,{})
    if reading["at"]<previous.get("at",0):
        return False
    if kind=="regional":
        # The next issue can start tomorrow. Retain today's still-valid forecast.
        days = dict(previous.get("days",{}))
        for date,day in reading["days"].items():
            old=days.get(date,{})
            if old.get("at")==reading["at"] and old.get("source")=="Radio" and source=="Internet":
                continue
            days[date]=dict(day,at=reading["at"],source=source)
        data[kind]=dict(at=reading["at"],days=days)
    else:
        data[kind]=dict(reading,source=source)
    return True


def parse_feed(kind,text,now):
    if kind=="solar":
        table = solar_table(text)
        if not forecast_months(now)<=table.keys():
            raise ValueError("Missing current solar prediction")
        return dict(at=now,values=table)
    if kind=="drap":
        m = re.search(r"Product Valid At\s*:\s*(\d{4}-\d\d-\d\d \d\d:\d\d) UTC",text)
        if not m:
            raise ValueError("Missing absorption timestamp")
        issued = stamp(dt.datetime.strptime(m[1],"%Y-%m-%d %H:%M"))
        data = []
        for line in text.splitlines():
            if "|" not in line or line.startswith("#"):
                continue
            north,values = line.split("|",1)
            row = list(map(float,values.split()))
            if int(north)!=89-2*len(data) or len(row)!=90 or not all(0<=x<=100 for x in row):
                raise ValueError("Invalid absorption grid")
            data.append(row)
        if len(data)!=90 or not now-900<issued<=now+300:
            raise ValueError("No current absorption grid")
        return dict(at=issued,map=data)
    issued = issuance(text,now)
    if kind=="regional":
        return regional_forecast(text,issued,now)
    flat = " ".join(text.split())
    if kind=="wwv":
        flux = re.search(r"Solar flux (\d{1,3}) and estimated planetary A-index (\d{1,3})",flat,re.I)
        kp = re.search(r"planetary K-index at \d{4} UTC on .{1,25}? was (\d(?:\.\d+)?)",flat,re.I)
        if (not flux or not kp or not 40<=int(flux[1])<=500 or int(flux[2])>400
                or float(kp[1])>9 or issued<=now-86400):
            raise ValueError("Invalid WWV observations")
        return dict(at=issued,sfi=int(flux[1]),a=int(flux[2]),kp=float(kp[1]))
    m = re.search(r"NOAA Kp index breakdown\s+([A-Za-z]{3} \d{1,2})",flat)
    if not m:
        raise ValueError("Missing Kp outlook")
    starts = []
    for year in range(utc(issued).year-1,utc(issued).year+2):
        try:
            starts.append(stamp(dt.datetime.strptime(str(year)+" "+m[1],"%Y %b %d")))
        except ValueError:
            pass
    start = min(starts,key=lambda t:abs(t-issued))
    intervals = {}
    for line in text.splitlines():
        row = re.match(r"^\s*(\d\d)-(\d\d)UT\s+(.+)",line)
        if not row:
            continue
        hour = int(row[1])
        values = re.sub(r"\(G[1-5]\)","",row[3]).split()
        if hour not in range(0,24,3) or int(row[2])!=(hour+3)%24 or len(values)!=3:
            raise ValueError("Invalid outlook period")
        for d,v in enumerate(values):
            if not 0<=float(v)<=9:
                raise ValueError("Invalid Kp")
            intervals[str(start+(d*24+hour)*3600)] = float(v)
    if len(intervals)!=24 or abs(start-issued)>86400 or start+3*86400<=now:
        raise ValueError("Incomplete outlook")
    return dict(at=issued,kp=intervals)


def greeting(raw,now):
    # Only keep a numeric Trimode greeting from the pre-login exchange.
    head = raw[:4096].split(b";PQ:")[0].split(b"[WL2K-")[0]
    m = re.search(rb"SFI\s*=\s*(\d{2,3})\s+On\s+(\d{4}-\d\d-\d\d \d\d:\d\d) UTC",head,re.I)
    if m and 40<=int(m[1])<=500:
        issued = stamp(dt.datetime.strptime(m[2].decode(),"%Y-%m-%d %H:%M"))
        if now-86400<issued<=now+300:
            return dict(at=issued,sfi=int(m[1]))


def trim(data,now):
    if not sane(now):
        return
    for key,life in [("wwv",86400),("greeting",86400),("drap",900)]:
        if key in data and not now-life<data[key]["at"]<=now+300:
            del data[key]
    if "outlook" in data:
        kp = data["outlook"]["kp"]
        for t in list(kp):
            if int(t)+10800<=now:
                del kp[t]
        if not kp:
            del data["outlook"]
    if "regional" in data:
        days=data["regional"]["days"]
        today=utc(now).date().isoformat()
        for date in list(days):
            if date<today:
                del days[date]
        if not days:
            del data["regional"]
    month = utc(now).strftime("%Y-%m")
    if "solar" in data:
        table = data["solar"]["values"]
        data["solar"]["values"] = {m:table[m] for m in sorted(t for t in table if t>=month)[:13]}
        if not data["solar"]["values"]:
            del data["solar"]
    keep = forecast_months(now)
    for m in list(data.get("paths",{})):
        if m not in keep:
            del data["paths"][m]
    for code,r in list(data.get("reports",{}).items()):
        if r.get("kind",SERVICE.get(code)) not in data or now>=r.get("until",r["at"]+(86400 if code=="PROP_WWV" else 259200)):
            del data["reports"][code]


class Cache:
    """Single writer. Retain a good snapshot across a power loss or failed refresh."""
    def __init__(self,root):
        self.root = root/"propagation"
        self.state = self.root/"current.json"
        self.tmp = self.root/"replace.tmp"
        # VOACAPL writes an antenna pattern per endpoint alongside the run deck.
        self.scratch = [self.root/name for name in ("in.dat","out.dat","gain01.dat","gain02.dat")]

    def __enter__(self):
        self.root.mkdir(mode=0o700,exist_ok=True)
        self.fd = os.open(str(self.root),os.O_DIRECTORY|os.O_NOFOLLOW)
        try:
            if os.fstat(self.fd).st_uid!=os.geteuid():
                raise PermissionError("Cache owner mismatch")
            fcntl.flock(self.fd,fcntl.LOCK_EX)
            for path in self.scratch+[self.tmp]:
                if path.is_symlink() or path.exists():
                    path.unlink()
            self.data = {}
            self.last = b""
            if self.state.is_file() and not self.state.is_symlink() and self.state.stat().st_size<=SNAPSHOT:
                self.last = self.state.read_bytes()
                try:
                    obj = json.loads(self.last)
                    if obj.get("schema")==1:
                        self.data = obj
                except (ValueError,AttributeError):
                    pass
            self.data["schema"] = 1
            return self
        except BaseException:
            os.close(self.fd)
            raise

    def __exit__(self,*args):
        os.close(self.fd)

    def clear(self):
        if self.state.is_symlink() or self.state.exists():
            self.state.unlink()
        self.data = {}
        self.last = b""

    def save(self):
        raw = encode(self.data)
        while len(raw)>SNAPSHOT:
            paths = self.data.get("paths",{})
            m = next((m for m in sorted(paths,reverse=True) if paths[m]),None)
            if m is None:
                raise ValueError("Cache budget exceeded")
            for k in list(paths[m])[:max(1,len(paths[m])//8)]:
                del paths[m][k]
            raw = encode(self.data)
        if raw==self.last:
            return
        if self.state.exists() and self.state.stat().st_size>SNAPSHOT:
            raise ValueError("Cache needs clearing")
        try:
            with self.tmp.open("xb") as f:
                f.write(raw)
                f.flush()
                os.fsync(f.fileno())
            os.replace(str(self.tmp),str(self.state))
            os.fsync(self.fd)
            self.last = raw
        finally:
            if self.tmp.exists():
                self.tmp.unlink()


def fetch(kind):
    with urllib.request.urlopen(URL[kind],timeout=6) as response:
        if not response.geturl().startswith("https://"):
            raise ValueError("Unexpected download redirect")
        raw = response.read(100001)
    if len(raw)>100000:
        raise ValueError("Oversize bulletin")
    return raw.decode("ascii")


def refresh(data,now,manual=False):
    failures,updated = [],[]
    for kind in URL:
        if not manual and 0<=now-data.get("checked",{}).get(kind,0)<dict(
                wwv=3600,solar=86400*7,outlook=10800,regional=10800,drap=600)[kind]:
            continue
        data.setdefault("checked",{})[kind] = now
        try:
            reading = parse_feed(kind,fetch(kind),now)
            if apply_reading(data,kind,reading,"Internet"):
                updated.append(kind)
        except (OSError,ValueError,OverflowError,http.client.HTTPException):
            failures.append(kind)
    return updated,failures


def ingest(work,rows,requests,flux=None,now=None):
    """Match only explicitly requested service replies. Never block collection on a bad bulletin."""
    now = int(now or time.time())
    accepted = {}
    if not sane(now) or not (flux or requests and rows):
        return accepted
    with Cache(work) as cache:
        data = cache.data
        trim(data,now)
        if flux and flux["at"]>data.get("greeting",{}).get("at",0):
            data["greeting"] = flux
        for row in rows:
            sender = row.get("from","").upper()
            if (not re.fullmatch(r"(?:SERVICE|SYSTEM|INQUIRY|SYSTEM/SERVICE)(?:@WINLINK\.ORG)?",sender)
                    or row.get("files") or row.get("cc")):
                continue
            subject = row["subject"].strip()
            m = re.fullmatch(r"(?:INQUIRY\s*:\s*)?(PROP_WWV|PROP_3DAY)",subject.upper())
            if m:
                code=m[1]
                kind=SERVICE[code]
                if code=="PROP_3DAY" and re.search(r"(?im)^:Product:.*daypre\.txt\s*$",row["body"]):
                    kind="regional"
            else:
                # The catalog puts the NOAA source URL in the subject. Match a
                # fixed product name only. Never follow links in received mail.
                kind=next((k for k in ("regional","outlook","wwv")
                           if subject.casefold()==("INQUIRY - "+URL[k]).casefold()),None)
                if not kind:
                    continue
                code="PROP_WWV" if kind=="wwv" else "PROP_3DAY"
            if code not in requests or len(row["body"])>16384:
                continue
            try:
                reading = parse_feed(kind,row["body"],now)
            except (ValueError,OverflowError):
                continue
            if not apply_reading(data,kind,reading,"Radio"):
                continue
            report=dict(at=reading["at"],kind=kind,row=row)
            if kind=="regional":
                report["until"]=stamp(dt.datetime.strptime(max(reading["days"]),"%Y-%m-%d"))+86400
            data.setdefault("reports",{})[code] = report
            accepted[code] = row["id"]
        cache.save()
    return accepted


def cards(local,remote,month,ssn,freqs,power,noise,antenna):
    lat,lon = position(local)
    y,x = position(remote)
    def ns(a):
        return "N" if a>=0 else "S"
    def ew(a):
        return "E" if a>=0 else "W"
    def ant(n,name):
        # Antenna sample 00 uses the design and power fields for fixed gain.
        file = "samples/sample."+name
        return (f"ANTENNA   {n:5d}{n:5d}    2   30     0.000[{file:<21}]"
                f"{(90 if n==1 else 270):5.1f}{(power/1000 if n==1 else 0):10.4f}")
    return "\n".join([
        "LINEMAX      55","COEFFS    CCIR","TIME          1   24    1    1",
        f"MONTH     {month[:4]:>5}{int(month[5:]):5.2f}",f"SUNSPOT   {ssn:5.1f}",
        f"LABEL     {local:<20}{remote:<20}",
        f"CIRCUIT   {abs(lat):5.2f}{ns(lat)}{abs(lon):9.2f}{ew(lon)}{abs(y):9.2f}{ns(y)}{abs(x):9.2f}{ew(x)}  S     0",
        f"SYSTEM       1.{noise:4d}. 3.00  90. 20.0 3.00 0.10",
        "FPROB      1.00 1.00 1.00 0.00",
        ant(1,antenna),ant(2,"00"),
        "FREQUENCY "+"".join(f"{v/1e6:5.2f}" for v in freqs),
        "METHOD       30    0","EXECUTE","QUIT",""])


def reliability(text,count):
    # Method 30 prints UTC hour, MUF and up to eleven 5-column spot frequencies.
    hours = {}
    hour = None
    for line in text.splitlines():
        if line.rstrip().endswith(" FREQ"):
            hour = int(float(line[:6]))%24
        elif line.rstrip().endswith(" REL") and hour is not None:
            values = [line[11+5*n:16+5*n].strip() for n in range(count)]
            hours[hour] = [round(100*float(v)) if v and v!="-" and 0<=float(v)<=1 else 255 for v in values]
            hour = None
    if len(hours)!=24:
        raise ValueError("Incomplete VOACAP prediction")
    return [bytes(hours[h][i] for h in range(24)).hex() for i in range(count)]


def run_model(cache,deck,count,app=APP,emulator=()):
    inp,out = cache.scratch[:2]
    try:
        inp.write_text(deck,encoding="ascii")
        # Run in the cache with short relative names for legacy Fortran path limits.
        subprocess.run([*emulator,str(app/"voacapl"),"--run-dir=.",str(app),"in.dat","out.dat"],
            cwd=str(cache.root),stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,check=True,timeout=5,pass_fds=(cache.fd,),
            preexec_fn=lambda:resource.setrlimit(resource.RLIMIT_FSIZE,(SCRATCH,SCRATCH)))
        return reliability(out.read_text(encoding="ascii",errors="replace"),count)
    finally:
        for p in cache.scratch:
            if p.exists():
                p.unlink()


def summary(data,now,table):
    result = {"at":now,"hour":utc(now).hour,"ssn":table.get(utc(now).strftime("%Y-%m")),
              "bytes":len(encode(data)) if data else 0,"reports":list(data.get("reports",{}))}
    if "regional" in data:
        result["regional"]=data["regional"]["days"]
    w = data.get("wwv",{})
    s = max([data.get("greeting",{}),w],key=lambda i:i.get("at",0))
    if s:
        result.update(sfi=s["sfi"],fluxAt=s["at"],fluxSource=s.get("source","RMS"))
    if w:
        result.update(a=w["a"],kp=w["kp"],wwvAt=w["at"],source=w.get("source",""))
    if "drap" in data:
        result["drapAt"] = data["drap"]["at"]
    outlook = data.get("outlook",{})
    if outlook:
        result["outlookAt"] = outlook["at"]
        result["outlookSource"] = outlook.get("source","")
        result["kpHours"] = [outlook["kp"].get(str((now//10800+i)*10800)) for i in range(24)]
    solar = data.get("solar",{})
    if utc(now).strftime("%Y-%m") in solar.get("values",{}):
        result["solarAt"] = solar["at"]
    return result


def forecast_region(a,b):
    # Approximate centered-dipole latitude using the WMM2025 geomagnetic pole.
    # Use the high-latitude forecast if any part of the short path reaches 60°.
    pole = math.radians(80.79)
    for lat,lon in path_points(a,b):
        phi = math.radians(lat)
        z = math.sin(phi)*math.sin(pole)+math.cos(phi)*math.cos(pole)*math.cos(math.radians(lon+72.76))
        if abs(z)>=math.sin(math.radians(60)):
            return "High"
    return "Mid"


def score_paths(baseline,days,region):
    # A planning score, not an empirical probability of a completed login.
    # Weight each hourly REL by that UTC day's regional non-storm forecast.
    return [(rel*(100-day[region]["storm"])+50)//100 if day and 0<=rel<=100 else rel
            for rel,day in zip(baseline,days)]


def estimate(cache,q,now,table,send,model=run_model):
    data = cache.data
    local = q["grid"].upper()
    a = position(local)
    watts = min(1500,max(1,int(q.get("watts",50))))
    noise = [140,145,150][min(2,max(0,int(q.get("noise",1))))]
    antenna = "00" if q.get("isotropic") else "23"
    times = [(utc(now+i*3600).strftime("%Y-%m"),utc(now+i*3600).hour) for i in range(24)]
    regional = data.get("regional",{}).get("days",{})
    days = [regional.get(utc(now+i*3600).date().isoformat()) for i in range(24)]
    months = list(dict.fromkeys(m for m,h in times if m in table))
    profile = [1,local,watts,noise,antenna]
    if data.get("profile")!=profile:
        data["profile"] = profile
        data["paths"] = {}
    paths = data.setdefault("paths",{})
    for m in months:
        if data.setdefault("ssn",{}).get(m)!=table[m]:
            paths[m] = {}
        paths.setdefault(m,{})
    data["ssn"] = {m:table[m] for m in months}
    groups = {}
    for key in q.get("keys",[]):
        if not re.fullmatch(r"[A-R]{2}\d\d(?:[A-X]{2})?/[0-9]{7,8}",key,re.ASCII):
            continue
        remote,hz = key.split("/")
        if 1800000<=int(hz)<30000000 and a!=position(remote):
            groups.setdefault(remote,{})[key] = int(hz)
    if "universe" in q:
        keep = set(q["universe"])
        for m in paths:
            paths[m] = {k:t for k,t in paths[m].items() if k in keep}
    # Group a whole day's hours and up to 11 channels into one Fortran run.
    pending = {}
    failures = 0
    saved = time.monotonic()
    for idx,(remote,group) in enumerate(groups.items()):
        if not months:
            break
        destination = position(remote)
        risk = absorption(data.get("drap"),a,destination)*1e6
        region = forecast_region(a,destination) if any(days) else None
        for m in months:
            missing = [k for k in group if k not in paths[m]]
            for offset in range(0,len(missing),11):
                batch = missing[offset:offset+11]
                deck = cards(local,remote,m,table[m],[group[k] for k in batch],watts,noise,antenna)
                try:
                    values = model(cache,deck,len(batch))
                    paths[m].update(zip(batch,values))
                except (ValueError,subprocess.SubprocessError,OSError):
                    failures += 1
                    if failures>=5:
                        raise ValueError("VOACAP unavailable. Check installation.")
        for key,hz in group.items():
            vectors = {m:bytes.fromhex(paths[m][key]) for m in months if key in paths[m]}
            vector = [vectors[m][h] if m in vectors else 255 for m,h in times]
            # Keep only unadjusted monthly values on disk. Never re-weight a score.
            pending[key] = ([score_paths(vector,days,region),hz<=risk,vector,region]
                            if region else [vector,hz<=risk])
        if idx==0 or len(pending)>=20 or idx+1==len(groups):
            send({"paths":pending})
            pending = {}
        if time.monotonic()-saved>2:
            cache.save()
            saved = time.monotonic()
    cache.save()
    return failures


def emit(obj):
    print(json.dumps(obj,separators=(",",":")),flush=True)


def worker(q,root=WORK,send=emit,now=None):
    now = int(now or time.time())
    action = q["action"]
    with Cache(root) as cache:
        if action=="clear":
            cache.clear()
            send({"info":{"bytes":0},"done":True})
            return
        data = cache.data
        trim(data,now)
        if action=="report":
            report = data.get("reports",{}).get(q.get("code"))
            if report:
                send({"row":report["row"]})
            return
        if not sane(now):
            send({"error":"Check K4 UTC date and time."})
            return
        if action=="cleanup":
            cache.save()
            return
        table = solar_table((APP/"solar-baseline.txt").read_text())
        table.update(data.get("solar",{}).get("values",{}))
        send({"info":summary(data,now,table)})
        if action=="paths":
            estimate(cache,q,now,table,send)
        if action=="update" or (action=="paths" and q.get("online")):
            updated,failures = refresh(data,now,action=="update")
            trim(data,now)
            cache.save()
            table.update(data.get("solar",{}).get("values",{}))
            send({"info":summary(data,now,table),"updated":updated,"failed":failures})
            if q.get("keys") and q.get("enabled",True) and (action=="update" or set(updated)&{"drap","solar","regional"}):
                estimate(cache,q,now,table,send)
        cache.save()
        send({"done":True})


if __name__=="__main__":
    if os.geteuid()==0:
        sys.exit("Run as k4user")
    os.umask(0o077)
    os.nice(12)
    try:
        worker(json.loads(sys.stdin.buffer.readline(2000000)))
    except (OSError,ValueError,KeyError,TypeError,OverflowError,subprocess.SubprocessError):
        emit({"error":"Forecast unavailable. Check grid, UTC and cache."})
