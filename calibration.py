"""Winlink K4 TEST measurement. No modem, mailbox, tuning or live TX path."""
import array
import asyncio
import math
import time

import radio
from k4_radio import (FRAME, RATE, STATE_KEYS, Fault, MeterGuard, Ownership, Radio,
                      band_for, calibration_info, confirm_test, context, raw_cat,
                      require, save_cal)


async def status(root, target=0):
    """Read-only. No 9205 login, mode changes or PTT."""
    # A manual band recall can bring up voice mode. DT is only meaningful
    # in DATA. Keep the band selector available even if DT would not reply.
    values = await raw_cat(tuple(k for k in STATE_KEYS if k!="DT"))
    if values["MD"]=="6":
        values.update(await raw_cat(("DT",)))
    dial = int(values["FA"])
    band = band_for(dial)
    inputs = {k:values[k] for k in ("MG","CP","LI","TE")}
    state, detail = calibration_info(root,band,inputs)
    issues = []
    if not band:
        issues.append("Tune VFO A to a supported band.")
    if target and dial != target:
        issues.append(f"Tune VFO A to {target} Hz.")
    if values["MD"]!="6" or values["DT"]!="0":
        issues.append("Select DATA A." if target else "Tap the current band to select DATA A.")
    if values["FT"]!="0" or values["XT"]!="0":
        issues.append("Turn off split and XIT.")
    if values["TQ"]!="0":
        issues.append("Wait for receive.")
    if target and values["TS"]!="0":
        issues.append("Exit K4 TEST.")
    if Ownership(root).path.exists():
        issues.append("Unresolved PTT or TEST. Check the radio.")
    if radio.connections(9205):
        issues.append("Close other remote audio sessions.")
    try:
        radio.login(root)
    except Fault:
        issues.append("Set Remote Password in Winlink Setup.")
    if target:
        wanted = band_for(target)
        if wanted and calibration_info(root,wanted,inputs)[0]!="measured":
            issues.append(f"Run {wanted} TX Audio Calibration in Winlink Setup.")
    return dict(dial=dial,band=band,dataA=values["MD"]=="6" and values["DT"]=="0",
                calibration=state,detail=detail,ready=not issues,
                reason=" ".join(issues))


