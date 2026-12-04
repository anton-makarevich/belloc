"""Рухавік liquid на выдуманай «гульні»: localizations (табліцы en, ru, схаваная
portuguese, службовы файл) і common (project.configbin, шрыфты) → extract → наш
пераклад → apply (у папку і ў гульню) → паўтор → Steam абнавіў файлы → restore.

    python -X utf8 -m unittest discover -s tests
"""
import io
import json
import os
import shutil
import struct
import sys
import tempfile
import unittest
from contextlib import redirect_stdout

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "core"))

from belloc import config, tables  # noqa: E402
from belloc.engines import base, liquid  # noqa: E402
from belloc.engines.liquid import archive, binfont, common, langpack, projectcfg  # noqa: E402

NAME_KEY = "UI/Menu/Settings/LanguageNames/Portuguese"
SEC = {"pack": "localizations", "common": "common",
       "langs": {"en": "english", "ru": "russian"},
       "slot": {"lang": "Portuguese", "native": "Беларуская", "name_key": NAME_KEY, "fonts_like": "Russian"},
       "fonts": ["fonts/cyr.ttf.binfont", "fonts/hasi.ttf.binfont", "fonts/missing.ttf.binfont"],
       "skip": "^\\[NOT USED", "skip_keys": "^TEST_"}

EN_ROWS = [(b"UI/Menu/Start", "Start"), (NAME_KEY.encode(), "Portuguese"),
           (b"Buildings/Tent/Name", "Tent"), (b"Generated/DilemmasConfig/Dilemmas/X/Choices/Won\x92t/Text", "No"),
           (b"Blueprints/Old", "[NOT USED] Old"), (b"TEST_LONG", "long"), (b"UI/Menu/Empty", ""),
           (b"UI/Menu/OnlyEn", "New thing")]
RU_ROWS = [(b"UI/Menu/Start", "Начать"), (NAME_KEY.encode(), "Португальский"),
           (b"Buildings/Tent/Name", "Палатка"), (b"Generated/DilemmasConfig/Dilemmas/X/Choices/Won\x92t/Text", "Нет"),
           (b"Blueprints/Old", "[NOT USED] Old"), (b"TEST_LONG", "long"), (b"UI/Menu/Empty", "")]
PT_ROWS = [(b"UI/Menu/Start", "Iniciar")]        # схаваная мова: табліца няпоўная

TAIL_A, TAIL_B = bytes(range(32)), bytes(range(32, 64))


def lang_file(name):
    return archive.name_id(name + ".lang")


def cfg_bytes(langs, rules):
    s = lambda t: b"\x01" + t.encode() + b"\0"  # noqa: E731
    return (b"\x01\0\0\0" + s("Main") + struct.pack("<I", len(langs)) + b"".join(map(s, langs))
            + struct.pack("<I", 1) + s("Default") + struct.pack("<I", len(rules))
            + b"".join(s(a) + s(b) + s(c) + t for a, b, c, t in rules) + s("Default") + b"\x01\0")


CONFIG = cfg_bytes(["English", "Russian", "Polish"],
                   [("Russian", "josefin.ttf", "NotoSans.otf", TAIL_A),
                    ("Russian", "playfair.ttf", "playfair.ttf", TAIL_B),
                    ("Portuguese", "playfair.ttf", "playfair.ttf", TAIL_A),
                    ("Polish", "josefin.ttf", "josefin.ttf", TAIL_B)])


def font_bytes(cps):
    recs = b"".join(struct.pack("<7I", cp, cp + 1, cp + 2, cp + 3, 7, 8, 9) + struct.pack("<HH", cp, 0)
                    for cp in sorted(cps))
    return b"ATLAS" * 50 + struct.pack("<I", len(cps)) + recs + b"T" * 12


CYR = font_bytes([0x20, 0x49, 0x69, 0x16C, 0x16D, 0x416, 0x436])
HAS_I = font_bytes([0x49, 0x69, 0x406, 0x456, 0x416])          # І ужо ёсць, Ŭ няма


def write_archive(d, pack, files):
    """files — [(id, байты)]: усе сціснутыя, па чарзе ў .dat."""
    idx, dat = bytearray(b"\x00\x02\x01" + struct.pack("<II", len(files), 0)), bytearray()
    for fid, data in sorted(files):
        blob = archive.pack(data)
        idx += struct.pack("<IQQQB", fid, len(blob), len(data), len(dat), 1)
        dat += blob
    for ext, b in (("idx", idx), ("dat", dat)):
        with open(os.path.join(d, f"{pack}.{ext}"), "wb") as f:
            f.write(b)


def read(d, pack, fid):
    return archive.read_file(os.path.join(d, pack + ".idx"), os.path.join(d, pack + ".dat"), fid)


