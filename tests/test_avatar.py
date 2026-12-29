import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch,MagicMock
import desktop_avatar
import server

class AvatarTests(unittest.TestCase):
    def test_persist_position_and_validation(self):
        with tempfile.TemporaryDirectory() as d:
            store=server.Store(Path(d)/"db.sqlite3")
            self.assertEqual(store.state()["avatar_position"],{"x":1,"y":1})
            store.save_avatar_position({"x":0.23,"y":0.7})
            self.assertEqual(server.Store(Path(d)/"db.sqlite3").state()["avatar_position"],{"x":0.23,"y":0.7})
            for position in ({"x":-1,"y":0},{"x":0,"y":2},{"x":True,"y":0},{"x":float("nan"),"y":0}):
                with self.assertRaises(server.InputError):store.save_avatar_position(position)
            self.assertEqual(store.state()["avatar_position"],{"x":0.23,"y":0.7})

    def test_avatar_size_shared_with_desktop(self):
        with tempfile.TemporaryDirectory() as d:
            data=Path(d);store=server.Store(data/"tenreisia.sqlite3")
            self.assertEqual(store.state()["avatar_size"],"normal")
            store.save_avatar_size({"size":"large"})
            self.assertEqual(desktop_avatar.read_size(data),"large")
            desktop_avatar.write_size(data,"small")
            self.assertEqual(store.state()["avatar_size"],"small")
            with self.assertRaises(server.InputError):store.save_avatar_size({"size":"invalid"})
            self.assertEqual(store.state()["avatar_size"],"small")

    def test_visual_preferences_persist_and_validate(self):
        import avatar_preferences as prefs
        with tempfile.TemporaryDirectory() as d:
            data=Path(d);db=data/"tenreisia.sqlite3";store=server.Store(db)
            store.save_avatar_size({"size":"large"})
            self.assertEqual(store.state()["avatar_preferences"]["size"],320)
            value={"size":400,"opacity":48,"particles":73,"motion":False}
            self.assertEqual(store.save_avatar_preferences(value),value)
            self.assertEqual(prefs.read_path(db),value)
            self.assertEqual(server.Store(db).state()["avatar_preferences"],value)
            for bad in ({**value,"size":999},{**value,"opacity":0},{**value,"particles":101},{**value,"motion":"true"}):
                with self.assertRaises(server.InputError):store.save_avatar_preferences(bad)
            self.assertEqual(prefs.read_path(db),value)
            self.assertTrue(all((Path(desktop_avatar.__file__).parent/"web"/desktop_avatar.asset_name(n)).is_file() for n in prefs.SIZES))

    def test_multimonitor_native_position(self):
        bounds=(-1920,-200,1920,1080)
        self.assertEqual(desktop_avatar.clamp_position(-5000,-1000,bounds),(-2115,-395))
        self.assertEqual(desktop_avatar.clamp_position(9000,9000,bounds),(1875,1035))
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"pos.json"
            desktop_avatar.save_position(p,(-400,50))
            self.assertEqual(desktop_avatar.read_position(p,bounds),(-400,50))
            self.assertEqual(desktop_avatar.read_position(p,(0,0,800,600)),(-195,50))
            p.write_text("invalid")
            self.assertEqual(desktop_avatar.read_position(p,(0,0,800,600)),(538,280))

    def test_companion_only_explicit_single_instance(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);companion=server.DesktopCompanion(p)
            companion.supported=True
            process=MagicMock()
            process.poll.return_value=None
            def ready(*args,**kwargs):
                (p/"desktop-avatar.ready").write_text("ready")
                return process
            self.assertFalse(companion.status()["active"])
            with patch("server.subprocess.Popen",side_effect=ready) as proc:
                self.assertTrue(companion.show(12345)["active"])
                self.assertTrue(companion.show(12345)["active"])
                proc.assert_called_once()
                self.assertIn("12345",proc.call_args.args[0])
                self.assertFalse(companion.hide()["active"])
                process.terminate.assert_called_once()
    def test_unsupported_desktop(self):
        with tempfile.TemporaryDirectory() as d:
            companion=server.DesktopCompanion(Path(d))
            companion.supported=False
            with self.assertRaises(server.InputError):companion.show(12345)

    @unittest.skipUnless(os.name=="nt","Native Windows companion requires Windows")
    def test_native_windows_start_and_close(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);companion=server.DesktopCompanion(p)
            self.assertTrue(companion.supported,"Windows Python must include Tkinter")
            try:
                status=companion.show(12345)
                self.assertTrue(status["active"])
                self.assertTrue((p/"desktop-avatar.ready").is_file())
            finally:companion.hide()
            self.assertFalse(companion.status()["active"])

if __name__=="__main__":unittest.main()