class Measurement:
    def __init__(self, root, dial, report):
        self.root, self.dial, self.report = root, dial, report
        self.band = band_for(dial)
        self.radio = Radio(root)
        self.radio.dial = dial
        self.ownership = Ownership(root)
        self.inputs = self.snapshot = self.monitor = None
        self.checked = self.ptt_observed = 0.
        self.ptt_pair = None
        self.readings = {}
        self.seq = None
        self.frames = 0

    def stage(self, text):
        self.report(progress=text)

    def pcm(self, payload):
        if payload[0] != 1 or self.ownership.flag["keyed"]:
            return
        if self.seq is not None and payload[2] != (self.seq+1)%256:
            self.frames = 0
        self.seq = payload[2]
        self.frames += 1

    async def read(self, test, receive=False):
        started = time.monotonic()
        owner, values = await asyncio.gather(self.radio.owner_state(),self.radio.cross(STATE_KEYS))
        inputs = context(values,self.dial,test,False if receive else None)
        require(self.inputs is None or self.inputs==inputs,"K4 TX audio settings changed")
        require(values["TS"]==owner["TS"],"TEST readbacks disagree")
        require(not receive or owner["TQ"]=="0","K4 is busy")
        require(self.radio.inhibit!=1 and not self.radio.error_code,"K4 inhibit or command error")
        radio.exclusive(1)
        self.ptt_pair = owner["TQ"],values["TQ"]
        self.ptt_observed = started
        self.checked = time.monotonic()
        self.snapshot = values
        return inputs

    async def poll(self):
        while True:
            await self.read(True)
            await self.radio.command("TM;PING;")
            await asyncio.sleep(.20)

    async def wait(self, deadline, test):
        while True:
            self.radio.check()
            if self.monitor.done():
                self.monitor.result()
                raise Fault("K4 TEST readback stopped")
            now = time.monotonic()
            require(now-self.checked < .9,"K4 TEST readback is stale")
            context(self.snapshot,self.dial,test)
            if now>=deadline:
                return
            await asyncio.sleep(min(.02,deadline-now))

    async def perform(self):
        require(self.band,"Tune to a supported band")
        require(not self.ownership.path.exists(),"Check unresolved PTT or TEST before measuring")
        radio.exclusive(0)
        self.stage("Checking K4 remote audio")
        await self.radio.connect_audio(radio.login(self.root),self.pcm)
        await self.radio.open()
        self.inputs = await self.read(None,True)
        self.frames = 0
        deadline = time.monotonic()+2
        while self.frames<3:
            self.radio.check()
            require(time.monotonic()<deadline,"Waiting for contiguous receiver audio")
            await asyncio.sleep(.02)
        self.stage("Confirming K4 TEST on both connections")
        if self.snapshot["TS"]=="0":
            self.ownership.set(restore_test=True)
            await self.radio.command("TS1;TS;")
        await confirm_test("1",query=self.radio.cross)
        await self.read(True,True)
        self.radio.check()
        require(self.radio.test_status=="1" and time.monotonic()-self.radio.format_time < .4,
                "K4 TEST or fresh receiver audio unconfirmed")
        self.radio.meters.clear()
        self.ownership.set(keyed=True)
        await self.radio.command("TM1;TM;TX;")
        self.monitor = asyncio.ensure_future(self.poll())
        return await self.measure_test_audio()

    async def restore(self):
        if self.monitor is not None:
            self.monitor.cancel()
            await asyncio.gather(self.monitor,return_exceptions=True)
        if any(self.ownership.flag.values()):
            try:
                await self.ownership.recover(self.radio)
            except Exception as exc:
                raise Fault("Recovery unconfirmed. Check K4 receive and TEST immediately.") from exc
            require(not self.ownership.path.exists(),"Check K4 receive and TEST immediately")

    async def run(self):
        # Stop and heartbeat loss must not interrupt PTT release or TEST restoration.
        require(not self.ownership.path.exists(),"Unresolved PTT or TEST. Check the radio.")
        try:
            try:
                gain = await self.perform()
            finally:
                cleanup = asyncio.ensure_future(self.restore())
                try:
                    await asyncio.shield(cleanup)
                except asyncio.CancelledError:
                    await cleanup
                    raise
            await self.read(None,True)
            save_cal(self.root,self.band,self.inputs,gain)
            return dict(status=f"{self.band} measured calibration saved.",alc=self.readings.get("alc",0))
        finally:
            await self.radio.shutdown()

    async def measure_test_audio(self):
        keyed = time.monotonic()
        initial_gain = 1 / 32
        tone = array.array("h", (round(26213 * math.sin(2 * math.pi * 1500 * i / RATE)) for i in range(FRAME)))
        last_meter = first_frame = last_positive_alc = None
        next_frame = keyed + .5
        guard = None
        previous = initial_gain
        ptt_seen = False
        self.readings.update(tone_frames=0, tone_hz=1500, drive_db=round(20 * math.log10(initial_gain), 1))
        while True:
            await self.wait(next_frame, True)
            now = time.monotonic()
            require(self.radio.test_status != "0", "K4 left TEST mode")
            require(context(self.snapshot, self.dial, True) == self.inputs, "K4 TX audio settings changed")
            require(self.radio.inhibit != 1, "K4 reports transmit inhibit")
            require(self.radio.error_code is None, "K4 reported " + str(self.radio.error_code) + " during TEST")
            observed = self.ptt_observed >= keyed and now - self.ptt_observed < .75
            agreed_tx = observed and self.ptt_pair == ("1", "1")
            for reading in self.radio.meters:
                at, alc, comp, forward = reading
                self.readings.update(alc=alc, compression=comp, forward=forward)
                require(forward == 0, "RF output reported during TEST calibration")
                require(comp == 0 and alc < 10, "Excessive ALC or compression. Check K4 levels.")
                if at < keyed:
                    continue
                last_meter = at
                if first_frame is None:
                    require(alc == 0, "ALC was already present before the TEST tone")
                elif at > first_frame and observed:
                    # Some K4 remotes report TQ0 in TEST. A new ALC response
                    # above the verified zero baseline is also proof of audio.
                    if alc > 0:
                        last_positive_alc = at
                    if guard is None and (agreed_tx or (self.ptt_pair == ("0", "0") and alc > 0)):
                        guard = MeterGuard(initial_gain, first_frame, True)
                        self.stage("Measure ALC")
                    if guard is not None:
                        guard.read(reading)
            self.radio.meters.clear()
            if first_frame is None:
                if not observed or last_meter is None or now - last_meter >= .75:
                    require(now - keyed < 1.5, "Missing fresh TEST or zero-power meter readback before tone")
                    next_frame = now + .02
                    continue
                self.stage("Start TEST tone")
                first_frame = next_frame = now
            else:
                require(observed and now - last_meter < .75, "Fresh TEST or zero-power meter readback was lost")
                require(now - next_frame < .080, "Calibration audio pacing deadline missed")
                require(guard is not None or now - first_frame < 1.5,
                        "K4 did not acknowledge the TEST tone with transmit or ALC")
            require(now - first_frame < 15, "Calibration did not find a stable level")
            require(self.ptt_pair in (("0", "0"), ("1", "1")), "K4 transmit readbacks disagree during TEST")
            if ptt_seen:
                require(agreed_tx, "K4 left transmit during the TEST tone")
            ptt_seen = ptt_seen or agreed_tx
            if guard is not None and not agreed_tx:
                require(last_positive_alc is not None and now - last_positive_alc < 1.5,
                        "K4 no longer reports ALC from the TEST tone")
            if guard is not None and guard.complete:
                return guard.gain
            gain = guard.gain if guard else initial_gain
            self.readings["drive_db"] = round(20 * math.log10(gain), 1)
            if guard is not None and self.readings["tone_frames"] % 12 == 0:
                self.report(progress="Measuring K4 ALC in TEST", alc=guard.alc, drive_db=self.readings["drive_db"])
            await self.radio.audio(tone, gain, previous)
            self.readings["tone_frames"] += 1
            previous = gain
            next_frame += FRAME / RATE