def table(d, lang):
    return dict(langpack.parse(read(d, "localizations", lang_file(lang))))


class LiquidTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.game_dir = os.path.join(self.tmp, "game")
        os.makedirs(self.game_dir)
        self.write_game()
        game = os.path.join(self.tmp, "games", "demo")
        os.makedirs(game)
        with open(os.path.join(game, "game.json"), "w", encoding="utf-8") as f:
            json.dump({"name": "Demo", "engine": "liquid", "hint_lang": "ru", "liquid": SEC}, f)
        os.environ["BELLOC_LOCAL"] = os.path.join(self.tmp, "local")
        os.makedirs(os.path.join(self.tmp, "local", "demo"))
        with open(os.path.join(self.tmp, "local", "demo", "local.json"), "w") as f:
            json.dump({"game_dir": self.game_dir}, f)
        self.loc = config.load(game)
        with redirect_stdout(io.StringIO()):
            liquid.extract(self.loc)
            tables.sync(self.loc)

    def write_game(self):
        write_archive(self.game_dir, "localizations",
                      [(archive.name_id("fonts.config"), b"fonts"), (lang_file("english"), langpack.build(EN_ROWS)),
                       (lang_file("russian"), langpack.build(RU_ROWS)),
                       (lang_file("portuguese"), langpack.build(PT_ROWS))])
        write_archive(self.game_dir, "common",
                      [(archive.name_id("project.configbin"), CONFIG),
                       (archive.name_id("fonts/cyr.ttf.binfont"), CYR),
                       (archive.name_id("fonts/hasi.ttf.binfont"), HAS_I)])

    def tearDown(self):
        os.environ.pop("BELLOC_LOCAL", None)
        shutil.rmtree(self.tmp)

    def translate(self):
        res = tables.load_all(self.loc)
        for t, rows in res.items():
            for r in rows:
                r["bel"] = {"Start": "Пачаць", "No": "Не", "New thing": "Новае"}.get(r["en"], r["bel"])
            tables.save(self.loc, t, rows)

    def sizes(self):
        return {p: os.path.getsize(os.path.join(self.game_dir, p + ".dat")) for p in ("localizations", "common")}

    def test_name_id(self):
        # id з архіваў Frostpunk
        self.assertEqual(archive.name_id("english.lang"), 0x781880B4)
        self.assertEqual(archive.name_id("portuguese.lang"), 0x96C4B5A6)
        self.assertEqual(archive.name_id("project.configbin"), 0xDD232BE3)
        self.assertEqual(archive.name_id("fonts.config"), 0x63D607E3)

    def test_langpack_roundtrip(self):
        data = langpack.build(RU_ROWS)
        self.assertEqual(langpack.parse(data), RU_ROWS)
        self.assertEqual(struct.unpack_from("<I", data)[0], len(data) - 4)

    def test_binfont_aliases(self):
        pos, tail, added = binfont.add_aliases(CYR)
        self.assertEqual(sorted(added), [0x406, 0x40E, 0x456, 0x45E])
        new = CYR[:pos] + tail
        _, cps = binfont.glyph_table(new)
        self.assertEqual(cps, sorted(cps))
        self.assertTrue({0x406, 0x456, 0x40E, 0x45E} <= set(cps))
        rec = lambda b, cp: b[pos + 4 + 32 * cps.index(cp):][:28]  # noqa: E731
        self.assertEqual(rec(new, 0x406), rec(new, 0x49))            # І малюецца як I
        self.assertEqual(rec(new, 0x45E), rec(new, 0x16D))           # ў — як ŭ
        self.assertEqual(new[-12:], b"T" * 12)
        _, _, added = binfont.add_aliases(HAS_I)
        self.assertEqual(added, [])                                  # І ёсць, узору для Ў няма

    def test_projectcfg(self):
        data, listed, n = projectcfg.add_language(CONFIG, "Portuguese", "Russian")
        c = projectcfg.parse(data)
        self.assertTrue(listed)
        self.assertEqual(c.langs, ["English", "Russian", "Polish", "Portuguese"])
        self.assertEqual(n, 1)                                       # playfair у Portuguese ужо ёсць
        self.assertIn(("Portuguese", "josefin.ttf", "NotoSans.otf", TAIL_A), c.rules)
        self.assertTrue(data.endswith(b"\x01Default\0\x01\0"))
        again, listed, n = projectcfg.add_language(data, "Portuguese", "Russian")
        self.assertEqual((again, listed, n), (data, False, 0))

    def test_extract_hides_keys(self):
        repo = tables.load_repo(self.loc)
        self.assertEqual(sorted(repo), ["buildings", "generated/dilemmas", "ui/menu"])
        keys = [r["key"] for rows in repo.values() for r in rows]
        self.assertTrue(all(len(k) == 16 and int(k, 16) >= 0 for k in keys))   # толькі хэшы
        self.assertEqual(len(keys), 5)              # без пустых, [NOT USED] і TEST_
        with open(os.path.join(self.loc.source, "context.json"), encoding="utf-8") as f:
            ctx = json.load(f)
        self.assertIn("Generated/DilemmasConfig/Dilemmas/X/Choices/Won’t/Text", ctx["generated/dilemmas"].values())

    def test_apply_out(self):
        self.translate()
        out = os.path.join(self.tmp, "out")
        with redirect_stdout(io.StringIO()):
            base.patch(self.loc, liquid, out)
        pt = table(out, "portuguese")
        self.assertEqual(pt[b"UI/Menu/Start"], "Пачаць")
        self.assertEqual(pt[b"Generated/DilemmasConfig/Dilemmas/X/Choices/Won\x92t/Text"], "Не")
        self.assertEqual(pt[b"UI/Menu/OnlyEn"], "Новае")
        self.assertEqual(pt[b"Buildings/Tent/Name"], "Tent")           # не перакладзена — арыгінал
        self.assertEqual(pt[NAME_KEY.encode()], "Беларуская")
        self.assertEqual(len(pt), len(EN_ROWS))
        ru, en = table(out, "russian"), table(out, "english")
        self.assertEqual(ru[NAME_KEY.encode()], "Беларуская")         # назва ў спісе моў — на ўсіх
        self.assertEqual(en[NAME_KEY.encode()], "Беларуская")
        self.assertEqual(ru[b"UI/Menu/Start"], "Начать")               # руская не мяняецца
        self.assertEqual(en[b"UI/Menu/Start"], "Start")
        self.assertEqual(read(out, "localizations", archive.name_id("fonts.config")), b"fonts")
        cfg = projectcfg.parse(read(out, "common", archive.name_id("project.configbin")))
        self.assertIn("Portuguese", cfg.langs)
        _, cps = binfont.glyph_table(read(out, "common", archive.name_id("fonts/cyr.ttf.binfont")))
        self.assertIn(0x45E, cps)
        # гульня не змянілася
        self.assertEqual(table(self.game_dir, "portuguese")[b"UI/Menu/Start"], "Iniciar")
        self.assertEqual(sorted(os.listdir(self.game_dir)),
                         ["common.dat", "common.idx", "localizations.dat", "localizations.idx"])

    def test_patch_twice_steam_and_restore(self):
        self.translate()
        p = base.build_payload(self.loc, liquid)
        orig = self.sizes()
        with redirect_stdout(io.StringIO()):
            liquid.apply(self.game_dir, p)
            first = self.sizes()
            self.assertTrue(all(first[k] > orig[k] for k in orig))
            self.assertFalse(os.path.exists(os.path.join(self.game_dir, "common.dat.orig")))   # без копіі
            liquid.apply(self.game_dir, p)                     # паўтор — ад арыгінала, не расце
            self.assertEqual(self.sizes(), first)
            self.assertTrue(liquid.installed(self.game_dir, p))
            self.assertEqual(table(self.game_dir, "portuguese")[b"UI/Menu/Start"], "Пачаць")

            self.write_game()                                  # Steam вярнуў файлы гульні
            self.assertFalse(liquid.installed(self.game_dir, p))
            liquid.apply(self.game_dir, p)                     # аснова — новыя файлы
            self.assertEqual(self.sizes(), first)
            self.assertTrue(liquid.installed(self.game_dir, p))
            liquid.restore(self.game_dir, p)
        self.assertEqual(self.sizes(), orig)
        self.assertEqual(table(self.game_dir, "portuguese")[b"UI/Menu/Start"], "Iniciar")
        self.assertEqual(projectcfg.parse(read(self.game_dir, "common", archive.name_id("project.configbin"))).langs,
                         ["English", "Russian", "Polish"])
        self.assertFalse(liquid.installed(self.game_dir, p))
        self.assertEqual(sorted(os.listdir(self.game_dir)),
                         ["common.dat", "common.idx", "localizations.dat", "localizations.idx"])

    def test_table_of(self):
        self.assertEqual(common.table_of("Generated/Templates/GameEntities/X"), "generated/templates")
        self.assertEqual(common.table_of("Oneliners/MorningOneliners/1"), "oneliners/morningoneliners")
        self.assertEqual(common.table_of("Technologies/Sawmill/Name"), "technologies")
        self.assertEqual(common.table_of("CREDITS"), "credits")

    def test_payload_has_no_paths(self):
        p = base.build_payload(self.loc, liquid)
        self.assertEqual(liquid.check_path(p), "localizations.idx")
        self.assertNotIn(self.tmp, json.dumps(p))


if __name__ == "__main__":
    unittest.main()
