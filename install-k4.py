"""Shared Winlink file layout, installation, update and removal transactions.

The K4 build installs this file as winlink_layout.py. The SystemRescue
launcher and the installed maintenance action use the same checks.
"""
from pathlib import Path
import contextlib
import ctypes
import hashlib
import os
import re
import stat
if os.name == "posix":
    import grp
    import pwd
import shutil
import subprocess
import sys
import tempfile

app=Path("/opt/k4-pat")
state=Path("/var/local/k4-pat")
registration=Path("/opt/k4-fn-row/apps.d/20-pat.app")
plugin="plugins/generic/libk4pat.so"
front="/dev/disk/by-path/pci-0000:00:15.0-usb-0:3.1:1.0-scsi-0:0:0:0"
assets={"20-pat.app","pat","k4-engine","ardopcf-k4","session.py","bridge.py","radio.py",
        "xara-k4","LICENSE-XaraNext","vara_hf.py",
        "front_port.py","transfer.py",plugin,"LICENSE-ardopcf","LICENSE-hidapi","LICENSE-pat",
        "LICENSE-zf_log","rockliff-rrs.txt","calibration.py","k4_radio.py","libk4fnrow.so"}
assets.update({"voacapl","LICENSE-voacapl","solar-baseline.txt","propagation.py",
               "database/version.w32","database/voacap.def","antennas/samples/sample.00",
               "antennas/samples/sample.23","coeffs/fof2dalw.bin","coeffs/fof2daly.bin"})
assets.update("coeffs/coeff%02d%s.bin"%(n,s) for n in range(1,13) for s in ("","w"))
assets.update("coeffs/fof2"+kind+".da"+s for kind in ("CCIR","URSI") for s in ("","w"))
legacy_assets=assets.copy()
assets.update({"winlink_layout.py","winlink_update.py","winlink_admin.py"})
ENTRY=b"/opt/k4-pat/plugins/generic/libk4pat.so k4pat\n"
EXECUTABLES={"pat","k4-engine","ardopcf-k4","xara-k4","voacapl"}
SYSTEM=Path("/etc/systemd/system")
LEGACY={
    "4d47c33d46db790ac52aaf19cfbd529fcd7169fbabf6fe04797bda23a00e1b79",
    "274db9e339a3b4668c0e13790c5c9a784636a79f49634fec610c574a482d4df4",
    "7054c65d73d01c26e1df135433729cabdec8b6f0f97b691a5947601e91b47a46",
}

def sha(data):
    return hashlib.sha256(data).hexdigest()

def manifest(files):
    return "".join(sha(files[n])+"  "+n+"\n" for n in sorted(files)).encode("ascii")

def require(ok,msg):
    if not ok:
        raise RuntimeError(msg)

def verify(path,expected):
    raw=(path/"SHA256SUMS").read_bytes()
    require(hashlib.sha256(raw).hexdigest()==expected,"Unexpected build manifest")
    files={name:h for h,name in (s.split() for s in raw.decode().splitlines())}
    require(set(files)==assets,"Unexpected file list")
    for name,h in files.items():
        require(hashlib.sha256((path/name).read_bytes()).hexdigest()==h,"Checksum mismatch for "+name)

def usb_units(account):
    units={}
    for name,part in (("k4patusb","-part1"),("k4patdisk","")):
        units["run-"+name+".mount"]=f"""[Unit]
Description=K4-Pat front FAT volume
JobTimeoutSec=12s
[Mount]
What={front}{part}
Where=/run/{name}
Type=vfat
Options=rw,nodev,nosuid,noexec,uid={account.pw_uid},gid={account.pw_gid},fmask=0177,dmask=0077
TimeoutSec=8s
"""
        units["run-"+name+".automount"]=f"""[Unit]
Description=On-demand K4-Pat front FAT volume
[Automount]
Where=/run/{name}
TimeoutIdleSec=2s
[Install]
WantedBy=multi-user.target
"""
    return units

