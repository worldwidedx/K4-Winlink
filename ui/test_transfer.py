import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import transfer


class Backup(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root = Path(t.name)
        self.req = {"kind": "Messages", "action": "probe"}
        self.req.update(token=transfer.run(self.req, self.root)["token"], action="export",
                        rows=[{"id":"a"*32, "time":"2026-12-17", "folder":"Outbox", "from":"N0ABC",
                               "to":"N0XYZ", "cc":"", "subject":"Check", "body":"Test ✓",
                               "files":[{"name":"a.txt","data":"YWJj"}]}])

    def export(self):
        self.req.update(file=transfer.run(self.req, self.root)["file"], action="read")
        return self.root / "K4-Pat" / self.req["kind"] / self.req["file"]

    def test_roundtrip_and_checksum(self):
        file = self.export()
        self.assertEqual(transfer.run(self.req, self.root)["rows"], self.req["rows"])
        data = json.loads(file.read_bytes())
        data["rows"][0]["files"][0]["data"] = "Zm9v"
        file.write_text(json.dumps(data))
        with self.assertRaisesRegex(ValueError, "checksum"):
            transfer.run(self.req, self.root)

    def test_no_space(self):
        with patch("transfer.shutil.disk_usage") as usage:
            usage.return_value.free = 0
            with self.assertRaisesRegex(ValueError, "space"):
                transfer.run(self.req, self.root)
        self.assertFalse(list(self.root.iterdir()))

    def test_inbox_read_status_and_older_backups(self):
        row = self.req["rows"][0]
        row.update(folder="Inbox", read=True)
        self.req["rows"].append(dict(row, id="b"*32))
        del self.req["rows"][1]["read"]
        self.export()
        self.assertEqual(transfer.run(self.req, self.root)["rows"], self.req["rows"])

    def test_invalid_read_status(self):
        for folder, flag in (("Inbox","yes"), ("Inbox",1), ("Sent", True)):
            with self.assertRaisesRegex(ValueError,"read status"):
                transfer.check_rows("Messages",[dict(self.req["rows"][0],folder=folder,read=flag)])

    def test_disk_changed(self):
        self.req["token"] = "changed"
        with self.assertRaisesRegex(ValueError, "changed"):
            transfer.run(self.req, self.root)

    def test_invalid_file(self):
        self.req["rows"][0]["files"][0]["name"] = "../x"
        with self.assertRaisesRegex(ValueError, "attachment"):
            transfer.run(self.req, self.root)

    def test_logs(self):
        self.req.update(kind="Logs", rows=[dict(id="a"*32, time="utc", station="N0ABC",
                        status="done", mode="ARDOP", body="connected\npassword dummy\nclosed")])
        file = self.export()
        self.assertNotIn(b"dummy", file.read_bytes())
        self.assertIn("redacted",transfer.run(self.req, self.root)["rows"][0]["body"])

    def test_front_port_required(self):
        import front_port
        with patch.object(front_port, "BLOCKS", self.root):
            with self.assertRaisesRegex(front_port.UsbExportError, "front USB"):
                transfer.run(self.req)

    def test_managed_front_volume(self):
        import front_port
        from types import SimpleNamespace
        opts=["nodev","nosuid","noexec","rw"]
        with patch.object(front_port,"_mounts",return_value=[("/run/k4patusb",("8:17","vfat",opts))]), \
             patch.object(front_port.os,"fstat",return_value=SimpleNamespace(st_dev=2065)), \
             patch.object(front_port.os,"major",return_value=8,create=True), \
             patch.object(front_port.os,"minor",return_value=17,create=True):
            front_port._verify("/run/k4patusb","8:17",77,True)
            with self.assertRaises(front_port.UsbExportError):
                front_port._verify("/run/k4patusb","8:33",77,True)
            opts[-1]="ro"
            with self.assertRaises(front_port.UsbExportError):
                front_port._verify("/run/k4patusb","8:17",77,True)
            opts.remove("noexec")
            with self.assertRaises(front_port.UsbExportError):
                front_port._verify("/run/k4patusb","8:17",77,False)


if __name__ == "__main__":
    unittest.main()
