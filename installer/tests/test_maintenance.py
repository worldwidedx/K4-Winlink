"""Use the actual signed package, synthetic owners and disposable Linux trees."""
import contextlib
import fcntl
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT/"dist/k4-pat"))
import winlink_layout as m
import winlink_update as u
import winlink_admin as admin
check_fixture=m.check_dependencies

RELEASE = ROOT/"dist/K4-Winlink-Install.zip"
LEGACY = ROOT/"build/usb-release/legacy.zip"
ACCOUNT = SimpleNamespace(pw_name="k4user",pw_uid=990,pw_gid=986,pw_dir="/nonexistent",pw_shell="/sbin/nologin")


class SignedPackage(unittest.TestCase):
    def test_real_archive(self):
        raw = RELEASE.read_bytes()
        version, files = u.verify(raw,current="v0.0.0-beta")
        self.assertEqual(version, u.VERSION)
        self.assertEqual(set(files), m.assets)
        for name,content in files.items():
            self.assertEqual(content,(ROOT/"dist/k4-pat"/name).read_bytes())
        with zipfile.ZipFile(RELEASE) as z:
            member = "K4-Winlink/Install-K4-Winlink"
            self.assertNotIn("K4-Winlink/start", z.namelist())
            self.assertEqual(z.read(member), (ROOT/"installer"/member).read_bytes().replace(b"\r\n",b"\n"))
            self.assertTrue((z.getinfo(member).external_attr >> 16) & 0o111)
            for guide in ("K4-Winlink/README.md", "K4-Winlink/README.txt"):
                self.assertIn(b"bash /run/archiso/bootmnt/K4-Winlink/Install-K4-Winlink", z.read(guide))
                self.assertNotIn(b"K4-Winlink/start", z.read(guide))
            for path in z.namelist():
                self.assertEqual(z.read(path),(ROOT/"dist"/path).read_bytes())
        with self.assertRaisesRegex(RuntimeError,"already installed"):
            u.verify(raw)
        with self.assertRaisesRegex(RuntimeError,"older"):
            u.verify(raw,current="v100.0.0")

    def test_reject_tamper_before_parsing(self):
        raw = RELEASE.read_bytes()
        with patch.object(u,"_payload",side_effect=AssertionError("opened unverified ZIP")):
            for bad in (raw[:-1], raw+b"!", b"X"+raw[1:], raw[:345]+bytes([raw[345]^1])+raw[346:]):
                with self.assertRaises(RuntimeError):
                    u.verify(bad)