def front_usb():
    # Standard OS automounts only. The app never runs a privileged USB program.
    units=usb_units(pwd.getpwnam("k4user"))
    base=SYSTEM
    for name,body in units.items():
        path=base/name
        require(not os.path.lexists(path) or (not path.is_symlink() and path.read_text()==body),
                "Unrelated mount unit "+name)
    for name,body in units.items():
        if not (base/name).exists():
            with (base/name).open("x") as f:
                f.write(body)
    subprocess.run(["systemctl","daemon-reload"],check=True)
    subprocess.run(["systemctl","enable","--now","run-k4patusb.automount","run-k4patdisk.automount"],check=True)

USER = "k4user"
HOMES = ("/nonexistent", "/opt/k4-user-mapper/home")
SHELLS = ("/usr/sbin/nologin", "/sbin/nologin", "/bin/false", "/usr/bin/false")


def _locked():
    # Request only the status flag. Never open shadow or obtain a login hash.
    tool = shutil.which("passwd")
    if not tool:
        raise RuntimeError("Cannot check the k4user lock status on this target.")
    result = subprocess.run([tool, "-S", USER], env=dict(os.environ, LC_ALL="C"),
                            stdout=subprocess.PIPE, text=True)
    return result.returncode == 0 and result.stdout.split()[:2] in ([USER, "L"], [USER, "LK"])


def lookup_account():
    """Return the existing limited identity, or None if it is absent."""
    try:
        account = pwd.getpwnam(USER)
    except KeyError:
        return None

    uid, gid = account.pw_uid, account.pw_gid
    try:
        suitable = (account.pw_name == USER and uid > 0 and gid > 0
                    and account.pw_dir in HOMES and account.pw_shell in SHELLS
                    and pwd.getpwuid(uid).pw_name == USER
                    and grp.getgrnam(USER).gr_gid == gid
                    and grp.getgrgid(gid).gr_name == USER
                    and set(os.getgrouplist(USER, gid)) == {gid}
                    and _locked())
    except KeyError:
        suitable = False
    if not suitable:
        raise RuntimeError("Existing k4user is not a locked, limited K4 service account. "
                           "The installer will not change or use it.")
    return account


def ensure_account():
    """Create a non-login system identity once, at installation only."""
    account = lookup_account()
    if account is not None:
        return account
    require(os.geteuid()==0,"Run the system installer on the K4")
    try:
        grp.getgrnam(USER)
    except KeyError:
        pass
    else:
        raise RuntimeError("A group named k4user already exists without its service account.")
    tool = shutil.which("useradd")
    shell = next((path for path in SHELLS if os.access(path, os.X_OK)), None)
    if not tool or not shell or not shutil.which("passwd"):
        raise RuntimeError("The K4 is missing a tool required to create a locked service account.")
    subprocess.run([tool, "--system", "--user-group", "--no-create-home",
                    "--home-dir", "/nonexistent", "--shell", shell,
                    "--password", "!", USER], check=True)
    account = lookup_account()
    if account is None:
        raise RuntimeError("Could not verify the new k4user service account.")
    return account



row=Path("/opt/k4-fn-row")
drop=Path("/etc/systemd/system/ksrv.service.d/90-k4-fn-row.conf")
rowconfig=b"""# K4 custom Fn row API 1
[Service]
Environment="QT_PLUGIN_PATH=/opt/k4-fn-row/plugins"
Environment="QT_QPA_GENERIC_PLUGINS=k4fnrow"
"""

def ensure_host(source):
    """Keep a compatible shared host. Provision the bundled host on a bare K4."""
    marker=row/".k4-fn-api-v1"
    library=row/"plugins/generic/libk4fnrow.so"
    require(not os.path.lexists(drop.with_suffix(".conf.disabled")), "Custom Fn row was disabled")
    if os.path.lexists(row) or os.path.lexists(drop):
        for path in (row,row/"apps.d",row/"plugins",library.parent,library,marker,drop.parent,drop):
            info=path.lstat()
            require(info.st_uid==0 and not info.st_mode&0o022 and not path.is_symlink(),
                    "Untrusted Fn host path "+str(path))
        digest=hashlib.sha256(library.read_bytes()).hexdigest()
        require(marker.read_text()=="api=1\nsha256="+digest+"\n" and drop.read_bytes()==rowconfig,
                "Existing Fn host is not compatible")
        require(len(list((row/"apps.d").glob("*.app")))<7,"Fn row is full")
        return
    require(not drop.parent.is_symlink(),"Invalid display configuration path")
    drop.parent.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=row.parent,prefix=".k4-fn-") as folder:
        base=Path(folder)/"row"
        (base/"plugins/generic").mkdir(parents=True)
        (base/"apps.d").mkdir()
        host=source.read_bytes()
        (base/library.relative_to(row)).write_bytes(host)
        (base/marker.name).write_text("api=1\nsha256="+hashlib.sha256(host).hexdigest()+"\n")
        base.rename(row)
    try:
        with drop.open("xb") as out:
            out.write(rowconfig)
    except Exception:
        for path in (library,marker):path.unlink()
        for path in (library.parent,row/"plugins",row/"apps.d",row):path.rmdir()
        raise


