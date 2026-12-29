"""B2F exchange through session.execute and the guarded bridge. Local fixtures only."""
import array
import asyncio
import cmath
import contextlib
import hashlib
import json
import os
from pathlib import Path
import tempfile
import subprocess
import time
from unittest.mock import patch

import bridge
import radio
import session
import vara_hf
from test_guard import Guard, tx
import verify_arq as arq
import verify_pat as pat


class Fixture(arq.Station):
    cat_io = Guard.cat_io
    # Feed silence to the listening station while Pat prepares the Outbox.
    link = None
    holdoff_until = 0.

    def reply(self, cmd):
        result = Guard.reply(self, cmd)
        if cmd == "RX":
            # K4 receiver audio can resume well before the TQ indication.
            # Use the same 450 ms test delay as the FT8 ownership test.
            self.holdoff_until = time.monotonic() + .45
        if cmd == "TQ" and time.monotonic() < self.holdoff_until:
            return "TQ1;"
        return result

    def __init__(self, call, port):
        super().__init__(call, port)
        self.cmds = []
        self.burst = bytearray()
        self.values = dict(FA="00014100000", MD="6", DT="0", FT="0", XT="0", TQ="0", TS="0",
                           MG="061", CP="020", LI="0000001", TE="+06-12-08-06+02+10+14+16", BG="000")

    async def audio_io(self, reader, writer):
        try:
            assert await reader.readexactly(96) == b"0"*96
            writer.write(bridge.packet(bytes(3)+b"TS0;"))
            while True:
                p = await bridge.read_frame(reader)
                if p[0] == 1:
                    assert self.keyed
                    self.burst.extend(bridge.main_pcm(p))
                    self.audio.append(p)
                    continue
                commands = p[3:].decode().split(";")
                if "SL0" in commands:
                    self.link = writer
                if "TX" in commands:
                    assert not self.keyed
                    self.burst.clear()
                    self.keys += 1
                    self.keyed = True
                if "RX" in commands:
                    self.keyed = False
                text = "".join(self.reply(c) for c in commands)
                if text:
                    writer.write(bridge.packet(bytes(3)+text.encode()))
        except (EOFError, ConnectionError):
            pass
        finally:
            writer.close()


def check_morse(burst):
    # Decode both FSK tones from the actual K4-facing stereo audio. ardopcf
    # sends 768 samples per dot with six spaces between letters and a tail.
    code=["-.", "-----", ".-", "-...", "-.-."]  # N0ABC
    letters=["0".join("111" if x=="-" else "1" for x in c) for c in code]
    expected="0"*6+("0"*6).join(letters)+"0"*12
    samples=array.array("h",burst)
    assert len(samples)>=len(expected)*768, (len(samples),len(expected)*768)
    tones=[[cmath.exp(-2j*cmath.pi*n*f/12000) for n in range(512)] for f in (1390.625,1609.375)]
    bits=""
    for offset in range(0,len(expected)*768,768):
        block=samples[offset+128:offset+640]
        low,high=[abs(sum(x*z for x,z in zip(block,tone))) for tone in tones]
        assert max(low,high)>4*min(low,high), (offset,low,high)
        bits+="1" if high>low else "0"
    assert bits==expected,(bits,expected)
    print("Decoded N0ABC and complete CW tail from K4 audio:",len(samples)/12000,"seconds",flush=True)


def check_vara_morse(burst):
    # Decode N0ABC on the 1500 Hz tone after the actual bridge and gain ramp.
    # Sample every 5 ms to distinguish 60 ms dots from the old 42.7 ms dots.
    import itertools
    pcm=array.array("h",burst)
    basis=[cmath.exp(-2j*cmath.pi*n*1500/12000) for n in range(60)]
    levels=[abs(sum(x*z for x,z in zip(pcm[k:k+60],basis))) for k in range(0,len(pcm)-59,60)]
    threshold=max(levels)*.5
    pulses=[(on,len(list(group))) for on,group in itertools.groupby(x>threshold for x in levels)]
    text=""
    for on,count in pulses:
        if on:
            assert min(abs(count-12),abs(count-36))<=1, (count,pulses[-10:])
            text+="." if count<24 else "-"
        elif count>24:
            text+=" "
    assert text.strip()=="-. ----- .- -... -.-.",text
    print("Decoded VARA HF N0ABC at 20 WPM on the K4 audio link",flush=True)


