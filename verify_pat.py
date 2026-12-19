"""Local Pat-to-Pat ARDOP session through two x86 modems, no radio or CMS."""
import asyncio
import json
import os
from pathlib import Path
import tempfile
import verify_arq as arq

ROOT=Path(__file__).resolve().parent
BIN=ROOT/"k4-engine" if (ROOT/"k4-engine").exists() else ROOT/"dist/k4-pat/k4-engine"

async def invoke(s, action, extra=None):
    path=Path(s.call).resolve()
    path.mkdir(exist_ok=True)
    req=dict(action=action,call=s.call,grid="CN87",port=s.port,bandwidth="500MAX",rows=s.rows)
    req.update(extra or {})
    proc=await asyncio.create_subprocess_exec(*arq.EMULATE,str(BIN),cwd=path,
         env=dict(HOME=str(path),PATH="/usr/bin:/bin"),stdin=asyncio.subprocess.PIPE)
    try:
        await proc.communicate(json.dumps(req).encode())
        assert proc.returncode==0,(s.call,action,proc.returncode)
        return json.loads((path/"result.json").read_bytes())
    finally:
        if proc.returncode is None:
            proc.kill()
            await proc.wait()

async def test(a,b):
    for i,(s,d) in enumerate(((a,b),(b,a))):
        s.rows=[dict(id=str(i)*32,folder="Outbox",subject="K4 Pat",body="Hello from "+s.call,
            time="2026-12-17 12:00:00",to=d.call,cc="",files=[dict(name="test.txt",data="S0Q=")],**{"from":s.call})]
        await invoke(s,"stage")
    print(await invoke(a,"probe",{"password":"test-only"}),flush=True)
    listener=asyncio.create_task(invoke(b,"listen"))
    try:
        await asyncio.sleep(3)
        if listener.done():listener.result()
        await invoke(a,"connect",dict(target=b.call))
        await asyncio.sleep(4)
    finally:
        listener.cancel()
        await asyncio.gather(listener,return_exceptions=True)
    for s,d in ((a,b),(b,a)):
        r=await invoke(s,"collect")
        print(s.call,r,flush=True)
        assert r["sent"]==[s.rows[0]["id"]]
        assert r["inbox"][0]["body"].strip()==d.rows[0]["body"]
        assert r["inbox"][0]["files"]==d.rows[0]["files"]
    print("Pat B2F over ARDOP passed",a.keys,b.keys,flush=True)

async def run():
    port=22000+os.getpid()%16000
    a,b=arq.Station("N0ABC",port),arq.Station("N0XYZ",port+10)
    tasks=[asyncio.create_task(f) for f in (a.radio(),b.radio(),arq.channel(a,b),test(a,b))]
    try:
        done,_=await asyncio.wait(tasks,timeout=300,return_when=asyncio.FIRST_COMPLETED)
        for t in done:t.result()
        assert tasks[-1] in done,"Timed out"
    finally:
        for t in tasks:t.cancel()
        await asyncio.gather(*tasks,return_exceptions=True)

if __name__=="__main__":
    with tempfile.TemporaryDirectory() as folder:
        os.chdir(folder)
        asyncio.run(run())