def stage(expected):
    require(not any(os.path.lexists(p) for p in (app,state,registration)), "App already present")
    verify(Path("."),expected)
    account=ensure_account()
    with tempfile.TemporaryDirectory(dir=app.parent,prefix=".k4-pat-") as tmp:
        staged=Path(tmp)/"app"
        (staged/"plugins/generic").mkdir(parents=True)
        for name in assets|{"SHA256SUMS"}:
            target=staged/name
            target.parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(name,target)
            target.chmod(0o755 if name in ("pat","k4-engine","ardopcf-k4","xara-k4","voacapl") else 0o644)
        verify(staged,expected)
        ensure_host(staged/"libk4fnrow.so")
        state.mkdir(mode=0o755)
        for name in ("engine","panel","attachments"):
            (state/name).mkdir(mode=0o700)
            os.chown(state/name,account.pw_uid,account.pw_gid)
        staged.rename(app)
    print("Staged K4-Pat. No changes to running displays.")

def register(expected):
    verify(app,expected)
    ensure_host(app/"libk4fnrow.so")
    require(not os.path.lexists(registration),"Fn entry already exists")
    require(not (state/"engine/live-ptt-owner.json").exists(),"Unresolved keying")
    front_usb()
    with registration.open("xb") as out:
        out.write((app/"20-pat.app").read_bytes())
        out.flush()
        os.fsync(out.fileno())
    print("Winlink registered for next K4 display startup.")


# The USB path never imports a module from an existing app or a writable
# mailbox. All installed code and configuration must be administrator owned.
def exists(p):
    return os.path.lexists(p)

def trusted(p,directory=False):
    info=p.lstat()
    require(info.st_uid==0 and not info.st_mode & 0o022 and
            (stat.S_ISDIR(info.st_mode) if directory else
             stat.S_ISREG(info.st_mode) and info.st_nlink==1),
            "Unexpected permissions or link at "+str(p))
    return info

def checked(path,data):
    trusted(path)
    require(path.read_bytes()==data,"Unexpected file at "+str(path))

def base_checks():
    for p in (app.parent,state.parent,SYSTEM):
        trusted(p,True)
    require(not drop.parent.is_symlink(),"Invalid Fn configuration.")
    if exists(drop.parent):
        trusted(drop.parent,True)

def row_state():
    disabled=drop.with_suffix(".conf.disabled")
    require(not (exists(drop) and exists(disabled)),"Conflicting custom Fn settings.")
    active=disabled if exists(disabled) else drop
    if not exists(row) and not exists(active):
        return None
    for p in (row,row/"plugins",row/"plugins/generic",registration.parent):
        trusted(p,True)
    lib=row/"plugins/generic/libk4fnrow.so"
    trusted(lib)
    checked(row/".k4-fn-api-v1",("api=1\nsha256="+sha(lib.read_bytes())+"\n").encode())
    checked(active,rowconfig)
    return active

def others():
    # Even an unknown registration prevents removing the shared Fn host.
    return sorted(p.name for p in registration.parent.iterdir() if p!=registration)

def row_alone():
    require(not others(),"Another app needs the custom Fn row. Check again.")
    for p,names in ((row,{"plugins","apps.d",".k4-fn-api-v1"}),
                    (row/"plugins",{"generic"}),(row/"plugins/generic",{"libk4fnrow.so"})):
        require({c.name for c in p.iterdir()}==names,"Extra files in shared Fn installation.")

def configs(identity):
    files={SYSTEM/name:body.encode() for name,body in usb_units(identity).items()}
    links={SYSTEM/"multi-user.target.wants"/p.name:p for p in files if p.suffix==".automount"}
    return files,links

