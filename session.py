"""Run Pat in a private, recoverable B2F spool. JSON lines to the Qt panel."""
import asyncio
import contextlib
import fcntl
import json
import os
import re
import shutil
import signal
import sys
import tempfile
from pathlib import Path
import radio
import k4_radio as tx
import calibration
import vara_hf
import propagation

APP=Path(__file__).resolve().parent
WORK=Path("/var/local/k4-pat/engine")
PORT=8515
CALL=re.compile(r"(?=[A-Z0-9]*\d)(?=[A-Z0-9]*[A-Z])[A-Z0-9]{3,7}(?:-\d{1,2})?")
GRID=re.compile(r"[A-R]{2}[0-9]{2}(?:[A-X]{2})?")


def emit(**fields):
    print(json.dumps(fields,separators=(",",":")),flush=True)


def progress(text):
    emit(progress=text)


def mode(q):
    name=q.get("mode","ARDOP")
    if name not in ("ARDOP","VARA HF","Telnet"):
        raise ValueError("Choose ARDOP, VARA HF or Telnet.")
    return name


def call_limit(q):
    count=q.get("connectRequests",3)
    if type(count) is not int or not 2<=count<=15:
        raise ValueError(f"Choose 2 to 15 {mode(q)} call attempts in Setup.")
    return count


def connection_failure(work,err,transport="ARDOP"):
    """Classify Pat's private events. Never copy remote text or credentials into Logs."""
    connected=False
    try:
        with (work/"events.jsonl").open("rb") as events:
            for line in events:
                event=json.loads(line)
                if not isinstance(event,dict):
                    continue
                if event.get("what")=="connect":
                    connected=event.get("success") is True
                    if not connected:
                        detail=event.get("error")
                        if detail=="Connect timeout":
                            return transport+" connect timed out. No handshake completed."
                        if detail=="aborted while waiting for clear channel":
                            return transport+" call stopped while waiting for a clear channel."
                        if detail=="TNC closed":
                            return transport+" modem closed during the call."
                        return transport+" could not establish the link."
                elif event.get("what")=="exchange" and not event.get("success"):
                    if "secure login failed" in str(event.get("error","")).lower():
                        return transport+" connected. Winlink secure login failed."
                    return transport+" connected. Winlink mail exchange failed."
    except (OSError,ValueError):
        pass
    if connected or b"Exchange failed:" in err:
        return transport+" connected. Winlink mail exchange failed."
    if transport=="Telnet":
        return "Could not reach Winlink CMS. Check Internet access and TCP port 8772."
    if transport=="VARA HF":
        if b"VARA HF startup" in err:
            return "Pat could not initialize XaraNext."
        return "VARA HF connection or mail exchange failed."
    if b"Unable to establish connection to remote: Connect timeout" in err:
        return "ARDOP connect timed out. No handshake completed."
    if b"ARDOP TNC initialization failed:" in err:
        return "Pat could not initialize ardopcf."
    return "ARDOP connection or mail exchange failed."


