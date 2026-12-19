"""VFO A selection over CAT and guarded ARDOP bursts on the 9205 transport."""
import array
import asyncio
import contextlib
import os
from pathlib import Path
import socket
import time

import bridge
import k4_radio as tx


def login(root):
    try:
        return bridge.login_file(root/"remote-auth")
    except (OSError,ValueError) as exc:
        raise tx.Fault("Save your K4 Globe password in Winlink Setup → Remote Password.") from exc


def exclusive(expected):
    tx.require(connections(9205)==expected,"Close other remote audio sessions on both displays.")


def connections(port):
    total=0
    for name in ("tcp","tcp6"):
        path=Path("/proc/net") / name
        if not path.exists():
            continue
        for row in path.read_text().splitlines()[1:]:
            fields=row.split()
            if fields[3]=="01" and int(fields[1].split(":")[1],16)==port:
                total+=1
    return total


_TUNE_KEYS=("FA","TQ","TS","FT","XT","MD","BN")
_BAND_NUMBER={name:n for n,(_,_,name) in enumerate(tx.BANDS)}


def check_receiver(root,state):
    tx.require(not tx.Ownership(root).path.exists(),"Check unresolved PTT or TEST before tuning.")
    exclusive(0)
    tx.require(state["TQ"]=="0","Wait for receive before tuning.")
    tx.require(state["TS"]=="0","Exit K4 TEST before tuning.")
    tx.require(state["FT"]=="0" and state["XT"]=="0","Turn off split and XIT before tuning.")
    tx.require(int(state["BN"])<16,"Select a standard K4 band first.")


async def prepare_data(root,band=None,expected=None):
    """Enter DATA A once. Only an explicit calibration-band tap can send BN."""
    tx.require(band is None or (isinstance(band,str) and band in _BAND_NUMBER),
               "Choose a supported calibration band.")
    reader,writer=await asyncio.wait_for(asyncio.open_connection("127.0.0.1",9200),.9)
    try:
        state=await tx.poll_cat(reader,writer,_TUNE_KEYS)
        check_receiver(root,state)
        dial=int(state["FA"])
        if expected is not None:
            tx.require(dial==expected,"VFO A changed. Check the current band and try again.")
        if band and int(state["BN"])!=_BAND_NUMBER[band]:
            # Selecting the active BN again can cycle its band stack. Never retry a write.
            writer.write(f"BN{_BAND_NUMBER[band]:02d};".encode("ascii"))
            await asyncio.wait_for(writer.drain(),.3)
            await asyncio.sleep(.15)
            for _ in range(6):
                state=await tx.poll_cat(reader,writer,_TUNE_KEYS)
                check_receiver(root,state)
                if int(state["BN"])==_BAND_NUMBER[band] and tx.band_for(int(state["FA"]))==band:
                    break
                if int(state["FA"])!=dial:
                    raise tx.Fault("VFO A moved to a different band during recall.")
                await asyncio.sleep(.08)
            else:
                raise tx.Fault("K4 did not confirm "+band+".")
            dial=int(state["FA"])
        active=tx.band_for(dial)
        tx.require(active and _BAND_NUMBER[active]==int(state["BN"]) and (not band or band==active),
                   "Select a supported K4 band.")
        async def verify(keys):
            current=await tx.poll_cat(reader,writer,keys)
            check_receiver(root,current)
            tx.require(int(current["FA"])==dial and current["BN"]==state["BN"],
                       "VFO A changed. Check the current dial.")
            return current
        # FT8 sequence. DT is defined only in DATA mode. A band recall can
        # restore a different mode, so set MD/DT after recall, never before.
        current=await verify(_TUNE_KEYS+(("DT",) if state["MD"]=="6" else ()))
        if current["MD"]!="6" or current.get("DT")!="0":
            writer.write(b"MD6;DT0;")
            await asyncio.wait_for(writer.drain(),.3)
            await asyncio.sleep(.10)
            current=await verify(_TUNE_KEYS+("DT",))
            tx.require(current["MD"]=="6" and current["DT"]=="0","K4 did not confirm DATA A.")
        return dict(dial=dial,band=active,status="VFO A confirmed in DATA A")
    finally:
        writer.close()


