"""Non-root mailbox worker tests. Only temporary data and synthetic credentials."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile

here=Path(__file__).resolve().parent
exe=here/"k4-engine" if (here/"k4-engine").exists() else here/"dist/k4-pat/k4-engine"
cmd=([] if os.uname().machine=="x86_64" else ["qemu-x86_64"])+[str(exe),"--panel"]


def test(root):
    for d in ("engine","panel","attachments"):
        (root/d).mkdir(mode=0o700)
    def start():
        return subprocess.Popen(cmd,cwd=root,stdin=subprocess.PIPE,stdout=subprocess.PIPE)
    def invoke(op,**kwargs):
        worker.stdin.write(json.dumps(dict(op=op,**kwargs)).encode()+b"\n")
        worker.stdin.flush()
        return json.loads(worker.stdout.readline())

    label="N0ABC"
    password="test-only-88#%!"
    with start() as worker:
        assert invoke("open")==dict(ok=True)
        assert invoke("remoteStatus")==dict(ok=True)
        assert not invoke("remoteSave",digest="bad")["ok"]
        digest=hashlib.sha384(b"globe-demo").hexdigest()
        assert invoke("remoteSave",digest=digest)==dict(ok=True)
        assert invoke("status",call=label)==dict(ok=True)
        assert not invoke("remember",call=label,password="")["ok"]
        assert invoke("remember",call=label,password=password)==dict(ok=True)
        assert not invoke("read",call=label)["ok"]
        with start() as second:
            assert not second.communicate(b'{"op":"open"}\n',timeout=8)[0]
            assert second.returncode
        worker.stdin.close()
    data=root/"panel/winlink.login"
    key=root/"engine/winlink.key"
    original=data.read_bytes()
    assert password.encode() not in original and len(key.read_bytes())==32
    assert all(p.stat().st_mode&0o777==0o600 for p in (data,key))
    with start() as worker:
        remote=root/"engine/remote-auth"
        assert remote.read_text()==digest and remote.stat().st_mode&0o777==0o600
        assert invoke("remoteStatus")==dict(ok=True,saved=True)
        assert invoke("remoteSave",digest="b"*96)==dict(ok=True)
        assert remote.read_text()=="b"*96
        assert invoke("remoteForget")==dict(ok=True) and not remote.exists()
        assert invoke("remoteStatus")==dict(ok=True)
        assert invoke("status",call=label)==dict(ok=True,saved=True)
        assert not invoke("status",call="N0XYZ")["ok"]
        assert invoke("remember",call=label,password=password)["ok"]
        assert original!=data.read_bytes()
        data.write_bytes(original[:-1]+bytes([original[-1]^1]))
        assert not invoke("status",call=label)["ok"]
        assert invoke("remember",call=label,password="replacement")["ok"]
        key.chmod(0o644)
        assert not invoke("status",call=label)["ok"]
        key.chmod(0o600)
        (root/"attachments/leak").symlink_to(key)
        assert not invoke("file",name="leak")["ok"]
        assert not invoke("file",name="../engine/winlink.key")["ok"]
        assert invoke("forget")["ok"]
        assert not data.exists() and not key.exists()
        worker.stdin.close()
    print("Private storage, restart, exclusivity, callsign, tamper, permissions, attachments and forget passed")


if __name__=="__main__":
    assert os.geteuid()!=0,"Run as the unprivileged service user"
    with tempfile.TemporaryDirectory() as temp:
        test(Path(temp))