def validate(q):
    if q.get("mode")=="Telnet":
        if q["action"] not in ("connect","recover","validate") or not CALL.fullmatch(q.get("call","")):
            raise ValueError("Check your callsign and Telnet action.")
        if q["action"]=="connect" and (q.get("target")!="CMS" or q.get("confirm")!="INTERNET"
                or not (q.get("password") or q.get("useSaved") is True)):
            raise ValueError("Confirm the Internet session and enter a Winlink password.")
        return
    if q["action"]=="prepareData":
        if "band" in q and (not isinstance(q["band"],str) or
                           q["band"] not in {v[2] for v in tx.BANDS} or
                           type(q.get("expected")) is not int or q["expected"]<=0):
            raise ValueError("Select a calibration band from the current VFO A display.")
        return
    if q["action"] in ("radioStatus","varaStatus","varaImport"):
        return
    if q["action"]=="calibrate":
        if q.get("confirm")!="K4 TEST" or type(q.get("dial")) is not int or not tx.band_for(q["dial"]):
            raise ValueError("Confirm a K4 TEST measurement on the current band.")
        return
    if not CALL.fullmatch(q["call"]) or not GRID.fullmatch(q["grid"]):
        raise ValueError("Set your callsign and Maidenhead grid in Setup")
    vara=mode(q)=="VARA HF"
    if vara:
        if q["bandwidth"] not in ("500","2300","2750"):
            raise ValueError("Choose a VARA HF bandwidth.")
        if q["action"] in ("probe","connect"):
            vara_hf.waveform(WORK,q.get("wave","Auto"))
    elif q["bandwidth"] not in ("200MAX","500MAX","1000MAX","2000MAX"):
        raise ValueError("Choose an ARDOP bandwidth")
    if q["action"] in ("probe","connect") and type(q.get("cwId",True)) is not bool:
        raise ValueError("Choose CW ID on or off in Setup.")
    if q["action"] in ("connect","tune"):
        if type(q.get("sameBand",False)) is not bool:
            raise ValueError("Invalid tuning request.")
        if q["action"]=="connect":
            call_limit(q)
        if not CALL.fullmatch(q["target"]) or type(q.get("dial")) is not int or not 1800000<=q["dial"]<30000000:
            raise ValueError("Check the remote callsign and HF dial in Hz")
        if q["action"]=="connect" and (q.get("confirm")!="SEND" or not (q.get("password") or q.get("useSaved") is True)):
            raise ValueError("Enter an existing Winlink password and confirm transmission")
        # Both HF modems use a 1500 Hz audio center above the DATA A dial.
        band=tx.band_for(q["dial"])
        high=q["dial"]+1500+int(q["bandwidth"] if vara else q["bandwidth"][:-3])//2
        if not band or tx.band_for(high)!=band:
            raise ValueError(mode(q)+" signal outside the K4 band limits. Check dial and bandwidth.")


async def invoke(work,q,action,timeout=20):
    params=dict(q,action=action,port=PORT)
    if action!="connect":
        params.pop("password",None)
    env=dict(HOME=str(work),PATH="/usr/bin:/bin",GOMAXPROCS="2")
    if action=="connect" and q.get("useSaved") is True:
        env["K4_STORE"]=str(WORK.parent)
    proc=await asyncio.create_subprocess_exec(str(APP/"k4-engine"),cwd=str(work),env=env,
        stdin=asyncio.subprocess.PIPE,stdout=asyncio.subprocess.PIPE if action=="connect" else asyncio.subprocess.DEVNULL,
        stderr=asyncio.subprocess.PIPE)
    try:
        trace,err=await asyncio.wait_for(proc.communicate(json.dumps(params).encode()),timeout)
        if proc.returncode:
            # Never echo protocol traces, credentials or user content into the log.
            if b"outbox:" in err:
                raise ValueError("Invalid queued message. Check sender, addresses, subject, body and files.")
            if b"saved login unavailable" in err:
                raise ValueError("Saved password unavailable. Replace or forget it in Setup.")
            if action=="connect":
                raise RuntimeError(connection_failure(work,err,mode(q)))
            if b"VARA HF startup" in err:
                raise RuntimeError("Pat could not initialize XaraNext.")
            if b"ARDOP TNC initialization failed:" in err:
                raise RuntimeError("Pat could not initialize ardopcf")
            if action=="stations":
                raise RuntimeError("Gateway download failed. Check Internet and clock or enter the station manually.")
            raise RuntimeError("Pat "+action+" failed. Check station, link and account.")
        result=json.loads((work/"result.json").read_bytes())
        if trace:
            with contextlib.suppress(ValueError,OverflowError):
                result["solar"]=propagation.greeting(trace,int(propagation.time.time()))
        return result
    finally:
        if proc.returncode is None:
            with contextlib.suppress(ProcessLookupError):
                proc.kill()
            await proc.wait()


