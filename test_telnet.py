"""Offline session boundary checks. The Go loopback test exercises B2F itself."""
import asyncio
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import session


class Telnet(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.q = dict(action="connect", call="N0ABC", mode="Telnet", grid="", rows=[],
                      target="CMS", confirm="INTERNET", password="local-test")
        for key, value in (("WORK", self.root), ("progress", lambda msg: None)):
            p = patch.object(session, key, value)
            p.start()
            self.addCleanup(p.stop)

    def test_confirmation(self):
        session.validate(dict(self.q, password="", useSaved=True))
        for changes in (dict(target="N0XYZ"), dict(confirm="SEND"), dict(password=""),
                        dict(action="tune"), dict(action="probe"), dict(call="")):
            with self.assertRaises(ValueError):
                session.validate(dict(self.q, **changes))

    async def test_spool(self):
        calls = []
        async def invoke(work, q, action, timeout=20):
            calls.append(action)
            if action == "connect":
                self.assertEqual(timeout, 300)
                self.assertEqual(q["password"], "local-test")
            return {}
        with patch.object(session, "invoke", invoke), patch.object(session, "radio", None):
            result = await session.execute(self.q)
            self.assertEqual(result["status"], "Exchange complete")
            self.assertEqual(result["mode"], "Telnet")
            self.assertEqual(calls, ["stage", "connect", "collect"])
            pending = (self.root / "pending/request.json").read_text()
            self.assertNotIn("local-test", pending)
            self.assertNotIn("bandwidth", json.loads(pending))
            self.assertNotIn("dial", json.loads(pending))
            with self.assertRaisesRegex(ValueError, "Recover"):
                await session.execute(self.q)
            with self.assertRaisesRegex(ValueError, "original"):
                await session.execute(dict(self.q, action="recover", call="N0XYZ"))
            recovered = await session.execute(dict(self.q, action="recover"))
            self.assertTrue(recovered["commit"])
            self.assertEqual(recovered["station"], "CMS")
            self.assertEqual(calls[3:], ["collect"])

    async def test_interrupted_collects(self):
        async def invoke(work, q, action, timeout=20):
            if action == "connect":
                raise asyncio.CancelledError
            return dict(sent=["accepted"]) if action == "collect" else {}
        with patch.object(session, "invoke", invoke):
            result = await session.execute(self.q)
            self.assertEqual(result["sent"], ["accepted"])
            self.assertTrue(result["commit"])

    def test_login_and_network_errors(self):
        error = session.connection_failure
        self.assertIn("8772", error(self.root, b"", "Telnet"))
        (self.root / "events.jsonl").write_text(json.dumps(dict(
            what="exchange", success=False, error="secure login failed")))
        self.assertIn("secure login failed", error(self.root, b"", "Telnet"))

