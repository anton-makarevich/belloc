"""Акно лаўнчара (PySide6) без экрана: сетка з каталога, панэль гульні, усталёўка і выдаленне.

    python -X utf8 -m unittest discover -s tests
"""
import io
import os
import sys
import time
import unittest
from contextlib import redirect_stdout

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
HERE = os.path.dirname(__file__)
sys.path.insert(0, os.path.join(HERE, "..", "launcher"))

try:
    from PySide6.QtWidgets import QApplication, QMessageBox
except ImportError:                      # PySide6 — толькі для лаўнчара (extra "launcher")
    QApplication = None

from belloc.install import state  # noqa: E402
from belloc import catalog, release, steam  # noqa: E402
from belloc.engines import paradox  # noqa: E402
from test_launcher import Fixture, write_catalog_file  # noqa: E402


def wait(cond, timeout=30):
    end = time.time() + timeout
    while time.time() < end:
        QApplication.processEvents()
        if cond():
            return True
        time.sleep(0.02)
    return False


@unittest.skipIf(QApplication is None, "няма PySide6")
class AppTest(Fixture):
    def setUp(self):
        super().setUp()
        steam.cover = lambda appid: None        # вокладкі — з кэша Steam; у тэсце Steam не чытаем
        import app
        self.app = app
        self.qapp = QApplication.instance() or QApplication([])
        self.answers = []
        self.opened = []
        QMessageBox.question = staticmethod(lambda *a, **k: self.answers.append(a[2]) or QMessageBox.Yes)
        QMessageBox.information = staticmethod(lambda *a, **k: self.answers.append(a[2]))
        QMessageBox.critical = QMessageBox.warning = staticmethod(lambda *a, **k: self.answers.append(a[2]))
        app.QDesktopServices.openUrl = staticmethod(lambda u: self.opened.append(u.toString()))
        self.w = self.window(self.apps)
        self.assertTrue(wait(lambda: self.w.tiles))

    def tearDown(self):
        self.w.close()
        super().tearDown()

    def window(self, apps):
        w = self.app.Window(self.cat, apps)
        w.resize(1000, 700)
        w.load()
        self.assertTrue(wait(lambda: w.refresh_btn.isEnabled() and hasattr(w, "cat")))
        return w

    def idle(self, w=None):
        w = w or self.w
        return wait(lambda: not w.busy)

    def test_install_and_remove(self):
        w, p = self.w, self.w.panel
        self.assertEqual(w.selected, "demo")                        # адзіная гульня выбрана адразу
        self.assertEqual(p.primary.text(), "Усталяваць")
        self.assertFalse(p.remove.isVisibleTo(p))
        self.assertEqual(w.tiles[0].pill.text(), "Можна паставіць")
        with redirect_stdout(io.StringIO()):
            p.primary.click()
            self.assertTrue(self.idle())
        self.assertEqual(state.read(self.gamedir)["version"], "1.0")
        self.assertEqual(w.tiles[0].pill.text(), "Усталявана · 1.0")
        self.assertEqual(p.primary.text(), "Запусціць гульню")      # усё стаіць — можна гуляць
        self.assertTrue(p.remove.isVisibleTo(p))
        self.assertIn("Беларуская", p.hint.text())
        self.assertIn("Беларуская", w.status.text())
        p.primary.click()
        self.assertEqual(self.opened, ["steam://rungameid/7"])
        with redirect_stdout(io.StringIO()):
            p.remove.click()
            self.assertTrue(self.idle())
        self.assertIsNone(state.read(self.gamedir))
        self.assertEqual(p.primary.text(), "Усталяваць")
        self.assertEqual(w.tiles[0].pill.text(), "Можна паставіць")

    def test_panel_fields(self):
        p = self.w.panel
        self.assertEqual(p.name.text(), "Demo")
        box, value = p.fields["credits"]
        self.assertTrue(box.isVisibleTo(p))
        self.assertEqual(value.text(), "Нейрапераклад.")
        self.assertFalse(p.fields["changes"][0].isVisibleTo(p))   # «што новага» — толькі для абнаўлення
        self.assertFalse(p.folder.isVisibleTo(p))                  # гульня знойдзена — папка не патрэбна

    def test_filters_and_search(self):
        w = self.w
        self.assertEqual([c.text() for c in w.chips], ["Усе  1", "На камп'ютары  1", "Абнаўленні"])
        w.chips[2].click()                                          # абнаўленняў няма
        self.assertFalse(w.tiles[0].isVisibleTo(w))
        self.assertEqual(w.message.text(), "Нічога не знойдзена")
        w.chips[1].click()
        self.assertTrue(w.tiles[0].isVisibleTo(w))
        w.search.setText("няма такой")
        self.assertFalse(w.tiles[0].isVisibleTo(w))
        w.search.setText("dem")
        self.assertTrue(w.tiles[0].isVisibleTo(w))

    def test_update_all(self):
        w, p = self.w, self.w.panel
        with redirect_stdout(io.StringIO()):
            p.primary.click()
            self.assertTrue(self.idle())
        # новая версія ў каталогу — з уласным пакетам 1.1
        self.loc.raw["release"] = {**self.loc.raw["release"], "version": "1.1", "changes": "выпраўленні"}
        pl = release.release_payload(self.loc, paradox)
        pkg = os.path.join(self.tmp, "demo-1.1.zip")
        catalog.build_package(pl, pkg)
        self.write_catalog(catalog.entry(self.loc, pl, pkg, pkg))
        w.load()
        self.assertTrue(wait(lambda: p.primary.text() == "Абнавіць да 1.1"))
        self.assertEqual(p.fields["changes"][1].text(), "выпраўленні")
        self.assertIn("у вас 1.0", p.fields["version"][1].text())
        self.assertEqual(w.tiles[0].pill.text(), "Абнаўленне 1.1")
        self.assertEqual(w.chips[2].text(), "Абнаўленні  1")
        self.assertTrue(w.update_bar.isVisibleTo(w))
        n = len(self.answers)
        with redirect_stdout(io.StringIO()):
            w.update_all_btn.click()
            self.assertTrue(self.idle())
        self.assertEqual(len(self.answers), n)                      # абнаўленне — без пытанняў
        self.assertEqual(state.read(self.gamedir)["version"], "1.1")
        self.assertFalse(w.update_bar.isVisibleTo(w))
        self.assertEqual(w.tiles[0].pill.text(), "Усталявана · 1.1")

    def test_no_games_and_manual_folder(self):
        from PySide6.QtWidgets import QFileDialog
        w = self.window({})                                         # у Steam гульні няма
        p = w.panel
        self.assertEqual([t.gid for t in w.tiles], ["demo"])       # каталог бачны ўсё роўна
        self.assertEqual(w.tiles[0].pill.text(), "Няма на камп'ютары")
        self.assertTrue(p.store.isVisibleTo(p))
        self.assertFalse(p.primary.isVisibleTo(p))
        self.assertTrue(p.folder.isVisibleTo(p))
        self.assertTrue(w.info.isVisibleTo(w))
        # гулец паказвае папку — гульня становіцца «на камп'ютары» і застаецца пасля перазапуску
        QFileDialog.getExistingDirectory = staticmethod(lambda *a, **k: self.gamedir)
        w.pick_folder()
        self.assertTrue(wait(lambda: w.items and w.items[0]["row"] is not None))
        self.assertEqual(w.items[0]["row"]["dir"], self.gamedir)
        self.assertEqual(p.primary.text(), "Усталяваць")
        w2 = self.window({})
        self.assertIsNotNone(w2.items[0]["row"])
        w.close()
        w2.close()

    def test_empty_catalog(self):
        write_catalog_file(self.cat, {"schema": 1, "games": {}})
        w = self.window({})
        self.assertEqual(w.message.text(), "Каталог перакладаў пакуль пусты")
        self.assertEqual(w.tiles, [])
        self.assertFalse(w.panel.widget().isVisibleTo(w))
        w.close()

    def test_new_launcher_banner(self):
        w = self.w
        self.assertFalse(w.launcher_bar.isVisibleTo(w))
        page = "https://github.com/stopthatnoise/belloc/releases/tag/launcher-v9.9"
        write_catalog_file(self.cat, {"schema": 1, "launcher": {"version": "9.9", "page": page},
                                      "games": {"demo": self.entry()}})
        w.load()
        self.assertTrue(wait(lambda: w.launcher_bar.isVisibleTo(w)))
        self.assertIn("Ёсць новы лаўнчар 9.9", w.launcher_label.text())
        w.launcher_btn.click()
        self.assertEqual(self.opened, [page])


if __name__ == "__main__":
    unittest.main()