async def exchange(a,b,unanswered=0,no_cw=False,vara=None):
    if unanswered:
        # No listening peer. Count actual modem key-ups, not UI messages.
        q = dict(action="connect", call=a.call, grid="CN87", bandwidth="2000MAX",
                 target=b.call, dial=int(a.values["FA"]), confirm="SEND",
                 connectRequests=unanswered, useSaved=True, rows=[])
        if vara:
            q.update(mode="VARA HF",bandwidth=vara,cwId=not no_cw)
        result = await session.execute(q)
        expected="VARA HF could not establish the link" if vara else "ARDOP connect timed out"
        assert result["status"].startswith(expected),result
        if vara and not no_cw:
            check_vara_morse(a.burst)
        calls=a.keys-int(bool(vara) and not no_cw)
        assert calls==unanswered and b.keys==0 and not a.keyed,(a.keys,b.keys)
        assert not (session.WORK/"live-ptt-owner.json").exists()
        print("Unanswered calls",calls,result["status"],flush=True)
        return
    for n,(s,peer) in enumerate(((a,b),(b,a))):
        s.rows = [dict(id=str(n)*32, folder="Outbox", subject="Guarded test", body="Hello "+peer.call,
                       time="2026-12-17 12:00:00", to=peer.call, cc="", files=[dict(name="test.txt",data="S0Q=")],
                       **{"from":s.call})]
    options=dict(mode="VARA HF",bandwidth=vara) if vara else dict(bandwidth="2000MAX")
    await pat.invoke(b,"stage",options)
    listener = asyncio.create_task(pat.invoke(b,"listen",options))
    try:
        await asyncio.sleep(3)
        if listener.done():
            listener.result()
        q = dict(action="connect", call=a.call, grid="CN87", target=b.call,**options,
                 dial=int(a.values["FA"]), confirm="SEND", useSaved=True, rows=a.rows)
        if vara and vara_hf.ready(session.WORK):
            q["wave"]="2027"
        if no_cw:
            q["cwId"]=False
        result = await session.execute(q)
        print(result,flush=True)
        assert result["status"] == "Exchange complete" and result["commit"]
        assert result["sent"] == [a.rows[0]["id"]]
        assert result["inbox"][0]["body"].strip() == b.rows[0]["body"]
        assert result["inbox"][0]["files"] == b.rows[0]["files"]
        restored = await session.execute(dict(q, action="recover"))
        assert (restored["inbox"],restored["sent"]) == (result["inbox"],result["sent"])
        assert not a.keyed and not (session.WORK/"live-ptt-owner.json").exists()
        if vara:
            assert result["mode"]=="VARA HF" and restored["mode"]=="VARA HF"
            assert a.keys and b.keys and a.burst
            if no_cw:
                assert len(a.burst)<2*24000, "Unexpected VARA CW burst"
            else:
                check_vara_morse(a.burst)
        elif no_cw:
            assert 0<len(a.burst)<2*24000, "Unexpected CW burst"
        else:
            check_morse(a.burst)
        assert not list(session.WORK.glob("*.log"))
        assert not any(b"simulation-only" in f.read_bytes() for f in session.WORK.rglob("*") if f.is_file())
        await asyncio.sleep(3)
        other = await pat.invoke(b,"collect",options)
        assert other["inbox"][0]["body"].strip() == a.rows[0]["body"]
        assert other["inbox"][0]["files"] == a.rows[0]["files"]
        assert other["sent"] == [b.rows[0]["id"]]
        print("Guarded Pat session and recovery passed",a.keys,b.keys,flush=True)
    finally:
        listener.cancel()
        await asyncio.gather(listener,return_exceptions=True)


async def peer_disconnect(a,b):
    # Return immediately on DISCONNECTED, before our modem even finishes END.
    # Exercise the real busy detector, delayed final ID and host socket closure.
    async def host(work,request,action,timeout):
        assert action=="connect"
        await asyncio.gather(a.attach(),b.attach())
        a.command("CWID TRUE")
        b.command("CWID TRUE")
        await asyncio.sleep(.5)
        a.command("ARQCALL "+b.call+" 3")
        await asyncio.gather(a.expect(b"CONNECTED "),b.expect(b"CONNECTED "))
        await b.transfer(a,b"Goodbye")
        b.command("DISCONNECT")
        await a.expect(b"DISCONNECTED")
        for writer in a.hosts:
            writer.close()
        return {}
    q=dict(action="connect",target=b.call,dial=int(a.values["FA"]),bandwidth="500MAX")
    with patch.object(session,"invoke",host):
        result=await asyncio.wait_for(session.exchange(session.WORK,q),90)
    assert not result, result
    assert not a.keyed and not (session.WORK/"live-ptt-owner.json").exists()
    check_morse(a.burst)
    print("Peer-initiated disconnect passed",flush=True)