@unittest.skipUnless(os.geteuid()==0,"requires temporary Linux file ownership")
class Transaction(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = RELEASE.read_bytes()
        _, cls.files = u.verify(cls.data,current="v0.0.0-beta")
        cls.digest = m.sha(m.manifest(cls.files))

    def setUp(self):
        stack=contextlib.ExitStack()
        self.addCleanup(stack.close)
        self.addCleanup(os.umask,os.umask(0o022))
        base=Path(stack.enter_context(tempfile.TemporaryDirectory()))
        self.base=base
        opt=base/"opt"
        system=base/"system"
        row=opt/"k4-fn-row"
        for folder in (opt,system,base/"local"):
            folder.mkdir()
        for tool in ("userdel","groupdel"):
            fake=base/tool
            fake.write_bytes(b"fixture")
            fake.chmod(0o755)
        # Never run an account command. Both its path and subprocess are fakes.
        self.run=stack.enter_context(patch.object(m.subprocess,"run"))
        self.run.return_value.returncode=0
        group=SimpleNamespace(gr_name="k4user",gr_gid=986,gr_mem=[])
        self.group=group
        self.users=stack.enter_context(patch.object(m.pwd,"getpwall",return_value=[ACCOUNT]))
        self.lookup=stack.enter_context(patch.object(m.pwd,"getpwnam",side_effect=KeyError))
        self.groups=stack.enter_context(patch.object(m.grp,"getgrall",return_value=[group]))
        self.group_lookup=stack.enter_context(patch.object(m.grp,"getgrnam",side_effect=KeyError))
        stack.enter_context(patch.multiple(m,app=opt/"k4-pat",state=base/"local/k4-pat",
                            SYSTEM=system,row=row,registration=row/"apps.d/20-pat.app",
                            USERDEL=base/"userdel",GROUPDEL=base/"groupdel",UNIT_DIRS=(),
                            drop=system/"ksrv.service.d/90-k4-fn-row.conf",
                            lookup_account=lambda:ACCOUNT,ensure_account=lambda:ACCOUNT))
        self.scan=stack.enter_context(patch.object(m,"check_dependencies",wraps=lambda account:
            check_fixture(account,self.base)))
        self.display=stack.enter_context(patch.object(admin,"verify_displays"))
        self.control=stack.enter_context(patch.object(admin,"control"))
        self.idle=stack.enter_context(patch.object(admin,"idle"))
        self.ft8=m.registration.parent/"10-ft8.app"
        self.mail=m.state/"panel/mail"
        self.host=m.row/"plugins/generic/libk4fnrow.so"

    def save_data(self):
        self.datafiles=[self.mail,m.state/"engine/remote-auth",m.state/"engine/live-calibrations.json",
                        m.state/"attachments/letter.txt",m.state/"engine/session.lock"]
        for path in self.datafiles:
            path.write_bytes(b"fixture")
            os.chown(path,ACCOUNT.pw_uid,ACCOUNT.pw_gid)
            path.chmod(0o600)

    def check_data(self):
        m.check_state(ACCOUNT,True)
        for path in self.datafiles:
            self.assertEqual(path.read_bytes(),b"fixture")

    def test_fresh_and_verify_then_keep_empty_row(self):
        m.provision(self.files)
        self.assertEqual(m.check_boot(ACCOUNT),m.drop)
        self.assertEqual(m.check_program(m.app),(self.digest,u.VERSION))
        self.assertFalse(m.upgrade(self.files,ACCOUNT,self.digest))
        self.assertEqual({p.suffix for p in m.SYSTEM.glob("run-*")},{".mount",".automount"})
        self.assertFalse(list(m.SYSTEM.glob("*.service")))
        self.save_data()
        token=admin.inspect("uninstall",ACCOUNT)[0]["token"]
        admin.apply("keep",token)
        self.run.assert_not_called()
        self.display.assert_called_with(False,True)
        self.assertEqual(m.row_state(),m.drop)
        self.assertFalse(m.registration.exists() or m.app.exists() or m.state.exists())
        self.assertFalse(list(m.SYSTEM.glob("run-*")))
        m.provision(self.files)
        self.assertEqual(m.check_boot(ACCOUNT),m.drop)

    def test_remove_last_row(self):
        m.provision(self.files)
        self.save_data()
        reply=admin.inspect("uninstall",ACCOUNT)[0]
        self.assertFalse(reply["shared"])
        admin.apply("remove",reply["token"])
        self.run.assert_not_called()
        self.display.assert_called_with(False,False)
        for p in (m.app,m.state,m.registration,m.row,m.drop,*sum([list(i) for i in m.configs(ACCOUNT)],[])):
            self.assertFalse(m.exists(p))

    def test_shared_and_changed_row(self):
        m.provision(self.files)
        self.save_data()
        before=admin.inspect("uninstall",ACCOUNT)[0]
        self.ft8.write_bytes(b"existing app")
        host=self.host.stat().st_ino
        with self.assertRaisesRegex(RuntimeError,"changed"):
            admin.apply("remove",before["token"])
        after=admin.inspect("uninstall",ACCOUNT)[0]
        self.assertTrue(after["shared"])
        self.assertNotIn("accountToken",after)
        with self.assertRaisesRegex(RuntimeError,"Other apps"):
            admin.apply("remove",after["token"])
        self.control.assert_not_called()
        self.check_data()
        admin.apply("keep",after["token"])
        self.assertEqual(self.ft8.read_bytes(),b"existing app")
        self.assertEqual(self.host.stat().st_ino,host)
        self.assertEqual(m.row_state(),m.drop)
        self.assertFalse(m.registration.exists())

    def test_opt_in_and_separate_token(self):
        m.provision(self.files)
        self.save_data()
        reply=admin.inspect("uninstall",ACCOUNT)[0]
        self.assertNotEqual(reply["accountToken"],reply["token"])
        with self.assertRaisesRegex(RuntimeError,"changed"):
            admin.apply("keep-row-delete-user",reply["token"])
        self.run.assert_not_called()
        self.check_data()
        admin.apply("keep-row-delete-user",reply["accountToken"])
        self.assertEqual(self.run.call_count,1)
        self.assertEqual(self.run.call_args.args[0],[str(self.base/"userdel"),"k4user"])
        self.assertEqual(self.scan.call_count,2)
        self.assertEqual(m.row_state(),m.drop)
        self.assertFalse(m.app.exists() or m.state.exists())

    def test_remove_unused_group_and_row(self):
        m.provision(self.files)
        reply=admin.inspect("uninstall",ACCOUNT)[0]
        self.group_lookup.side_effect=None
        self.group_lookup.return_value=self.group
        self.run.side_effect=lambda *a,**kw: (setattr(self.users,"return_value",[]) or SimpleNamespace(returncode=0))
        admin.apply("remove-row-delete-user",reply["accountToken"])
        self.assertEqual([call.args[0] for call in self.run.call_args_list],
                         [[str(self.base/t),"k4user"] for t in ("userdel","groupdel")])
        self.assertFalse(m.row.exists())

    def test_mapper_without_fn_button_prevents_deletion(self):
        m.provision(self.files)
        self.save_data()
        token=admin.inspect("uninstall",ACCOUNT)[0]["accountToken"]
        (m.app.parent/"k4-user-mapper").mkdir()
        reply=admin.inspect("uninstall",ACCOUNT)[0]
        self.assertFalse(reply["shared"])
        self.assertIn("MIDI mapper",reply["accountReason"])
        self.assertNotIn("accountToken",reply)
        with self.assertRaisesRegex(RuntimeError,"MIDI mapper"):
            admin.apply("keep-row-delete-user",token)
        self.run.assert_not_called()
        self.control.assert_not_called()
        self.check_data()

    def test_account_guard_blocks_orphaned_files_processes_and_units(self):
        m.provision(self.files)
        self.save_data()
        reply=admin.inspect("uninstall",ACCOUNT)[0]
        path=self.base/"other-data"
        path.touch()
        os.chown(path,ACCOUNT.pw_uid,0)
        with self.assertRaisesRegex(RuntimeError,"outside"):
            admin.apply("keep-row-delete-user",reply["accountToken"])
        path.unlink()
        service=m.SYSTEM/"unrelated.service"
        service.write_text("[Service]\nUser=k4user\n")
        with self.assertRaisesRegex(RuntimeError,"service"):
            admin.apply("keep-row-delete-user",reply["accountToken"])
        service.unlink()
        proc=self.base/"proc/123"
        proc.mkdir(parents=True)
        (proc/"status").write_text("Name: helper\nUid:\t990\t990\n")
        with self.assertRaisesRegex(RuntimeError,"process"):
            admin.apply("keep-row-delete-user",reply["accountToken"])
        self.check_data()
        self.run.assert_not_called()

    def test_rollback_when_dependency_appears_or_userdel_fails(self):
        m.provision(self.files)
        self.save_data()
        token=admin.inspect("uninstall",ACCOUNT)[0]["accountToken"]
        self.scan.side_effect=[None,RuntimeError("new dependency")]
        with self.assertRaisesRegex(RuntimeError,"new dependency"):
            admin.apply("remove-row-delete-user",token)
        self.assertEqual(m.check_boot(ACCOUNT),m.drop)
        self.check_data()
        self.run.assert_not_called()
        self.scan.side_effect=None
        self.lookup.side_effect=None
        self.lookup.return_value=ACCOUNT
        self.run.return_value.returncode=8
        with self.assertRaisesRegex(RuntimeError,"could not be removed"):
            admin.apply("remove-row-delete-user",token)
        self.assertEqual(m.check_boot(ACCOUNT),m.drop)
        self.assertEqual(m.check_program(m.app)[0],self.digest)
        self.check_data()
        self.assertEqual(self.run.call_count,1)

    @unittest.skipUnless(LEGACY.exists(),"prior development build not available")
    def test_installed_development_build_to_signed_release(self):
        m.provision(self.files)
        self.save_data()
        self.ft8.write_bytes(b"existing FT8")
        host=self.host.stat().st_ino
        with zipfile.ZipFile(LEGACY) as z:
            for name in m.assets-m.legacy_assets:
                (m.app/name).unlink()
            for name in m.legacy_assets|{"SHA256SUMS"}:
                (m.app/name).write_bytes(z.read(name))
        previous,version=m.check_program(m.app)
        self.assertEqual(version,"legacy")
        self.assertTrue(m.upgrade(self.files,ACCOUNT,previous))
        self.assertEqual(m.check_program(m.app),(self.digest,u.VERSION))
        self.check_data()
        self.assertEqual(self.host.stat().st_ino,host)
        self.assertEqual(self.ft8.read_bytes(),b"existing FT8")

    def test_removal_rolls_back_and_locks(self):
        m.provision(self.files)
        self.save_data()
        token=admin.inspect("uninstall",ACCOUNT)[0]["token"]
        for target in (m.state/"panel",m.state/"engine/session.lock"):
            fd=os.open(target,os.O_RDONLY)
            try:
                fcntl.flock(fd,fcntl.LOCK_EX)
                with self.assertRaisesRegex(RuntimeError,"Finish active"):
                    admin.apply("remove",token)
            finally:
                os.close(fd)
        self.display.side_effect=[None,RuntimeError("display error"),None]
        with self.assertRaisesRegex(RuntimeError,"display error"):
            admin.apply("remove",token)
        self.display.side_effect=None
        self.assertEqual(m.check_boot(ACCOUNT),m.drop)
        self.check_data()
        self.mail.write_bytes(b"new mail")
        with self.assertRaisesRegex(RuntimeError,"changed"):
            admin.apply("remove",token)
        self.mail.unlink()
        self.mail.symlink_to(self.host)
        with self.assertRaisesRegex(RuntimeError,"Unexpected item"):
            admin.inspect("uninstall",ACCOUNT)
        self.assertEqual(m.check_boot(ACCOUNT),m.drop)

    def test_preview_and_apply_newer_signature_unchanged_ui(self):
        # An earlier release has the same front-USB trust anchor and UI.
        earlier="v0.0.0-beta"
        old=self.files.copy()
        old["winlink_update.py"]=old["winlink_update.py"].replace(
            repr(u.VERSION).encode(),repr(earlier).encode())
        m.provision(old)
        self.save_data()
        inode=(m.app/m.plugin).stat().st_ino
        drive=("a"*64,self.data)
        verify=u.verify
        with patch.object(u,"VERSION",earlier),patch.object(u,"verify",lambda raw:verify(raw,earlier)), \
             patch.object(admin,"confirmed_source",return_value=drive):
            reply=admin.inspect("update",ACCOUNT,drive)[0]
            self.assertFalse(reply["restart"])
            other=admin.inspect("update",ACCOUNT,("b"*64,self.data))[0]
            with self.assertRaisesRegex(RuntimeError,"changed"):
                admin.apply("update",other["token"])
            os.umask(0o077)
            admin.apply("update",reply["token"])
        self.assertEqual((m.app/m.plugin).stat().st_ino,inode)
        self.assertEqual(m.check_program(m.app),(self.digest,u.VERSION))
        for path in m.app.rglob("*"):
            self.assertEqual(path.stat().st_mode&7,5 if path.is_dir() or path.name in m.EXECUTABLES else 4)
        self.display.assert_called_with(refresh=False)
        self.check_data()

    def test_failed_display_update_restores_old_program(self):
        m.provision(self.files)
        self.save_data()
        new=self.files.copy()
        new["winlink_update.py"]=new["winlink_update.py"].replace(
            repr(u.VERSION).encode(),b"'v100.0.0'")
        new[m.plugin]+=b"test"
        restored=[]
        def fail(changed):
            self.assertTrue(changed)
            raise RuntimeError("display error")
        with self.assertRaisesRegex(RuntimeError,"display error"):
            m.upgrade(new,ACCOUNT,self.digest,fail,lambda:restored.append(True))
        self.assertEqual(restored,[True])
        self.assertEqual(m.check_program(m.app),(self.digest,u.VERSION))
        self.assertFalse(list(m.app.parent.glob(".winlink-update-*")))
        self.check_data()