async def tune_dial(root, dial, same_band=False):
    """Explicit selections can cross bands. Restoring a highlighted row cannot."""
    tx.require(type(dial) is int and 1800000 <= dial < 30000000 and tx.band_for(dial),
               "Choose a supported HF dial in Hz.")
    tx.require(not tx.Ownership(root).path.exists(),"Check unresolved PTT or TEST before tuning.")
    exclusive(0)
    keys=_TUNE_KEYS
    # Check receive on the same connection used for the one frequency write.
    reader,writer=await asyncio.wait_for(asyncio.open_connection("127.0.0.1",9200),.9)
    try:
        prior=await tx.poll_cat(reader,writer,keys)
        check_receiver(root,prior)
        if same_band and (tx.band_for(int(prior["FA"]))!=tx.band_for(dial) or
                          int(prior["BN"])!=_BAND_NUMBER[tx.band_for(dial)]):
            return dict(held=True,dial=int(prior["FA"]),band=tx.band_for(int(prior["FA"])))
        if int(prior["FA"])!=dial:
            # The directory already supplies the dial in Hz, including the
            # audio offset. Never add or subtract the ARDOP center again.
            writer.write(f"FA{dial:011d};".encode("ascii"))
            await asyncio.wait_for(writer.drain(),.3)
            await asyncio.sleep(.12)  # allow K4 band recall to settle
    finally:
        writer.close()
    # Allow delayed readback of the old frequency, but issue no more writes.
    # Require two matching samples to catch a band recall that snaps back.
    confirmed=False
    for _ in range(6):
        actual=await tx.raw_cat(keys)
        check_receiver(root,actual)
        hz=int(actual["FA"])
        if hz==dial:
            if confirmed:
                return await prepare_data(root,expected=hz)
            confirmed=True
        elif confirmed or actual["FA"]!=prior["FA"]:
            break
        await asyncio.sleep(.08)
    raise tx.Fault(f"VFO A reads {hz} Hz. Could not confirm {dial} Hz.")


class FinalID:
    """Track the modem's normal ARQ disconnect independently of Pat's lifetime."""
    def __init__(self, cw, report):
        self.cw=cw
        self.report=report
        self.pending=False
        self.started=asyncio.Event()
        self.finished=asyncio.Event()
        self.morse=False

    def notify(self, msg):
        if msg==b"P":
            # The modem waits for this ACK before telling Pat DISCONNECTED.
            self.pending=True
            self.report("Waiting for final station ID")
        elif not self.pending:
            return  # A periodic ID cannot finish the session.
        elif msg==b"I":
            self.started.set()
            self.report("Sending final digital ID")
        elif msg==b"C" and self.started.is_set():
            self.morse=True
            self.report("Sending CW ID")
        elif msg==b"F" and self.started.is_set():
            # Sent only after SoundFlush, including the final U / RX handshake.
            self.finished.set()
            self.report(("Digital and CW ID" if self.morse else "Digital ID")+
                        " complete. K4 in receive.")

    async def wait(self):
        if not self.pending:
            return "Final ID unconfirmed."
        try:
            # When the peer sends DISC first, wait for its ID and channel clear.
            # Give our own waveform a separate budget even if it starts late.
            await asyncio.wait_for(self.started.wait(),20)
            await asyncio.wait_for(self.finished.wait(),30)
        except asyncio.TimeoutError:
            return "Final ID timed out."
        if self.cw and not self.morse:
            return "CW ID unconfirmed."
        return ""


