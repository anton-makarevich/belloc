"""payload, apply, restore, installed: наш пераклад → асобная мова ў гульні (або --out).

Беларуская займае схаваную мову гульні (slot): яе табліца ў localizations ←
поўная табліца з нашым перакладам; мова — у спіс меню і правілы шрыфтоў у
project.configbin; у шрыфты з кірыліцай — гліфы І і Ў (binfont.py). Астатнія мовы
не мяняюцца, апроч аднаго радка — назвы нашай мовы ў спісе моў.
"""
from __future__ import annotations

import os

from ...config import Loc
from ...install.target import append_to, write_to
from . import archive, binfont, langpack, projectcfg
from .common import files, has_file, key_hash, lang_id, other_langs, read_file, read_lang, sec

CONFIG = "project.configbin"


def build_slot(source: list[tuple[bytes, str]], bel: dict[str, str],
               name_key: str, native: str) -> tuple[list[tuple[bytes, str]], int]:
    """Табліца нашай мовы: усе ключы арыгінала; тэкст — наш пераклад па хэшы ключа,
    дзе яго няма — арыгінал. name_key — назва мовы ў меню: native."""
    out, n = [], 0
    for key, text in source:
        if langpack.key_text(key) == name_key:
            text = native
        elif bel.get(key_hash(key)):
            text = bel[key_hash(key)]
            n += 1
        out.append((key, text))
    return out, n


def update_archive(game_dir: str, pack: str, new: dict[int, tuple[bytes, int]], out: str | None) -> list[str]:
    """new — {id файла: (сціснутыя байты, памер распакаванага)}: байты — у канец .dat,
    у .idx — новыя запісы гэтых файлаў."""
    idx_t, dat_t = files(game_dir, pack)
    ids = list(new)
    dat, offsets = append_to(dat_t, out, [new[i][0] for i in ids])

    def write_idx(base: str, dst: str):
        with open(base, "rb") as f:
            idx = f.read()
        for i, off in zip(ids, offsets):
            idx = archive.replace_entry(idx, i, len(new[i][0]), new[i][1], off)
        with open(dst, "wb") as f:
            f.write(idx)

    return [write_to(idx_t, out, write_idx), dat]


def localizations(game_dir: str, s: dict, payload: dict, log) -> dict[int, tuple[bytes, int]]:
    slot, pack = s["slot"], s["pack"]
    src = read_lang(game_dir, pack, s["source"])
    bel = {k: v for rows in payload["strings"].values() for k, v in rows.items() if v}
    items, n = build_slot(src, bel, slot["name_key"], slot["native"])
    data = langpack.build(items)
    new = {lang_id(slot["lang"]): (archive.pack(data), len(data))}
    # назва мовы ў меню бярэцца з табліцы бягучай мовы інтэрфейсу — ва ўсіх табліцах
    for f_id, rows in other_langs(game_dir, pack, lang_id(slot["lang"])).items():
        if any(langpack.key_text(k) == slot["name_key"] for k, _ in rows):
            data = langpack.build([(k, slot["native"] if langpack.key_text(k) == slot["name_key"] else t)
                                   for k, t in rows])
            new[f_id] = (archive.pack(data), len(data))
    log(f"  {pack}: радкоў перакладу {n} з {len(items)}; назва мовы — у {len(new)} табліцах")
    return new


def common(game_dir: str, s: dict, log) -> dict[int, tuple[bytes, int]]:
    slot, pack = s["slot"], s["common"]
    new = {}
    cfg_id = archive.name_id(CONFIG)
    data, listed, rules = projectcfg.add_language(read_file(game_dir, pack, cfg_id),
                                                  slot["lang"], slot["fonts_like"])
    new[cfg_id] = (archive.pack(data), len(data))
    log(f"  {CONFIG}: {slot['lang']} " + ("дададзена ў спіс моў" if listed else "ужо ў спісе моў")
        + f", правілаў шрыфтоў: {rules}")
    fixed = []
    for font in s.get("fonts", []):
        f_id = archive.name_id(font)
        if not has_file(game_dir, pack, f_id):
            log(f"  увага: шрыфта {font} няма ў {pack} — прапушчаны")
            continue
        data = read_file(game_dir, pack, f_id)
        pos, tail, added = binfont.add_aliases(data)
        if added:
            new[f_id] = (archive.pack(memoryview(data)[:pos], tail), pos + len(tail))
            fixed.append(font.rsplit("/", 1)[-1].split(".")[0])
        del data
    log(f"  шрыфты з І і Ў: {', '.join(fixed) or '—'}")
    return new


def apply(game_dir: str, payload: dict, out: str | None = None, log=print) -> dict:
    s = payload["liquid"]
    log("Чытаю тэкст гульні…")
    loc_new = localizations(game_dir, s, payload, log)
    log("Шрыфты і налады мовы…")
    com_new = common(game_dir, s, log)
    written = update_archive(game_dir, s["pack"], loc_new, out) + update_archive(game_dir, s["common"], com_new, out)
    log("\n".join(f"→ {p}" for p in written))
    return {"written": [os.path.basename(p) for p in written]}


def payload(loc: Loc) -> dict:
    s = sec(loc)
    slot = s["slot"]
    return {"liquid": {"pack": s.get("pack", "localizations"), "common": s.get("common", "common"),
                       "source": s["langs"][loc.source_lang],
                       "slot": {k: slot[k] for k in ("lang", "native", "name_key", "fonts_like")},
                       "fonts": list(s.get("fonts", []))},
            "source_lang": loc.source_lang}


def check_path(payload: dict) -> str:
    """Файл, па якім пазнаецца каталог гульні (у корані Frostpunk падпапак няма)."""
    return payload["liquid"].get("pack", "localizations") + ".idx"


def _targets(game_dir: str, payload: dict):
    s = payload["liquid"]
    return [t for pack in (s["pack"], s["common"]) for t in files(game_dir, pack)]


def restore(game_dir: str, payload: dict, log=print):
    did = False
    for t in _targets(game_dir, payload):
        if os.path.exists(t.mark) or os.path.exists(t.path + ".orig"):
            log(f"  {os.path.basename(t.path)}: {t.restore()}")
            did = True
    if not did:
        log("  пераклад не ўсталяваны")


def installed(game_dir: str, payload: dict) -> bool:
    return all(t.installed() and t.ours() for t in _targets(game_dir, payload))
