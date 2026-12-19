"""First install into a temporary empty filesystem. No system mutations."""
import hashlib
import importlib.util
import os
from pathlib import Path
import pwd
import tempfile
import unittest
from unittest.mock import patch


class FirstInstall(unittest.TestCase):
    def test_standalone(self):
        here = Path(__file__).resolve().parent
        package = here/"dist/k4-pat"
        spec = importlib.util.spec_from_file_location("installer",here/"install-k4.py")
        installer = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(installer)
        manifest = hashlib.sha256((package/"SHA256SUMS").read_bytes()).hexdigest()
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            opt = root/"opt"
            opt.mkdir()
            service = root/"units"
            service.mkdir()
            installer.app = opt/"k4-pat"
            installer.row = opt/"k4-fn-row"
            installer.registration = installer.row/"apps.d/20-pat.app"
            installer.state = root/"var/pat"
            installer.state.parent.mkdir()
            installer.drop = service/"ksrv.service.d/90-k4-fn-row.conf"
            self.addCleanup(os.umask,os.umask(0o022))
            account=pwd.getpwuid(os.geteuid())
            self.addCleanup(os.chdir,Path.cwd())
            os.chdir(package)
            with patch.object(installer,"ensure_account",return_value=account), \
                 patch.object(os,"chown"):
                installer.stage(manifest)
            self.assertTrue(installer.drop.exists())
            self.assertEqual((installer.row/installer.plugin.replace("libk4pat","libk4fnrow")).read_bytes(),
                             (package/"libk4fnrow.so").read_bytes())
            self.assertFalse(installer.registration.exists())
            for folder in ("engine","panel","attachments"):
                self.assertEqual((installer.state/folder).stat().st_mode&0o777,0o700)
            # Model the root-owned host created by stage, but never require root here.
            lstat=Path.lstat
            def owner(path):
                info=list(lstat(path))
                info[4]=0
                return os.stat_result(info)
            with patch.object(Path,"lstat",owner),patch.object(installer,"front_usb") as usb:
                installer.register(manifest)
                usb.assert_called_once()
                with self.assertRaises(RuntimeError):installer.register(manifest)
            self.assertEqual(installer.registration.read_bytes(),(package/"20-pat.app").read_bytes())
            for name in installer.assets:
                if name.endswith((".py",".so")):
                    contents=(installer.app/name).read_bytes()
                    for forbidden in (b"/opt/k4-ft8",b"/var/local/k4-ft8",b"import live_tx"):
                        self.assertNotIn(forbidden,contents)
            self.assertEqual(list((installer.state/"engine").iterdir()),[])


if __name__=="__main__":
    unittest.main()