class Link(bridge.Bridge):
    def __init__(self, audio, root, dial, transmit, report, tx):
        super().__init__(None,None,audio)
        self.tx=tx
        self.owner=tx.Radio(root)
        self.ownership=tx.Ownership(root)
        self.dial=dial
        self.transmit=transmit
        self.report=report
        self.gain=None
        self.inputs=None
        self.confirmed=False
        self.rx_since=time.monotonic()
        self.ptt_lock=asyncio.Lock()
        self.turnaround=None
        self.final_id=None
        self.mode="ARDOP"

    def id_event(self, msg):
        if self.final_id is not None:
            self.final_id.notify(msg)

    def publish(self, payload):
        if payload[0]!=1:
            return
        if self.turnaround is not None:
            # Keep at most two seconds plus an overflow sentinel. Never
            # interrupt the owner reader while it is confirming PTT release.
            if len(self.turnaround)<=100:
                self.turnaround.append(payload)
            return
        if self.keyed:
            return
        pcm=bridge.main_pcm(payload)
        if self.last_seq is not None and payload[2]!=(self.last_seq+1)%256:
            raise ValueError("K4 audio gap")
        self.last_seq=payload[2]
        if self.audio.send(b"R"+pcm)!=481:
            raise RuntimeError(self.mode+" stopped consuming audio")
        self.received+=1
        if self.received>=3:
            self.ready.set()

    def resume_capture(self):
        frames,self.turnaround=self.turnaround,None
        self.tx.require(not self.keyed and frames is not None,"K4 receive unconfirmed")
        self.tx.require(len(frames)<=100,"K4 receive buffer overflow during turnaround")
        # This runs synchronously after U is acknowledged. Live frames
        # cannot overtake the reply, and normal sequence checks still apply.
        for frame in frames:
            self.publish(frame)
        self.report(f"Receiving (buffered {len(frames)*20} ms during turnaround)")

    async def status(self, idle):
        radio=self.owner
        tx=self.tx
        radio.check()
        values,owner=await asyncio.gather(radio.cross(tx.STATE_KEYS),radio.owner_state())
        inputs=tx.context(values,self.dial,False,False if idle else None)
        tx.require(owner["TS"]=="0" and radio.inhibit!=1 and not radio.error_code,
                   "K4 TEST, inhibit or command error")
        if idle:
            tx.require(owner["TQ"]=="0","K4 is not in receive")
        if self.inputs is None:
            self.inputs=inputs
            gain=tx.calibrated(radio.root,tx.band_for(self.dial),inputs)
            tx.require(gain is not None,"Open Winlink Setup → TX Audio Calibration for this band and audio setup.")
            # ARDOP peaks can reach full scale. Leave headroom below FT8 test tone.
            self.gain=gain*.5
        tx.require(self.inputs==inputs,"K4 audio settings changed")
        return values["TQ"]==owner["TQ"]=="1"

    def exclusive(self):
        exclusive(1)

    async def key(self):
        async with self.ptt_lock:
            if not self.transmit or not self.ready.is_set():
                raise PermissionError("Receive only")
            self.exclusive()
            await self.status(True)
            now=time.monotonic()
            self.tx.require(now-self.owner.format_time<.4,"Stale receiver audio")
            self.owner.meters.clear()
            self.guard=self.tx.MeterGuard(self.gain,now,False)
            self.confirmed=False
            self.keyed=True
            self.key_time=now
            self.ownership.set(keyed=True)
            await self.owner.command("TM1;TM;TX;")
            self.report("Transmitting "+self.mode+" burst")

    async def output(self,pcm):
        self.owner.check()
        gain=self.guard.gain
        await self.owner.send(bridge.packet(bridge.stereo(pcm,self.seq,gain)))

    async def release(self):
        async with self.ptt_lock:
            if not self.keyed:
                return
            # Match the K4-FT8 remote playback tail before the owner returns to RX.
            await asyncio.sleep(.15)
            # recover sends RX immediately, then waits for two independent
            # idle observations. Receiver audio may precede the TQ readback.
            self.turnaround=[]
            await self.ownership.recover(self.owner)
            self.keyed=False
            self.last_seq=None
            self.rx_since=time.monotonic()
            self.tx.require(self.confirmed,"No transmit confirmation from both K4 connections")

    async def monitor(self):
        while True:
            self.owner.check()
            self.exclusive()
            async with self.ptt_lock:
                if self.keyed:
                    active=await self.status(False)
                    await self.owner.command("TM;")
                    for sample in self.owner.meters:
                        if sample[0]>self.guard.last:
                            self.guard.read(sample)
                    now=time.monotonic()
                    self.tx.require(now-self.guard.last<1.5 and now<self.deadline,"K4 meter or burst timeout")
                    self.tx.require(active or (not self.confirmed and now-self.key_time<1),
                                    "K4 lost transmit confirmation")
                    self.confirmed |= active
                else:
                    if time.monotonic()-max(self.owner.format_time,self.rx_since)>1.5:
                        raise RuntimeError("No K4 audio")
                    if self.transmit:
                        await self.status(True)
                await self.owner.command("PING;")
            await asyncio.sleep(.12 if self.keyed else .3)

    async def operate(self,auth):
        if self.ownership.path.exists():
            raise RuntimeError("Unresolved PTT ownership. Check K4 receive before recovery.")
        exclusive(0)
        await self.owner.connect_audio(auth,self.publish)
        await asyncio.wait_for(self.ready.wait(),2)
        self.exclusive()
        if self.transmit:
            self.owner.dial=self.dial
            await self.owner.open()
            await self.status(True)
        jobs=[asyncio.ensure_future(f()) for f in (self.monitor,self.playback)]
        try:
            done,_=await asyncio.wait(jobs,return_when=asyncio.FIRST_COMPLETED)
            for task in done:
                task.result()
        finally:
            for job in jobs:
                job.cancel()
            await asyncio.gather(*jobs,return_exceptions=True)

    async def run(self,auth):
        try:
            await self.operate(auth)
        finally:
            try:
                if self.keyed:
                    await self.ownership.recover(self.owner)
            finally:
                await self.owner.shutdown()
                self.audio.close()


async def serve(root, command, port, dial, transmit, report, ready, final_id=None,vara_idle=None):
    exclusive(0)
    auth=login(root)
    for n in (port,port+1):
        with socket.socket() as check:
            check.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)
            check.bind(("127.0.0.1",n))
    parent,child=socket.socketpair(socket.AF_UNIX,socket.SOCK_SEQPACKET)
    link=Link(parent,root,dial,transmit,report,tx)
    link.final_id=final_id
    if vara_idle is not None:
        link.modem_idle=vara_idle
        link.mode="VARA HF"
    else:
        command=[*command,str(port),"K4","K4"]
    with child:
        fd=child.fileno()
        proc=await asyncio.create_subprocess_exec(*command,cwd=str(root),
              pass_fds=(fd,),env=dict(os.environ,K4_AUDIO_FD=str(fd)),
              stdout=asyncio.subprocess.DEVNULL,stderr=asyncio.subprocess.DEVNULL)
    task=asyncio.ensure_future(link.run(auth))
    try:
        while not task.done() and (link.received<25 or (vara_idle is not None and not link.modem_ready.is_set())):
            await asyncio.sleep(.05)
        if not task.done():
            ready.set()
        await task
    finally:
        task.cancel()
        await asyncio.gather(task,return_exceptions=True)
        if proc.returncode is None:
            with contextlib.suppress(ProcessLookupError):
                proc.terminate()
        try:
            await asyncio.wait_for(proc.wait(),2)
        except asyncio.TimeoutError:
            proc.kill()
            await proc.wait()
