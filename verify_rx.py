"""Receive-only Pat and ardopcf test on the K4. Never calls connect."""
import asyncio
from pathlib import Path
import tempfile
import session

with tempfile.TemporaryDirectory() as directory:
    session.WORK=Path(directory)
    request=dict(call="N0ABC",grid="CN87",bandwidth="500MAX",action="probe",rows=[])
    result=asyncio.run(session.execute(request))
    assert result["version"] and not result["sent"]
    print("Receive-only initialization passed:",result["version"])
