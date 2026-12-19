"""Winlink Setup. Read-only checks run as k4user. Only a confirmed change
uses a transient job launched by the stock display. No daemon or socket."""
import contextlib
import fcntl
import json
import os
from pathlib import Path
import pwd
import re
import socket
import stat
import subprocess
import sys
import time

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
import winlink_layout as layout
import winlink_update as update
from winlink_layout import require

ARCHIVE = "K4-Winlink-Install.zip"
FRONT = ("run-k4patusb.automount", "run-k4patdisk.automount")
CONTROL = "/bin/systemctl"
DELETE_USER = ("keep-row-delete-user","remove-row-delete-user")
CHOICES = ("update","keep","remove")+DELETE_USER


def read_drive():
    from front_port import front, UsbExportError
    try:
        with front(False) as (root, token, _):
            with os.fdopen(os.open(str(root / ARCHIVE), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as f:
                meta = os.fstat(f.fileno())
                require(stat.S_ISREG(meta.st_mode) and 0 < meta.st_size <= update.MAX_ZIP,
                        "Invalid update size. Use the original ZIP.")
                data = f.read(update.MAX_ZIP + 1)
                require(len(data) == meta.st_size, "USB file changed. Tap Check Again.")
            return token, data
    except UsbExportError as exc:
        raise RuntimeError(str(exc)) from exc
    except OSError as exc:
        raise RuntimeError("Place " + ARCHIVE + " at the top level of the front USB drive.") from exc


def inspect(kind, identity, source=None):
    layout.base_checks()
    installed, version = layout.check_program(layout.app)
    require(version == update.VERSION, "Winlink changed. Reopen Setup.")
    require(layout.check_boot(identity) == layout.drop, "Restore the custom Fn row using SystemRescue.")
    removal = kind == "uninstall"
    private = layout.check_state(identity, removal)
    require(not layout.exists(layout.state/"engine/pending"),"Use Recover before changing Winlink.")
    shared = layout.others()
    result = dict(current=version, shared=bool(shared))
    stamp = [kind, installed, shared, private]
    files = None
    if removal:
        if not shared:
            layout.row_alone()
    else:
        drive, data = source if source is not None else read_drive()
        release, files = update.verify(data)
        stamp += [drive, layout.sha(data)]
        result.update(version=release, restart=files[layout.plugin] != (layout.app/layout.plugin).read_bytes())
    result["token"] = layout.sha(json.dumps(stamp,sort_keys=True).encode())
    if removal:
        # The normal uninstall confirmation cannot authorize account removal.
        try:
            result["accountReason"]=layout.account_reason(identity,shared)
            if not result["accountReason"]:
                extra=["delete-k4user",result["token"],identity.pw_uid,identity.pw_gid,
                       identity.pw_dir,identity.pw_shell]
                result["accountToken"]=layout.sha(json.dumps(extra).encode())
        except (OSError,KeyError):
            result["accountReason"]="Could not check k4user. The account will be kept."
    return result, files, installed, shared


def confirmed_source():
    # Only the unprivileged reader opens the front port. Re-authenticate its
    # bounded output in the updater before the ZIP parser sees it.
    command = ["/usr/bin/setpriv","--reuid=k4user","--regid=k4user","--clear-groups",
               "--no-new-privs","/usr/bin/python3","-I","-B",str(layout.app/"winlink_admin.py"),"read"]
    with subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL) as proc:
        raw = proc.stdout.read(update.MAX_ZIP + 65)
        if len(raw) > update.MAX_ZIP + 64:
            proc.kill()
        require(proc.wait(timeout=15)==0 and 64 < len(raw) <= update.MAX_ZIP+64 and
                re.fullmatch(rb"[0-9a-f]{64}",raw[:64]),"USB changed. Reopen Setup and check again.")
        return raw[:64].decode("ascii"),raw[64:]


def idle():
    with socket.create_connection(("::1",9200),timeout=3) as sock:
        sock.sendall(b"TQ;TS;")
        status=b""
        while status.count(b";")<2 and len(status)<256:
            part=sock.recv(256)
            if not part:
                break
            status+=part
        require({b"TQ0",b"TS0"} <= set(status.split(b";")), "Put the K4 in receive and stop scanning.")
    for name in ("tcp","tcp6"):
        for line in (Path("/proc/net")/name).read_text().splitlines()[1:]:
            p=line.split()
            require(p[3]!="01" or int(p[1].split(":")[1],16)!=9205, "Close remote audio first.")
    require(not layout.exists(layout.state/"engine/live-ptt-owner.json") and
            not layout.exists(layout.state/"engine/pending"),"Finish the Winlink session first.")


def panels():
    result={}
    plug=layout.app/layout.plugin
    host=layout.row/"plugins/generic/libk4fnrow.so"
    for proc in Path("/proc").glob("[0-9]*"):
        try:
            if (proc/"exe").resolve()!=Path("/usr/sbin/kui"):
                continue
            name="HDMI" if b"PAN" in (proc/"cmdline").read_bytes().split(b"\0") else "LCD"
            maps=(proc/"maps").read_text().splitlines()
            result[name]=(proc.name,any(str(plug) in l and l.split()[4]==str(plug.stat().st_ino) for l in maps),
                          any(str(host) in l for l in maps))
        except (FileNotFoundError,ProcessLookupError):
            pass
    return result


def verify_displays(loaded=True, host=True, refresh=True):
    old=panels()
    if refresh:
        idle()
        with socket.create_connection(("::1",9200),timeout=3) as sock:
            sock.sendall(b"PS44;")
    for _ in range(55 if refresh else 1):
        if refresh:
            time.sleep(1)
        now=panels()
        if set(now)=={"LCD","HDMI"} and all(
                (not refresh or pid!=old.get(name,("",))[0]) and active==loaded and row==host
                for name,(pid,active,row) in now.items()):
            return
    raise RuntimeError("The display change could not be verified. Check the K4.")


def control(*args):
    subprocess.run([CONTROL,*args],check=True,timeout=18,stdout=subprocess.DEVNULL)


@contextlib.contextmanager
def locks():
    # Match the actual panel worker and radio worker locks. Never create a
    # lock through a user-controlled path as administrator.
    with contextlib.ExitStack() as files:
        for path in (layout.app.parent, layout.state/"panel",layout.state/"engine",
                     layout.state/"engine/session.lock"):
            if path.name=="session.lock" and not layout.exists(path):
                continue
            fd=os.open(str(path),os.O_NOFOLLOW|os.O_RDONLY|os.O_NONBLOCK)
            files.callback(os.close,fd)
            try:
                fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise RuntimeError("Finish active sessions and close Winlink on the other display.") from exc
        yield


def apply(choice,token):
    require(os.geteuid()==0 and choice in CHOICES and re.fullmatch("[0-9a-f]{64}",token),
            "Use the Winlink Setup confirmation.")
    account=layout.lookup_account()
    require(account is not None,"The limited account is missing.")
    kind="update" if choice=="update" else "uninstall"
    with locks():
        idle()
        verify_displays(refresh=False)
        result,files,installed,shared=inspect(kind,account,confirmed_source() if kind=="update" else None)
        remove_account=choice in DELETE_USER
        if remove_account:
            require(not shared and "accountToken" in result,
                    result.get("accountReason") or "Keep the shared account.")
        require(token==result["accountToken" if remove_account else "token"],
                "Drive, program, account, data or Fn entries changed. Check again.")
        idle()
        if kind=="update":
            restarted=[]
            def finish(changed):
                idle()
                if changed:
                    restarted.append(True)
                verify_displays(refresh=changed)
            layout.upgrade(files,account,installed,finish,lambda:verify_displays() if restarted else None)
        else:
            remove_row=choice in ("remove","remove-row-delete-user")
            require(not (remove_row and shared),"Other apps still use the custom Fn row.")
            for p in ("/run/k4patusb","/run/k4patdisk"):
                require(not any(line.split()[4]==p and " - vfat " in line
                                for line in Path("/proc/self/mountinfo").read_text().splitlines()),
                        "Remove the front USB drive and wait for it to unmount.")
            control("stop",*FRONT)
            restarted=[]
            def finish(remove):
                control("daemon-reload")
                idle()
                restarted.append(True)
                verify_displays(False,not remove)
            def restore():
                if restarted:
                    control("daemon-reload")
                    verify_displays()
            try:
                layout.uninstall(account,installed,remove_row,shared,finish,restore,
                                 remove_account=remove_account)
            except BaseException:
                control("daemon-reload")
                if all(layout.exists(layout.SYSTEM/name) for name in FRONT):
                    control("start",*FRONT)
                raise
    return {"success":True}


def main(args):
    os.umask(0o077)
    if args in (["read"],["update"],["uninstall"]):
        uid=pwd.getpwnam("k4user")
        require(os.geteuid()==uid.pw_uid!=0,"Use the limited Winlink account.")
        if args==["read"]:
            token,data=read_drive()
            sys.stdout.buffer.write(token.encode("ascii")+data)
            return
        reply=inspect(args[0],uid)[0]
    elif len(args)==3 and args[0]=="apply" and args[1] in CHOICES:
        reply=apply(args[1],args[2])
    else:
        raise RuntimeError("Open Winlink Setup.")
    if reply is not None:
        print(json.dumps(reply),flush=True)


if __name__=="__main__":
    try:
        main(sys.argv[1:])
    except Exception as exc:
        if sys.argv[1:]!=["read"]:
            msg=str(exc) if isinstance(exc,RuntimeError) else "Could not verify the operation. Check the K4 and USB drive."
            print(json.dumps({"error":msg,"current":update.VERSION}),flush=True)
        sys.exit(1)

