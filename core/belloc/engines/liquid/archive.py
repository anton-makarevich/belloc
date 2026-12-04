"""Архіў Liquid Engine (11 bit studios): пара <імя>.idx + <імя>.dat.

.idx — загаловак 11 байт: `00 02 01`, u32 колькасць запісаў, u32 0; далей запісы па
29 байт (little-endian):

  u32 id         — ідэнтыфікатар файла: name_id(імя) (імёнаў у архіве няма)
  u64 packed     — колькі байт файл займае ў .dat
  u64 size       — памер распакаванага
  u64 offset     — дзе ён у .dat
  u8  flag       — 1: gzip, 0: як ёсць

Сціснуты файл — адзін gzip-член без канцавога блока і без CRC: загаловак, deflate,
`Z_SYNC_FLUSH` (00 00 ff ff). zlib чытае яго як ёсць (eof не наступае).

Імёны файлаў (`english.lang`, `project.configbin`, `fonts/<шрыфт>.ttf.binfont`) — з
малых літар, праз «/»; id — MurmurHash2 імені з зернем = даўжыня імені.

Каб замяніць файл, новыя байты дапісваюцца ў канец .dat, а ў .idx мяняецца толькі
яго запіс: астатняе застаецца байт у байт.
"""
from __future__ import annotations

import struct
import zlib
from dataclasses import dataclass

HEAD = b"\x00\x02\x01"
HEAD_SIZE = 11
ENTRY = struct.Struct("<IQQQB")


@dataclass
class Entry:
    id: int
    packed: int
    size: int
    offset: int
    flag: int
    pos: int                      # дзе запіс у .idx


_M = 0x5BD1E995


def name_id(file_name: str) -> int:
    """id файла ў архіве: MurmurHash2 (32 біты) байтаў імені, зерне — іх колькасць."""
    data = file_name.encode("ascii")
    n = len(data)
    h, i = n, 0
    while n - i >= 4:
        k, = struct.unpack_from("<I", data, i)
        k = (k * _M) & 0xFFFFFFFF
        k ^= k >> 24
        k = (k * _M) & 0xFFFFFFFF
        h = ((h * _M) & 0xFFFFFFFF) ^ k
        i += 4
    rest = data[i:]
    if len(rest) == 3:
        h ^= rest[2] << 16
    if len(rest) >= 2:
        h ^= rest[1] << 8
    if rest:
        h ^= rest[0]
        h = (h * _M) & 0xFFFFFFFF
    h ^= h >> 13
    h = (h * _M) & 0xFFFFFFFF
    return h ^ (h >> 15)


def read_index(data: bytes) -> list[Entry]:
    if data[:3] != HEAD:
        raise SystemExit(f"не .idx Liquid Engine: {data[:4].hex()}")
    n, = struct.unpack_from("<I", data, 3)
    if len(data) < HEAD_SIZE + n * ENTRY.size:
        raise SystemExit(".idx карацейшы, чым кажа загаловак")
    out = []
    for i in range(n):
        pos = HEAD_SIZE + i * ENTRY.size
        out.append(Entry(*ENTRY.unpack_from(data, pos), pos))
    return out


def find(entries: list[Entry], fid: int) -> Entry:
    for e in entries:
        if e.id == fid:
            return e
    raise SystemExit(f"у архіве няма файла {fid:08x}")


def unpack(raw: bytes, flag: int) -> bytes:
    if not flag:
        return raw
    out = []
    while raw:
        d = zlib.decompressobj(31)
        out.append(d.decompress(raw))
        out.append(d.flush())
        raw = d.unused_data if d.eof else b""
    return b"".join(out)


def pack(*chunks: bytes) -> bytes:
    """Як у гульні: gzip-загаловак (XFL = 0, OS = 0), deflate узроўню 6 (як у гульні:
    памер супадае байт у байт), sync flush, без канца і CRC. chunks — кавалкі аднаго
    файла: так вялікі файл не трэба склейваць у памяці."""
    c = zlib.compressobj(6, zlib.DEFLATED, 31)
    out = bytearray()
    for chunk in chunks:
        out += c.compress(chunk)
    out += c.flush(zlib.Z_SYNC_FLUSH)
    out[8] = out[9] = 0
    return bytes(out)


def read_file(idx_path: str, dat_path: str, fid: int) -> bytes:
    with open(idx_path, "rb") as f:
        e = find(read_index(f.read()), fid)
    return read_entry(dat_path, e)


def has(idx_path: str, fid: int) -> bool:
    with open(idx_path, "rb") as f:
        return any(e.id == fid for e in read_index(f.read()))


def read_entry(dat_path: str, e: Entry) -> bytes:
    fid = e.id
    with open(dat_path, "rb") as f:
        f.seek(e.offset)
        raw = f.read(e.packed)
    data = unpack(raw, e.flag)
    if len(data) != e.size:
        raise SystemExit(f"файл {fid:08x}: распакавана {len(data)} байт, чакалася {e.size}")
    return data


def replace_entry(idx: bytes, fid: int, packed: int, size: int, offset: int) -> bytes:
    """Новы .idx: запіс fid паказвае на новыя байты (flag = 1)."""
    e = find(read_index(idx), fid)
    out = bytearray(idx)
    ENTRY.pack_into(out, e.pos, fid, packed, size, offset, 1)
    return bytes(out)
