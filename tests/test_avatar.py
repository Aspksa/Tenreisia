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
            value=prefs.validate({"size":400,"opacity":48,"particles":73,"motion":False})
            self.assertEqual(store.save_avatar_preferences(value),value)
            self.assertEqual(prefs.read_path(db),value)
            self.assertEqual(server.Store(db).state()["avatar_preferences"],value)
            for bad in ({**value,"size":999},{**value,"opacity":0},{**value,"particles":101},{**value,"motion":"true"}):
                with self.assertRaises(server.InputError):store.save_avatar_preferences(bad)
            self.assertEqual(prefs.read_path(db),value)
            self.assertTrue(all((Path(desktop_avatar.__file__).parent/"web"/desktop_avatar.asset_name(n)).is_file() for n in prefs.SIZES))

    def test_profiles_presets_and_migration(self):
        import avatar_preferences as prefs
        import avatar_monitors as monitors
        with tempfile.TemporaryDirectory() as d:
            db=Path(d)/"db.sqlite3";store=server.Store(db)
            old={"size":280,"opacity":85,"particles":30,"motion":True}
            import json
            with store.db() as c:c.execute("INSERT INTO settings VALUES(?,?)",(prefs.KEY,json.dumps(old)))
            value=store.state()["avatar_preferences"]
            self.assertEqual(value["size"],280);self.assertEqual(value["quality"],"hd");self.assertFalse(value["locked"])
            imperial={**value,**prefs.PRESETS["imperial"],"locked":True}
            profile=prefs.validate_appearance(imperial)
            imperial["profiles"]={"Императорский":profile}
            stored=store.save_avatar_preferences(imperial)
            self.assertEqual(store.state()["avatar_preferences"],stored)
            self.assertEqual(stored["profiles"]["Императорский"],profile)
            self.assertTrue(stored["glow"] and stored["shimmer"] and stored["float"])
            for bad in ({**stored,"locked":1},{**stored,"quality":"bogus"},{**stored,"profiles":{"":profile}},{**stored,"profiles":{"bad":{**profile,"pulse":"yes"}}},{**stored,"profiles":{str(i):profile for i in range(13)}}):
                with self.assertRaises(server.InputError):store.save_avatar_preferences(bad)
            self.assertEqual(prefs.read_path(db),stored)
            with store.db() as c:c.execute("INSERT INTO requests VALUES('r','p','model','pending',NULL,'now')")
            self.assertTrue(prefs.is_working(db))
            with store.db() as c:c.execute("UPDATE requests SET state='done'")
            self.assertFalse(prefs.is_working(db))
        self.assertEqual(monitors.physical_size(320,144),480)
        self.assertEqual(monitors.physical_size(440,192),880)
        self.assertEqual(monitors.physical_size(240,96),240)
        self.assertTrue(all((Path(desktop_avatar.__file__).parent/"web"/desktop_avatar.asset_name(n)).is_file() for n in monitors.PHYSICAL_SIZES))

    def test_separate_monitor_positions(self):
        import avatar_monitors as m
        monitors=[{"id":"LEFT","bounds":(-1920,0,0,1040),"dpi":144,"primary":False},{"id":"RIGHT","bounds":(0,0,1920,1040),"dpi":96,"primary":True}]
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"monitors.json"
            initial=m.read_positions(p)
            v=m.save_positions(p,initial,monitors[0],(-1200,300),480)
            v=m.save_positions(p,v,monitors[1],(1200,500),240)
            restored=m.read_positions(p)
            self.assertEqual(restored["last"],"RIGHT");self.assertEqual(len(restored["positions"]),2)
            self.assertEqual(m.from_normalized(restored["positions"]["LEFT"],monitors[0]["bounds"],480),(-1200,300))
            self.assertEqual(m.from_normalized(restored["positions"]["RIGHT"],monitors[1]["bounds"],240),(1200,500))
            self.assertEqual(m.monitor_at(monitors,-100,300)["id"],"LEFT")
            p.write_text("{}")
            self.assertEqual(m.read_positions(p),{"last":"","positions":{}})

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
