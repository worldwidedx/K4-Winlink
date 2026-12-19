"""Pat B2F transport integration test. No CMS, user mailbox or RF."""
import json
from pathlib import Path
import os
import subprocess
import sys
import tempfile

with tempfile.TemporaryDirectory() as path:
    root=Path(path)
    q=dict(mode="Telnet",call="N0ABC",grid="CN87",target="CMS",port=8515)
    row=dict(id="1"*32,time="2026-12-18 18:00:00",to="WL2K",folder="Outbox",
             subject="Outbound test",body="Local outbound mail",files=[dict(name="check.txt",data="YQ==")])
    row["from"]="N0ABC"
    def invoke(action):
        args=dict(q,action=action)
        adapter=sys.argv[1]
        if action=="connect":
            adapter=sys.argv[2]  # Alias points to in-process loopback peer only.
            args["password"]="TestOnly123"
        else:
            args["rows"]=[row]
        subprocess.run(["qemu-x86_64",adapter],cwd=root,env=dict(HOME=path,PATH=os.environ["PATH"]),
                       input=json.dumps(args).encode(),timeout=35,check=True)
        return json.loads((root/"result.json").read_bytes())
    invoke("stage")
    invoke("connect")
    result=invoke("collect")
    assert result["sent"]==[row["id"]], result
    assert result["inbox"][0]["subject"]=="Return test" and result["inbox"][0]["files"]==[
        dict(name="arrival.txt",data="dGVzdCBieXRlcw==")],result
    assert "TestOnly123" not in (root/"config.json").read_text()
    print("Offline Pat Telnet delivery, collection and attachments passed")