async def exchange(work,q):
    if mode(q)=="Telnet":
        progress("Connecting to Winlink CMS via Internet. No RF.")
        return await invoke(work,q,"connect",300)
    live=q["action"]=="connect"
    vara=mode(q)=="VARA HF"
    final_id=radio.FinalID(q.get("cwId",True),progress) if live and not vara else None
    idle=asyncio.Event() if vara else None
    command=[str(APP/"ardopcf-k4"),"--nologfile"]
    if vara:
        # The bridge clears this on key-up and signals it again only once
        # XaraNext is idle and the final audio has drained.
        idle.set()
        wave=vara_hf.waveform(WORK,q.get("wave","Auto"))
        attempts=call_limit(q)
        command=[str(APP/"xara-k4"),str(PORT),q["call"],q["bandwidth"],wave,str(WORK/"vara-2027"),str(attempts)]
        progress(f'XaraNext • VARA HF {q["bandwidth"]} Hz • {wave} waveform')
    ready=asyncio.Event()
    progress("Opening K4 audio in receive")
    owner=asyncio.ensure_future(radio.serve(WORK,command,PORT,
                                 q.get("dial",0),live,progress,ready,final_id,idle))
    async def operate():
        await asyncio.wait_for(ready.wait(),10)
        progress("12 kHz receiver audio confirmed")
        if live and vara:
            identification="20 WPM" if q.get("cwId",True) else "off"
            progress(f'Pat calling {q["target"]} via VARA HF, {q["dial"]} Hz, up to {attempts} calls, CW ID {identification}')
            try:
                result=await invoke(work,q,"connect",900)
            except RuntimeError:
                # Pat can report an unanswered call while the modem is
                # sending the final CW ID. Abort and guard faults bypass this.
                if not idle.is_set():
                    progress("Waiting for VARA HF to return to receive.")
                    with contextlib.suppress(asyncio.TimeoutError):
                        await asyncio.wait_for(idle.wait(),30)
                raise
            try:
                await asyncio.wait_for(idle.wait(),30)
                progress("VARA HF audio complete. K4 in receive.")
            except asyncio.TimeoutError:
                result["idWarning"]="VARA HF disconnect unconfirmed."
            return result
        if live:
            progress(f'Pat calling {q["target"]} via ARDOP, {q["dial"]} Hz, {q["bandwidth"]}, up to {call_limit(q)} calls')
            try:
                result=await invoke(work,q,"connect",900)
            except RuntimeError:
                # A login or mail failure can still end with a clean ARQ
                # disconnect. Abort, heartbeat loss and guard faults never wait.
                if final_id.pending:
                    warning=await final_id.wait()
                    if warning:
                        progress(warning)
                raise
            warning=await final_id.wait()
            if warning:
                result["idWarning"]=warning
            return result
        result=await invoke(work,q,"probe")
        progress("Pat initialized "+result["version"])
        return result
    operation=asyncio.ensure_future(operate())
    try:
        done,_=await asyncio.wait([owner,operation],return_when=asyncio.FIRST_COMPLETED)
        if owner in done:
            owner.result()
            raise RuntimeError("Radio session ended")
        return operation.result()
    finally:
        operation.cancel()
        owner.cancel()
        await asyncio.gather(operation,owner,return_exceptions=True)
        if not owner.cancelled() and owner.exception():
            raise owner.exception()
        if (WORK/"live-ptt-owner.json").exists():
            raise RuntimeError("Check K4 receive immediately. PTT release unconfirmed.")


def reason(exc):
    if isinstance(exc,asyncio.CancelledError):
        return "Aborted"
    if isinstance(exc,asyncio.TimeoutError):
        return "Timed out waiting for Pat or K4"
    if isinstance(exc,FileNotFoundError):
        return "Missing Winlink component. Check the installation."
    return str(exc)[:220] or "Check K4 login and audio availability."


