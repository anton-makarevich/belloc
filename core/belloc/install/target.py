"""Файл гульні, які мы перапісваем: <файл>.orig і <файл>.bel побач.

  .orig — арыгінал; ЗАЎСЁДЫ бярэцца за аснову, таму ўсталёўку можна паўтараць
          колькі заўгодна, а restore вяртае ўсё як было;
  .bel  — SHA-256 таго, што мы запісалі. Калі файл у гульні ўжо іншы (Steam абнавіў
          гульню або праверыў цэласнасць), .orig састарэў: за аснову бярэцца бягучы
          файл, інакш патч адкаціў бы абнаўленне.

Рэжым праверкі (`out`): аснова чытаецца без пабочных эфектаў (source), вынік
пішацца ў іншае месца, гульня не чапаецца.

AppendTarget — для вялікіх архіваў, у якія мы толькі дапісваем: без .orig, з памерам
арыгінала ў .bel.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil


def sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


class Target:
    def __init__(self, path: str):
        self.path, self.orig, self.mark = path, path + ".orig", path + ".bel"

    def ours(self) -> bool:
        """Ці ляжыць у гульні менавіта наш вынік."""
        if not (os.path.exists(self.mark) and os.path.exists(self.path)):
            return False
        with open(self.mark) as f:
            return f.read().strip() == sha256(self.path)

    def replaced(self) -> bool:
        """Steam падмяніў наш файл (абнаўленне, праверка цэласнасці): .orig састарэў."""
        return os.path.exists(self.mark) and not self.ours()

    def installed(self) -> bool:
        return os.path.exists(self.orig) and not self.replaced()

    def source(self) -> str:
        """Арыгінал для чытання, нічога не мяняючы: .orig, калі ён сапраўдны, інакш файл гульні."""
        return self.orig if self.installed() else self.path

    def base(self) -> str:
        """Арыгінал для патча ў гульні: сапраўдны .orig або свежая копія бягучага файла."""
        if self.installed():
            return self.orig
        if os.path.exists(self.orig):
            os.remove(self.orig)
            print("файл абноўлены Steam — стары .orig адкінуты:", os.path.basename(self.path))
        shutil.copyfile(self.path, self.orig)
        return self.orig

    def written(self):
        with open(self.mark, "w") as f:
            f.write(sha256(self.path))

    def restore(self) -> str:
        if self.installed():
            shutil.copyfile(self.orig, self.path)
            state = "вернуты арыгінал"
        elif os.path.exists(self.orig):
            state = "у гульні ўжо арыгінал (Steam абнавіў файл)"
        else:
            state = "пераклад не ўсталяваны"
        for p in (self.orig, self.mark):
            if os.path.exists(p):
                os.remove(p)
        return state


class AppendTarget:
    """Вялікі файл, у які мы толькі дапісваем у канец (архіў гульні на сотні МБ): поўнай
    копіі .orig няма. У .bel — JSON: `size` (памер арыгінала), `end` (памер з нашым
    хвастом), `tail` (SHA-256 апошніх ≤ 1 МБ хваста). Паўторная ўсталёўка і restore
    абразаюць файл да `size`. Калі памер або хвост не тыя — Steam падмяніў файл, і
    бягучы файл і ёсць арыгінал."""

    TAIL = 1 << 20

    def __init__(self, path: str):
        self.path, self.mark = path, path + ".bel"

    def _mark(self) -> dict | None:
        if not os.path.exists(self.mark):
            return None
        try:
            with open(self.mark, encoding="utf-8") as f:
                m = json.load(f)
            return m if {"size", "end", "tail"} <= set(m) else {}
        except (ValueError, OSError):
            return {}

    def _tail(self, size: int, end: int) -> str:
        start = max(size, end - self.TAIL)
        with open(self.path, "rb") as f:
            f.seek(start)
            return hashlib.sha256(f.read(end - start)).hexdigest()

    def ours(self) -> bool:
        m = self._mark()
        if not m or not os.path.exists(self.path) or os.path.getsize(self.path) != m["end"]:
            return False
        return self._tail(m["size"], m["end"]) == m["tail"]

    def replaced(self) -> bool:
        return os.path.exists(self.mark) and not self.ours()

    def installed(self) -> bool:
        return self.ours()

    def source(self) -> str:
        """Чытаць можна з самога файла: арыгінальныя байты на месцы, наш хвост — пасля іх."""
        return self.path

    def size(self) -> int:
        """Памер арыгінала."""
        return self._mark()["size"] if self.ours() else os.path.getsize(self.path)

    def base(self) -> int:
        """Вярнуць файлу арыгінальны памер перад новай усталёўкай; вынік — гэты памер."""
        if self.ours():
            size = self._mark()["size"]
            with open(self.path, "r+b") as f:
                f.truncate(size)
        elif os.path.exists(self.mark):
            print("файл абноўлены Steam — старая метка адкінута:", os.path.basename(self.path))
        if os.path.exists(self.mark):
            os.remove(self.mark)
        return os.path.getsize(self.path)

    def written(self, size: int):
        end = os.path.getsize(self.path)
        with open(self.mark, "w", encoding="utf-8", newline="\n") as f:
            json.dump({"size": size, "end": end, "tail": self._tail(size, end)}, f)

    def restore(self) -> str:
        if self.ours():
            with open(self.path, "r+b") as f:
                f.truncate(self._mark()["size"])
            state = "наш хвост абрэзаны"
        elif os.path.exists(self.mark):
            state = "у гульні ўжо арыгінал (Steam абнавіў файл)"
        else:
            state = "пераклад не ўсталяваны"
        if os.path.exists(self.mark):
            os.remove(self.mark)
        return state


def append_to(target: AppendTarget, out_dir: str | None, blobs: list[bytes],
              name: str | None = None) -> tuple[str, list[int]]:
    """Дапісаць blobs у канец арыгінала: у гульні (з .bel) або, з out_dir, у копію ў
    іншай папцы. Вынік — шлях і зрух кожнага blob."""
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)
        dst = os.path.join(out_dir, name or os.path.basename(target.path))
        size = left = target.size()
        with open(target.source(), "rb") as src, open(dst, "wb") as f:
            while left:
                chunk = src.read(min(left, 1 << 24))
                if not chunk:
                    raise SystemExit(f"{target.path}: файл карацейшы за {size} байт")
                f.write(chunk)
                left -= len(chunk)
    else:
        dst, size = target.path, target.base()
    offsets, pos = [], size
    with open(dst, "ab") as f:
        for blob in blobs:
            offsets.append(pos)
            f.write(blob)
            pos += len(blob)
    if not out_dir:
        target.written(size)
    return dst, offsets


def write_to(target: Target, out_dir: str | None, write, name: str | None = None) -> str:
    """Запісаць файл: у гульню (з .orig і .bel) або, з out_dir, у іншую папку.

    write(base, dst) — чытае арыгінал base і піша вынік у dst.
    """
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)
        dst = os.path.join(out_dir, name or os.path.basename(target.path))
        write(target.source(), dst)
        return dst
    write(target.base(), target.path)
    target.written()
    return target.path