def check_boot(identity):
    host=row_state()
    require(host is not None,"Missing custom Fn host.")
    checked(registration,ENTRY)
    files,links=configs(identity)
    for p,data in files.items():
        checked(p,data)
    trusted(SYSTEM/"multi-user.target.wants",True)
    for p,dest in links.items():
        require(p.is_symlink() and p.lstat().st_uid==0 and p.resolve()==dest,
                "Unexpected front USB configuration.")
    return host

def check_program(path):
    trusted(path,True)
    require(not os.path.ismount(path),"Unexpected program mount.")
    mark=path/"SHA256SUMS"
    trusted(mark)
    raw=mark.read_bytes()
    digest=sha(raw)
    old=digest in LEGACY
    names=legacy_assets if old else assets
    dirs={d for name in names for d in Path(name).parents if str(d)!="."}
    for d in sorted(dirs,key=lambda p:len(p.parts)):
        trusted(path/d,True)
    expected=names|{"SHA256SUMS"}|{str(d) for d in dirs}
    for d in [Path(".")]+list(dirs):
        require({str(p.relative_to(path)) for p in (path/d).iterdir()}==
                {s for s in expected if Path(s).parent==d},"Unexpected Winlink program inventory.")
    entries=raw.decode("ascii").splitlines()
    require(len(entries)==len(names) and all(re.fullmatch(r"[a-f0-9]{64}  \S+",s) for s in entries),
            "Bad program manifest.")
    hashes={s[66:]:s[:64] for s in entries}
    require(set(hashes)==names,"Unrecognized Winlink build.")
    for name in names:
        file=path/name
        meta=trusted(file)
        require((name not in EXECUTABLES or meta.st_mode&0o001) and
                sha(file.read_bytes())==hashes[name],"Modified Winlink program. Use SystemRescue.")
    checked(path/"20-pat.app",ENTRY)
    if old:
        return digest,"legacy"
    versions=re.findall(rb"^VERSION = '([^']+)'$", (path/"winlink_update.py").read_bytes(), re.M)
    require(len(versions)==1,"Invalid installed release.")
    return digest,versions[0].decode("ascii")

def check_state(identity,removing=False):
    trusted(state,True)
    require({p.name for p in state.iterdir()}=={"panel","attachments","engine"},
            "Unexpected directories in Winlink data.")
    snap=[]
    for child in ("panel","attachments","engine"):
        path=state/child
        meta=path.lstat()
        require(stat.S_ISDIR(meta.st_mode) and meta.st_uid==identity.pw_uid and
                meta.st_gid==identity.pw_gid and not meta.st_mode&0o077 and not os.path.ismount(path),
                "Check private Winlink directory ownership.")
        snap.append((child,meta.st_dev,meta.st_ino))
        if removing:
            # Never follow links, cross mounts, or erase unrelated directories.
            for root,dirs,files in os.walk(path,followlinks=False):
                for name in dirs+files:
                    p=Path(root)/name
                    info=p.lstat()
                    require(info.st_dev==meta.st_dev and not os.path.ismount(p) and
                            info.st_uid==identity.pw_uid and (stat.S_ISDIR(info.st_mode) or
                            (stat.S_ISREG(info.st_mode) and info.st_nlink==1)),
                            "Unexpected item in Winlink data. Removal stopped.")
                    snap.append((str(p.relative_to(state)),info.st_ino,info.st_size,info.st_mtime_ns))
    require(not exists(state/"engine/live-ptt-owner.json"),"Unresolved Winlink keying. Check the radio.")
    if removing:
        require(not exists(state/"engine/pending"),"Recover the last Winlink session before uninstalling.")
    return sorted(snap)

def exchange(left, right):
    """Atomically exchange two nonempty directories on the same Linux disk."""
    libc = ctypes.CDLL(None, use_errno=True)
    rename = getattr(libc, "renameat2", None)
    if rename is None:
        raise RuntimeError("This system cannot safely exchange program directories.")
    rename.argtypes = (ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint)
    rename.restype = ctypes.c_int
    at_fdcwd, rename_exchange = -100, 2
    if rename(at_fdcwd, os.fsencode(left), at_fdcwd, os.fsencode(right), rename_exchange):
        error = ctypes.get_errno()
        raise OSError(error, "Cannot exchange program directories: " + os.strerror(error))