async def execute(q):
    validate(q)
    action=q["action"]
    pending=WORK/"pending"
    if action in ("varaStatus","varaImport"):
        if action=="varaImport":
            vara_hf.import_usb(WORK)
        return dict(tables=vara_hf.ready(WORK))
    if action=="radioStatus":
        result=await calibration.status(WORK,q.get("dial",0))
        if "wave" in q:
            try:
                vara_hf.waveform(WORK,q["wave"])
            except ValueError as exc:
                result.update(ready=False,reason=str(exc))
        return result
    if action=="prepareData":
        return await radio.prepare_data(WORK,q.get("band"),q.get("expected"))
    if action=="tune":
        return await radio.tune_dial(WORK,q["dial"],q.get("sameBand",False))
    if action=="calibrate":
        return await calibration.Measurement(WORK,q["dial"],lambda **msg:emit(**msg)).run()
    if action in ("probe","stations","validate"):
        with tempfile.TemporaryDirectory(dir=str(WORK)) as temp:
            work=Path(temp)
            if action=="probe":
                return await exchange(work,q)
            if action=="validate":
                return await invoke(work,q,"stage")
            data=await invoke(work,q,"stations",60)
            stations=[]
            for s in sorted(data.get("stations",[]),key=lambda s:s.get("distance") or 0):
                if not CALL.fullmatch(s["callsign"]) or "FM" in s["modes"].upper():
                    continue
                vara=mode(q)=="VARA HF"
                bw=re.search(r"\b(2750|2300|500)\b" if vara else r"\b(2000|1000|500|200)\b",s["modes"])
                stations.append(dict(call=s["callsign"],dial=s["dial"]["hz"],
                     grid=(s.get("gridsquare") or "").strip().upper(),rf=(s.get("freq") or {}).get("hz",0),
                     bw=bw.group() if bw else ("2300" if vara else "500"),km=round(s.get("distance") or 0),
                     bearing=round(s.get("azimuth") or 0)))
            if not stations:
                raise RuntimeError("No HF "+mode(q)+" gateways returned.")
            return dict(stations=stations)
    if action not in ("connect","recover"):
        raise ValueError("Unknown action")
    status="Recovered"
    outcome={}
    if pending.exists():
        if action!="recover":
            raise ValueError("Recover the last session before connecting again")
        request=json.loads((pending/"request.json").read_bytes())
        if request["call"]!=q["call"]:
            raise ValueError("Recover with the original station callsign")
    elif action=="recover":
        return dict(status="No unfinished session")
    else:
        request={k:q[k] for k in ("call","grid","target","rows")}
        if mode(q)!="Telnet":
            request["bandwidth"]=q["bandwidth"]
        request["mode"]=mode(q)
        if mode(q)=="VARA HF":
            request["wave"]=vara_hf.waveform(WORK,q.get("wave","Auto"))
        progress("Validating Outbox with Pat")
        with tempfile.TemporaryDirectory(dir=str(WORK)) as temp:
            # Move the prepared mailbox out of the temporary container atomically.
            path=Path(temp)/"session"
            path.mkdir()
            await invoke(path,request,"stage")
            (path/"request.json").write_text(json.dumps(request))
            path.rename(pending)
        try:
            outcome=await exchange(pending,q)
            status="Exchange complete"
            if outcome.get("idWarning"):
                status+=". "+outcome["idWarning"]
        except (Exception,asyncio.CancelledError) as exc:
            status=reason(exc)
    # Even an interrupted exchange may have committed some messages.
    result=await invoke(pending,request,"collect")
    # Mail collection and recovery must survive a malformed or missing forecast.
    with contextlib.suppress(Exception):
        expected=q.get("bulletins",{})
        sent=result.get("sent",[])
        requests=[key for key,r in expected.items() if r.get("sent") or r.get("id") in sent]
        result["bulletins"]=propagation.ingest(WORK,result.get("inbox",[]),requests,outcome.get("solar"))
    return dict(result,status=status,station=request["target"],mode=mode(request),commit=True)


async def main():
    if os.geteuid()==0:
        raise PermissionError("Run Winlink as k4user")
    os.umask(0o077)
    WORK.mkdir(mode=0o700,exist_ok=True)
    loop=asyncio.get_running_loop()
    reader=asyncio.StreamReader(limit=64*1024*1024)
    await loop.connect_read_pipe(lambda: asyncio.StreamReaderProtocol(reader),sys.stdin)
    q=json.loads(await reader.readline())
    if q.get("action")=="radioStatus":
        emit(result=await execute(q))
        return
    lock=(WORK/"session.lock").open("a")
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    if q.get("action") in ("tune","prepareData"):
        emit(result=await execute(q))
        return
    task=asyncio.ensure_future(execute(q))
    stopping=False
    def stop():
        nonlocal stopping
        if not stopping:
            stopping=True
            task.cancel()
    loop.add_signal_handler(signal.SIGTERM,stop)
    async def watch():
        while True:
            try:
                line=await asyncio.wait_for(reader.readline(),2.5 if q["action"]=="calibrate" else 5)
            except asyncio.TimeoutError:
                line=b""
            if line!=b"ping\n":
                stop()
                return
    watcher=asyncio.ensure_future(watch())
    try:
        answer=await task
    finally:
        watcher.cancel()
        await asyncio.gather(watcher,return_exceptions=True)
    emit(result=answer)
    if answer.get("commit"):
        # Only discard the private spool after the panel has saved its mailbox.
        while True:
            line=await asyncio.wait_for(reader.readline(),10)
            if line==b"commit\n":
                shutil.rmtree(WORK/"pending")
                break
            if line!=b"ping\n":
                break


if __name__=="__main__":
    try:
        asyncio.run(main())
    except (Exception,asyncio.CancelledError) as err:
        emit(error=reason(err))
