import os
import struct
import tempfile
import unittest
from pathlib import Path
import avatar_catalog as gallery
import avatar_preferences as prefs
import server

WEB=Path(__file__).resolve().parents[1]/"web"

class GalleryTests(unittest.TestCase):
    def test_assets_and_whitelist(self):
        self.assertEqual(len(gallery.CATALOG),11)
        self.assertEqual(len(gallery.BY_ID),11)
        for pose in gallery.CATALOG[1:]:
            p=WEB/pose["hd"][1:]
            with p.open("rb") as f:header=f.read(29)
            self.assertEqual(header[:8],b"\x89PNG\r\n\x1a\n")
            self.assertEqual(struct.unpack(">II",header[16:24]),(1254,1254))
            self.assertEqual(header[25],6)
            for k in ("balanced","thumb"):
                self.assertTrue((WEB/pose[k][1:]).is_file())
                self.assertEqual(gallery.STATIC[pose[k]][1],"image/webp")
        self.assertNotIn("/poses/../../server.py",gallery.STATIC)
    def test_selection_persists_and_old_settings_migrate(self):
        with tempfile.TemporaryDirectory() as d:
            db=Path(d)/"db.sqlite3";store=server.Store(db)
            self.assertEqual(store.state()["avatar_preferences"]["pose"],"classic")
            original=store.state()["avatar_preferences"]
            old={k:v for k,v in original.items() if k!="pose"}
            self.assertEqual(prefs.validate(old)["pose"],"classic")
            store.save_avatar_preferences({**old,"pose":"pose-10","profiles":{"Образ":{**old,"pose":"pose-03"}}})
            result=server.Store(db).state()["avatar_preferences"]
            self.assertEqual(result["pose"],"pose-10")
            self.assertEqual(result["profiles"]["Образ"]["pose"],"pose-03")
            for bad in ("../secret",{},8,None):
                with self.assertRaises(ValueError):prefs.validate({**old,"pose":bad})
    @unittest.skipUnless(os.name=="nt","Windows GDI+")
    def test_windows_resize(self):
        with tempfile.TemporaryDirectory() as d:
            for pose,size in (("pose-01",240),("pose-10",480)):
                p=gallery.native_image(WEB,d,pose,size)
                self.assertEqual(struct.unpack(">II",p.read_bytes()[16:24]),(size,size))
                self.assertEqual(p,gallery.native_image(WEB,d,pose,size))
            self.assertEqual(gallery.native_image(WEB,d,"pose-01",1254),WEB/"poses/pose-01.png")
    @unittest.skipUnless(os.name=="nt","Native Windows companion")
    def test_native_selected_pose(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);store=server.Store(root/"tenreisia.sqlite3")
            store.save_avatar_preferences({**store.state()["avatar_preferences"],"pose":"pose-04"})
            companion=server.DesktopCompanion(root)
            try:
                self.assertTrue(companion.show(12345)["active"])
                self.assertTrue(any((root/"avatar-cache").glob("pose-04-*.png")))
            finally:companion.hide()