def sync_dir(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def write_file(path,data,mode=0o644):
    with path.open("xb") as f:
        f.write(data)
        f.flush()
        os.fchmod(f.fileno(),mode)
        os.fsync(f.fileno())

def stage_files(path,files):
    require(set(files)==assets and files["20-pat.app"]==ENTRY,"Unexpected Winlink payload.")
    path.chmod(0o755)
    for name,data in files.items():
        if name.endswith(".py"):
            compile(data,name,"exec")
        dest=path/name
        dest.parent.mkdir(parents=True,exist_ok=True)
        write_file(dest,data,0o755 if name in EXECUTABLES else 0o644)
    write_file(path/"SHA256SUMS",manifest(files))
    for d in {p.parent for p in path.rglob("*")}:
        d.chmod(0o755)
        sync_dir(d)
    return check_program(path)

def provision(files):
    """Fresh offline install. Write the Fn registration last."""
    base_checks()
    require(not any(exists(p) for p in (app,state,registration)), "Winlink files already present.")
    old_host=row_state()
    require(old_host!=drop.with_suffix(".conf.disabled"),"The shared Fn row is disabled.")
    if old_host:
        require(len(list(registration.parent.glob("*.app")))<7,"Custom Fn row is full.")
    require(shutil.disk_usage(app.parent).free>sum(map(len,files.values()))+8*1024**2,"Not enough disk space.")
    with tempfile.TemporaryDirectory(dir=str(app.parent),prefix=".winlink-") as tmp:
        src=Path(tmp)/"program"
        src.mkdir()
        stage_files(src,files)
        identity=ensure_account()
        units,links=configs(identity)
        require(not any(exists(p) for p in (*units,*links)), "Unexpected Winlink automount configuration.")
        with contextlib.ExitStack() as undo:
            for path in (drop.parent,SYSTEM/"multi-user.target.wants"):
                if not exists(path):
                    path.mkdir()
                    undo.callback(path.rmdir)
                trusted(path,True)
            if not old_host:
                ensure_host(src/"libk4fnrow.so")
                undo.callback(shutil.rmtree,row)
                undo.callback(drop.unlink)
            state.mkdir(mode=0o755)
            undo.callback(state.rmdir)
            for name in ("panel","attachments","engine"):
                p=state/name
                p.mkdir(mode=0o700)
                undo.callback(p.rmdir)
                os.chown(p,identity.pw_uid,identity.pw_gid)
            for path,data in units.items():
                write_file(path,data)
                undo.callback(path.unlink)
            for path,dest in links.items():
                path.symlink_to(dest)
                undo.callback(path.unlink)
            src.rename(app)
            undo.callback(app.rename,src)
            write_file(registration,ENTRY)
            undo.callback(registration.unlink)
            check_boot(identity)
            check_state(identity)
            check_program(app)
            undo.pop_all()

def upgrade(files,identity,expected,finish=None,restore=None):
    """Atomically swap verified apps. Retain both copies on uncertain rollback."""
    import winlink_update as u
    base_checks()
    current,version=check_program(app)
    require(current==expected,"Installed Winlink changed. Check again.")
    boot=check_boot(identity)
    private=check_state(identity)
    desired=sha(manifest(files))
    if desired==current:
        return False
    require(version=="legacy" or u._order(version)<u._order(version_from(files)),
            "Winlink needs a newer release. Existing files were kept.")
    require(shutil.disk_usage(app.parent).free>sum(map(len,files.values()))+8*1024**2,"Not enough disk space.")
    stage=Path(tempfile.mkdtemp(prefix=".winlink-update-",dir=str(app.parent)))
    cleanup=True
    same=files[plugin]==(app/plugin).read_bytes()
    kept=False
    try:
        require(stage_files(stage,files)==(desired,version_from(files)),"Staging failed.")
        require(check_program(app)[0]==current and check_boot(identity)==boot,"Installation changed.")
        exchange(stage,app)
        cleanup=False
        try:
            if same:
                exchange(stage/"plugins",app/"plugins")
                kept=True
            sync_dir(app.parent)
            require(check_program(app)[0]==desired and check_boot(identity)==boot and
                    check_state(identity)==private,"Installed update could not be verified.")
            if finish:
                finish(not same)
        except BaseException:
            try:
                if kept:
                    exchange(stage/"plugins",app/"plugins")
                exchange(stage,app)
                sync_dir(app.parent)
                require(check_program(app)[0]==current,"Rollback failed.")
                if restore:
                    restore()
            except BaseException as exc:
                raise RuntimeError("Check recovery using SystemRescue. Retained "+str(stage)) from exc
            cleanup=True
            raise
        cleanup=True
        return True
    finally:
        if cleanup:
            shutil.rmtree(stage)

def version_from(files):
    values=re.findall(rb"^VERSION = '([^']+)'$",files["winlink_update.py"],re.M)
    require(len(values)==1,"Missing release version.")
    return values[0].decode("ascii")

USERDEL=Path("/usr/sbin/userdel")
GROUPDEL=Path("/usr/sbin/groupdel")
UNIT_DIRS=(Path("/lib/systemd/system"),Path("/usr/lib/systemd/system"),
           Path("/etc/init.d"),Path("/etc/udev/rules.d"),Path("/etc/tmpfiles.d"),
           Path("/etc/cron.d"),Path("/etc/sudoers.d"),Path("/etc/default"),
           Path("/etc/systemd/user"),Path("/usr/lib/tmpfiles.d"))
KEEP_USER="The account will be kept."

def account_reason(identity,shared):
    """A read-only preview. Never make keeping the account depend on this check."""
    ft8=("10-ft8.app" in shared or exists(app.parent/"k4-ft8") or
         any(SYSTEM.glob("k4-ft8-*")) or exists(state.parent/"k4-ft8") or
         exists(state.parent/"k4-ft8-panel"))
    mapper=exists(app.parent/"k4-user-mapper") or any(SYSTEM.glob("run-k4mapperusb.*"))
    if ft8 and mapper:
        return "FT8 and the MIDI mapper use k4user. "+KEEP_USER
    if ft8 or mapper:
        return ("FT8" if ft8 else "The MIDI mapper")+" uses k4user. "+KEEP_USER
    if shared:
        return "Another custom app is installed. "+KEEP_USER
    if not all(tool.is_file() for tool in (USERDEL,GROUPDEL)):
        return "Account removal tools are unavailable. "+KEEP_USER
    if (identity.pw_uid<=0 or identity.pw_gid<=0 or identity.pw_name!=USER or
            identity.pw_shell not in SHELLS or identity.pw_dir not in HOMES or
            exists(Path(identity.pw_dir))):
        return "The account has a home directory or nonstandard settings. "+KEEP_USER
    if (any(p.pw_name!=USER and (p.pw_uid==identity.pw_uid or p.pw_gid==identity.pw_gid)
            for p in pwd.getpwall()) or
            any(g.gr_gid==identity.pw_gid and (g.gr_name!=USER or set(g.gr_mem)-{USER})
                for g in grp.getgrall())):
        return "Another user shares this account or group. "+KEEP_USER
    return ""

def check_dependencies(identity,root=Path("/")):
    """Administrator-only final checks. Ignore the app's own private tree.
    Never descend into other volumes, virtual filesystems or linked directories.
    """
    uid,gid=identity.pw_uid,identity.pw_gid
    busy="Another process uses k4user. Keep the account or close that app first."
    for proc in (root/"proc").glob("[0-9]*"):
        try:
            lines=(proc/"status").read_bytes().splitlines()
        except (FileNotFoundError,ProcessLookupError):
            continue
        for line in lines:
            field,_,values=line.partition(b":")
            if field in (b"Uid",b"Gid",b"Groups"):
                require(str(uid if field==b"Uid" else gid).encode() not in values.split(),busy)
    # Also protect disabled or stopped services. Only inspect regular config files.
    units=set()
    for directory in (SYSTEM,)+UNIT_DIRS:
        if not directory.is_dir() or directory.resolve() in units:
            continue
        units.add(directory.resolve())
        for path in directory.rglob("*"):
            if path.is_symlink() or not path.is_file():
                continue
            require(path.stat().st_size<=2*1024**2,"Cannot verify other service settings.")
            data=path.read_bytes()
            require(not re.search(rb"\bk4user\b",data) and
                    not re.search(rb"(?m)^\s*(?:User|Group|SocketUser|SocketGroup)\s*=\s*(?:"+
                                  str(uid).encode()+b"|"+str(gid).encode()+rb")\s*$",data),
                    "Another service references k4user. Keep the account.")
    # Do not orphan files that could later be inherited by a reused UID/GID.
    disk=root.stat().st_dev
    skip={root/n for n in ("dev","proc","sys","run","media","mnt","boot")}
    skip.add(state)
    todo=[root]
    while todo:
        with os.scandir(todo.pop()) as entries:
            for ent in entries:
                path=Path(ent.path)
                if path in skip:
                    continue
                try:
                    info=ent.stat(follow_symlinks=False)
                except FileNotFoundError:
                    continue
                if info.st_dev!=disk:
                    continue
                require(info.st_uid!=uid and info.st_gid!=gid,
                        "Files outside Winlink still use k4user. Keep the account.")
                if stat.S_ISDIR(info.st_mode):
                    todo.append(path)

def check_account_removal(identity):
    require(os.geteuid()==0 and lookup_account()==identity,"The limited account changed. Check again.")
    reason=account_reason(identity,others())
    require(not reason,reason)
    for tool in (USERDEL,GROUPDEL):
        require(os.access(tool,os.X_OK) and tool.stat().st_uid==0 and not tool.stat().st_mode&0o022,
                "Check the K4 account tools.")
    check_dependencies(identity)

def delete_account(identity):
    # Do not force deletion or remove any home directory. Revalidate after
    # the displays restart, while rollback is still possible.
    check_account_removal(identity)
    result=subprocess.run([str(USERDEL),USER],stdin=subprocess.DEVNULL)
    try:
        pwd.getpwnam(USER)
    except KeyError:
        return
    raise RuntimeError("k4user could not be removed (status %d). Uninstall cancelled."%result.returncode)

def delete_private_group(identity):
    # Some userdel builds keep the private group. Never delete a replacement
    # or a group that acquired other members during the operation.
    try:
        group=grp.getgrnam(USER)
    except KeyError:
        return
    require(group.gr_gid==identity.pw_gid and not group.gr_mem and
            not any(p.pw_gid==group.gr_gid or p.pw_name==USER for p in pwd.getpwall()),
            "Winlink and k4user removed. A shared group was kept.")
    subprocess.run([str(GROUPDEL),USER],check=True,stdin=subprocess.DEVNULL)

def uninstall(identity,expected,remove_row,shared,finish=None,restore=None,remove_account=False):
    """Detach startup files, verify displays, then remove only confirmed Winlink data."""
    base_checks()
    require(shutil.rmtree.avoids_symlink_attacks,"Safe removal is unavailable.")
    require(check_program(app)[0]==expected,"Program changed. Check again.")
    host=check_boot(identity)
    require(others()==shared,"Custom Fn apps changed. Check again.")
    if remove_row:
        row_alone()
    before=check_state(identity,True)
    if remove_account:
        require(not shared,"Other apps may still need k4user.")
        check_account_removal(identity)
    files,links=configs(identity)
    with contextlib.ExitStack() as undo:
        if restore:
            undo.callback(restore)
        registration.unlink()
        undo.callback(write_file,registration,ENTRY)
        if remove_row:
            host.unlink()
            undo.callback(write_file,host,rowconfig)
        for p,dest in links.items():
            p.unlink()
            undo.callback(p.symlink_to,dest)
        for p,data in files.items():
            p.unlink()
            undo.callback(write_file,p,data)
        if finish:
            finish(remove_row)
        require(before==check_state(identity,True) and others()==shared,"Installation changed during removal.")
        require(check_program(app)[0]==expected,"Program changed.")
        if remove_row:
            row_alone()
        if remove_account:
            delete_account(identity)
        undo.pop_all()
    if remove_row:
        for path in (row/"plugins/generic/libk4fnrow.so",row/".k4-fn-api-v1"):
            path.unlink()
        for path in (row/"plugins/generic",row/"plugins",registration.parent,row):
            path.rmdir()
    shutil.rmtree(state)
    shutil.rmtree(app)
    if remove_account:
        delete_private_group(identity)


if __name__=="__main__":
    os.umask(0o022)
    {"stage":stage,"register":register}[sys.argv[1]](sys.argv[2])
