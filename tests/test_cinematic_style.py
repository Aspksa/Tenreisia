import tempfile
import unittest
from pathlib import Path
import chat_preferences as cp
import server

class CinematicStyleTests(unittest.TestCase):
    def test_existing_and_new_style_profiles(self):
        old={k:v for k,v in cp.DEFAULT_VIEW.items() if k!="background"}
        self.assertEqual(cp.view(old)["background"],"plain")
        with tempfile.TemporaryDirectory() as d:
            store=server.Store(Path(d)/"db.sqlite3")
            for background in cp.BACKGROUNDS:
                profile=cp.style({**old,"theme":"gold","background":background})
                view={**old,"background":background,"profiles":{"Вечер":profile}}
                store.save_chat_setting("chat_view",view,cp.view)
                restored=server.Store(store.path).state()["chat_view"]
                self.assertEqual(restored["background"],background)
                self.assertEqual(restored["profiles"]["Вечер"]["background"],background)
            for invalid in ("https://example.invalid",{},True):
                with self.assertRaises(server.InputError):
                    store.save_chat_setting("chat_view",{**old,"background":invalid},cp.view)
