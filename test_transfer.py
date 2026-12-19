"""Winlink Trash metadata and attachment checks using a temporary USB folder."""
import base64
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from ui import transfer


class UsbAttachment(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        (self.root / "Reports").mkdir()
        self.name = "check-in 1.csv"
        self.src = self.root / "Reports" / self.name
        self.src.write_bytes(bytes(range(256)) * 4)
        self.token = transfer.run(dict(kind="Messages", action="browse"), self.root)["token"]
        self.parts = ["Reports"]
        self.entry = self.ask("browse", parts=self.parts)["entries"][0]
        self.file = self.ask("attach", parts=self.parts, file=self.name, stamp=self.entry["stamp"])

    def ask(self, action, **kw):
        return transfer.run(dict(kind="Messages", action=action, token=self.token, **kw), self.root)

    def test_round_trip_and_collision(self):
        self.assertEqual(self.entry["bytes"], 1024)
        self.assertEqual(self.file, dict(name=self.name, data=base64.b64encode(self.src.read_bytes()).decode()))
        self.assertEqual(self.ask("attachmentDrive")["token"], self.token)
        target = self.root / "K4-Pat" / "Attachments"
        self.assertEqual(self.ask("saveFile", file=self.file)["file"], self.name)
        copy = self.ask("saveFile", file=dict(self.file, data="Yg=="))
        self.assertEqual(copy["file"], "check-in 1 (1).csv")
        self.assertEqual((target / self.name).read_bytes(), self.src.read_bytes())
        self.assertEqual((target / copy["file"]).read_bytes(), b"b")

    def test_change_or_removal(self):
        self.src.write_bytes(b"Changed")
        with self.assertRaisesRegex(ValueError, "changed"):
            self.ask("attach", parts=self.parts, file=self.name, stamp=self.entry["stamp"])
        self.src.unlink()
        with self.assertRaises(OSError):
            self.ask("attach", parts=self.parts, file=self.name, stamp=self.entry["stamp"])
        self.token = "replacement"
        for action in ("browse", "attach", "saveFile"):
            with self.assertRaisesRegex(ValueError, "Drive changed"):
                self.ask(action, parts=self.parts, file=self.file)

    def test_compose_from_logs(self):
        req = dict(kind="Logs", action="browse", parts=self.parts, token=self.token)
        entry = transfer.run(req, self.root)["entries"][0]
        self.assertEqual(transfer.run(dict(req, action="attach", file=entry["name"],
                                           stamp=entry["stamp"]), self.root), self.file)

    def test_limits(self):
        for size in (0, transfer.ATTACH_LIMIT, transfer.ATTACH_LIMIT+1):
            self.src.write_bytes(b"a"*size)
            stamp = self.ask("browse", parts=self.parts)["entries"][0]["stamp"]
            if size > transfer.ATTACH_LIMIT:
                with self.assertRaisesRegex(ValueError, "1 MiB"):
                    self.ask("attach", parts=self.parts, file=self.name, stamp=stamp)
            else:
                result = self.ask("attach", parts=self.parts, file=self.name, stamp=stamp)
                self.assertEqual(len(base64.b64decode(result["data"])), size)

    def test_paths(self):
        for name in ("..", ".", "/etc", "..\\test", "a/b", "a:b", "\r\n", "nul.txt", "x."):
            with self.subTest(name=name):
                with self.assertRaises(ValueError):
                    self.ask("browse", parts=[name])
                with self.assertRaises(ValueError):
                    self.ask("attach", parts=[], file=name, stamp="")
                with self.assertRaises(ValueError):
                    self.ask("saveFile", file=dict(self.file, name=name))
        self.assertFalse((self.root / "K4-Pat").exists())

    @unittest.skipIf(os.name == "nt", "Linux volume behavior")
    def test_symlink_and_fifo(self):
        (self.root / "K4-Pat").symlink_to(self.root / "Reports", target_is_directory=True)
        (self.root / "link").symlink_to(self.src)
        os.mkfifo(self.root / "pipe")
        self.assertEqual(self.ask("browse")["entries"], [dict(name="Reports", folder=True)])
        with self.assertRaises(ValueError):
            self.ask("saveFile", file=self.file)
        with self.assertRaises(ValueError):
            self.ask("browse", parts=["K4-Pat"])
        for name in ("link", "pipe"):
            with self.assertRaises(ValueError):
                self.ask("attach", parts=[], file=name, stamp=self.entry["stamp"])

    def test_write_failure_does_not_remove_previous_file(self):
        self.ask("saveFile", file=self.file)
        with patch.object(transfer.os, "fsync", side_effect=OSError("disk error")), self.assertRaises(OSError):
            self.ask("saveFile", file=self.file)
        target = self.root / "K4-Pat" / "Attachments"
        self.assertEqual(list(target.iterdir()), [target / self.name])
        self.assertEqual((target / self.name).read_bytes(), self.src.read_bytes())


class TrashBackup(unittest.TestCase):
    def setUp(self):
        self.row = dict(id="a"*32, time="2026-12-18 05:00:00", folder="Trash",
                        to="N0ABC", cc="", subject="Check-in", body="Test",
                        files=[dict(name="log.csv", data="YSxiCg==")],
                        **{"from": "N0XYZ"})

    def test_export_import(self):
        rows = [dict(self.row, id=str(i)*32, trashFrom=name)
                for i,name in enumerate(("Inbox", "Outbox", "Drafts", "Sent"))]
        rows[0]["read"] = True
        rows.append(self.row)  # older Trash record without origin
        with tempfile.TemporaryDirectory() as drive:
            request = dict(kind="Messages", action="probe")
            probe = transfer.run(request, drive)
            result = transfer.run(dict(request, action="export", rows=rows, token=probe["token"]), drive)
            read = transfer.run(dict(request, action="read", file=result["file"], token=probe["token"]), drive)
            self.assertEqual(read["rows"], rows)

    def test_invalid_origin_and_read_state(self):
        for fields in (dict(trashFrom="Trash"),dict(trashFrom="unknown"),
                       dict(trashFrom="Inbox",folder="Sent"),dict(trashFrom="Drafts",read=True),
                       dict(trashFrom="Inbox",read=1),dict(trashFrom="Inbox",password="unexpected")):
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                transfer.check_rows("Messages", [dict(self.row, **fields)])