async def run(unanswered=0,no_cw=False,peer_first=False,vara=None,synthetic_tables=False):
    if Path("/opt/k4-pat").exists() or Path("/usr/sbin/ksrv").exists():
        raise RuntimeError("Use a development host without a radio installation")
    port = 22000+os.getpid()%16000
    a,b = Fixture("N0ABC",port),arq.Station("N0XYZ",port+10)
    session.WORK = Path.cwd()/"engine"
    session.WORK.mkdir(mode=0o700)
    Path("panel").mkdir(mode=0o700)
    helper=await asyncio.create_subprocess_exec(*arq.EMULATE,str(pat.BIN),"--panel",
        stdin=asyncio.subprocess.PIPE,stdout=asyncio.subprocess.PIPE)
    payload=json.dumps(dict(op="remember",call=a.call,password="simulation-only")).encode()
    data,_=await helper.communicate(payload+b"\n")
    assert helper.returncode==0 and json.loads(data)=={"ok":True}
    session.PORT = port
    session.APP = pat.BIN.parent
    if vara:
        b.modem_command=[str(session.APP/"xara-k4"),str(b.port),b.call,vara,"Legacy","-","3"]
    if synthetic_tables:
        # Artificial tables exercise the alternate loader, not interoperability.
        # Never use these files on a radio. Temporary directory, loopback only.
        tool=arq.HERE/"research/xaranext/target/x86_64-unknown-linux-musl/debug/xara-keygen"
        subprocess.run([*arq.EMULATE,str(tool),"--name","k4-fixture","--out","fixture"],check=True)
        tables=session.WORK/"vara-2027"
        tables.mkdir()
        fixtures={}
        for name in vara_hf.TABLES:
            raw=(Path("fixture/hf_keying")/name).read_bytes()
            (tables/name).write_bytes(raw)
            fixtures[name]=hashlib.sha256(raw).hexdigest()
        b.modem_command[-3:-1]=["2027",str(tables)]
        print("Synthetic waveform tables only",flush=True)
    auth = session.WORK/"remote-auth"
    auth.write_bytes(b"0"*96)
    auth.chmod(0o600)
    tx.save_cal(session.WORK,"20m",tx.context(a.values,14100000,False),.125)
    cat = await asyncio.start_server(a.cat_io,"127.0.0.1",0)
    audio = await asyncio.start_server(a.audio_io,"127.0.0.1",0)
    connect = asyncio.open_connection
    spawn = asyncio.create_subprocess_exec

    def local(host=None,port=None,*,sock=None):
        if sock is not None:
            return connect(sock=sock)
        assert host == "127.0.0.1"
        if peer_first and port in (a.port,a.port+1,b.port,b.port+1):
            return connect(host,port)
        return connect(*{9200:cat,9205:audio}[port].sockets[0].getsockname())

    def emulate(program,*args,**kw):
        prefix = arq.EMULATE if Path(program).name in ("k4-engine","ardopcf-k4","xara-k4") else []
        if Path(program).name in ("ardopcf-k4","xara-k4"):
            kw.update(stdout=None,stderr=None)  # synthetic fixture diagnostics only
        return spawn(*prefix,program,*args,**kw)

    with contextlib.ExitStack() as stack:
        if synthetic_tables:
            stack.enter_context(patch.object(vara_hf,"TABLES",fixtures))
        stack.enter_context(patch.object(asyncio,"open_connection",local))
        stack.enter_context(patch.object(asyncio,"create_subprocess_exec",emulate))
        stack.enter_context(patch.object(radio,"connections",lambda p:int(a.link is not None)))
        test=peer_disconnect(a,b) if peer_first else exchange(a,b,unanswered,no_cw,vara)
        # A running VARA peer can respond to the initial link request even
        # without a Pat listener. Simulate a silent channel for this test.
        if unanswered:
            b.link=None
        tasks = [asyncio.create_task(c) for c in (arq.channel(a,b),test)]
        if not unanswered:
            tasks.insert(0,asyncio.create_task(b.radio()))
        try:
            done,_ = await asyncio.wait(tasks,timeout=480 if vara else 240,return_when=asyncio.FIRST_COMPLETED)
            # Channel teardown can overlap the final Pat mailbox collection.
            for task in done:
                if task is tasks[-2] and a.link and a.link.is_closing():
                    with contextlib.suppress(ConnectionError):
                        task.result()
                    await asyncio.wait_for(tasks[-1],15)
                else:
                    task.result()
            assert tasks[-1].done(),"Timed out"
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks,return_exceptions=True)
            for sock in cat,audio:
                sock.close()
                await sock.wait_closed()


if __name__=="__main__":
    import argparse
    parser=argparse.ArgumentParser()
    mode=parser.add_mutually_exclusive_group()
    mode.add_argument("--unanswered",type=int,choices=range(2,16),default=0)
    parser.add_argument("--no-cw",action="store_true")
    mode.add_argument("--peer-first",action="store_true")
    parser.add_argument("--vara",choices=["500","2300","2750"])
    parser.add_argument("--synthetic-tables",action="store_true")
    args=parser.parse_args()
    if args.vara and args.peer_first:
        parser.error("--peer-first requires ARDOP")
    if args.no_cw and ((args.unanswered and not args.vara) or args.peer_first):
        parser.error("--no-cw requires a normal exchange or unanswered VARA HF call")
    if args.synthetic_tables and not args.vara:
        parser.error("--synthetic-tables requires --vara")
    with tempfile.TemporaryDirectory() as folder:
        os.chdir(folder)
        asyncio.run(run(args.unanswered,args.no_cw,args.peer_first,args.vara,args.synthetic_tables))
