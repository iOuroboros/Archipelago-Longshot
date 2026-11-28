"""Read-only Kokiri chest catalogue for the Hookshot AP test.
Place next to setup_ap.py and run with the kit's Python. No network, patching or save writes.
The container readers below are adapted from KAMOX06/hookshot-randomized/tools/nxfmt.py.

MIT License

Copyright (c) 2026 KAMOX06

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
"""
import argparse
import json
import struct
import sys
from pathlib import Path

def parse_sarc(data):
    assert data[:4] == b"SARC", data[:4]
    data_off = struct.unpack_from("<I", data, 0x0C)[0]
    assert data[0x14:0x18] == b"SFAT"
    count = struct.unpack_from("<H", data, 0x1A)[0]
    nodes = []
    for i in range(count):
        h, attr, start, end = struct.unpack_from("<IIII", data, 0x20 + i * 16)
        nodes.append((attr, start, end))
    sfnt = 0x20 + count * 16
    assert data[sfnt:sfnt + 4] == b"SFNT"
    names_base = sfnt + 8
    out = {}
    for attr, start, end in nodes:
        noff = names_base + (attr & 0xFFFFFF) * 4
        name = data[noff:data.index(b"\0", noff)].decode()
        out[name] = data[data_off + start:data_off + end]
    return out


class Byml:
    def __init__(self, data):
        self.d = data
        if data[:2] == b"YB":
            self.e = "<"
        elif data[:2] == b"BY":
            self.e = ">"
        else:
            raise ValueError("not BYML")
        self.version, key_off, str_off, root_off = struct.unpack_from(self.e + "HIII", data, 2)
        self.keys = self._strtab(key_off)
        self.strs = self._strtab(str_off)
        self.root = self._node(data[root_off], root_off) if root_off else None

    def u32(self, o):
        return struct.unpack_from(self.e + "I", self.d, o)[0]

    def u24(self, o):
        b = self.d[o:o + 3]
        return int.from_bytes(b, "little" if self.e == "<" else "big")

    def _strtab(self, off):
        if not off:
            return []
        n = self.u24(off + 1)
        offs = [self.u32(off + 4 + 4 * i) for i in range(n + 1)]
        return [self.d[off + offs[i]:self.d.index(b"\0", off + offs[i])].decode("utf-8", "replace") for i in range(n)]

    def _value(self, t, v):
        e = self.e
        if t == 0xA0: return self.strs[v]
        if t == 0xD0:
            if v not in (0, 1):   # the game wants exactly 0 or 1 (a byte-swapped 1 read as true here, not in game)
                raise ValueError(f"bool holding {v:#x}")
            return bool(v)
        if t == 0xD1: return struct.unpack(e + "i", struct.pack(e + "I", v))[0]
        if t == 0xD2: return struct.unpack(e + "f", struct.pack(e + "I", v))[0]
        if t == 0xD3: return v
        if t == 0xD4: return struct.unpack_from(e + "q", self.d, v)[0]
        if t == 0xD5: return struct.unpack_from(e + "Q", self.d, v)[0]
        if t == 0xD6: return struct.unpack_from(e + "d", self.d, v)[0]
        if t == 0xFF: return None
        if t == 0xA1:
            n = self.u32(v)
            return self.d[v + 4:v + 4 + n]
        if t in (0xC0, 0xC1, 0x20, 0x21):
            return self._node(t, v)
        return ("?%02x" % t, v)

    def _node(self, t, off):
        n = self.u24(off + 1)
        if t == 0xC0:
            types = self.d[off + 4:off + 4 + n]
            base = off + 4 + ((n + 3) & ~3)
            return [self._value(types[i], self.u32(base + 4 * i)) for i in range(n)]
        if t == 0xC1:
            out = {}
            for i in range(n):
                e = off + 4 + 8 * i
                out[self.keys[self.u24(e)]] = self._value(self.d[e + 3], self.u32(e + 4))
            return out
        if t in (0x20, 0x21):
            hw = 4 if t == 0x20 else 8
            ent = hw + 4
            types = self.d[off + 4 + n * ent:off + 4 + n * ent + n]
            out = {}
            for i in range(n):
                e = off + 4 + ent * i
                h = int.from_bytes(self.d[e:e + hw], "little" if self.e == "<" else "big")
                out["#%x" % h] = self._value(types[i], self.u32(e + hw))
            return out
        raise ValueError("node type %02x" % t)



class Reader:
    def __init__(self, romfs):
        import zstandard
        self.zstd = zstandard
        self.romfs = romfs
        self.dictionaries = None

    def decompress(self, data):
        if not data.startswith(b"\x28\xb5\x2f\xfd"):
            return data
        try:
            return self.zstd.ZstdDecompressor().decompress(data, max_output_size=512 * 1024 * 1024)
        except self.zstd.ZstdError:
            pass
        if self.dictionaries is None:
            path = self.romfs / "Pack/ZsDic.pack.zs"
            raw = self.zstd.ZstdDecompressor().decompress(path.read_bytes(), max_output_size=64 * 1024 * 1024)
            self.dictionaries = [self.zstd.ZstdCompressionDict(b) for b in parse_sarc(raw).values()]
        for dictionary in self.dictionaries:
            try:
                return self.zstd.ZstdDecompressor(dict_data=dictionary).decompress(data, max_output_size=512 * 1024 * 1024)
            except self.zstd.ZstdError:
                continue
        raise ValueError("No local decompression dictionary fits")

    def byml(self, path):
        return Byml(self.decompress(path.read_bytes())).root


def chest_records(root, relative):
    if not isinstance(root, dict):
        raise ValueError("Map root is not an object")
    result = []
    for actor in root.get("Actors", []) or []:
        name = actor.get("Gyaml", "")
        if not isinstance(name, str) or not name.startswith("Obj_TBox_"):
            continue
        dynamic = actor.get("Dynamic") or {}
        actor_hash = actor.get("Hash")
        if type(actor_hash) is not int:
            raise ValueError("Chest lacks a numeric actor hash")
        linked = []
        for group in root.get("AiGroups", []) or []:
            for ref in group.get("References", []) or []:
                if ref.get("Reference") == actor_hash:
                    linked.append({"logic": group.get("Logic"), "id": ref.get("Id")})
        result.append({"map": relative, "actor_hash": str(actor_hash), "actor": name,
                       "position": actor.get("Translate"),
                       "reward": dynamic.get("Drop__DropActor"),
                       "check_actor": dynamic.get("Drop__CheckActor"),
                       "event": dynamic.get("GetEventName"),
                       "repeat_open": dynamic.get("IsEnableRepeatOpen", False),
                       "linked_logic": linked})
    return result


def main():
    parser = argparse.ArgumentParser(description="Read-only chest diagnostics; no game or save modifications.")
    parser.add_argument("--kit", type=Path, default=Path(__file__).resolve().parent)
    parser.add_argument("--area", default="kokiri", help="Map path filter; default kokiri")
    args = parser.parse_args()
    kit = args.kit.resolve()
    settings = json.loads((kit / "local-settings.json").read_text(encoding="utf-8"))
    original = Path(settings["game"])
    version = (original / "hookshot_version.txt").read_text(encoding="utf-8-sig")
    if "version=v2.1.0" not in version.splitlines():
        raise ValueError("This probe expects the original v2.1.0 game from this kit")
    romfs = original / "romfs"
    if not (romfs / "Banc").is_dir():
        raise ValueError("Original game's romfs/Banc folder missing")
    reader = Reader(romfs)
    maps = sorted((romfs / "Banc").rglob("*.bcett.byml.zs"))
    selected = [p for p in maps if args.area.lower() in p.relative_to(romfs / "Banc").as_posix().lower()]
    print("READ-ONLY PROBE: %d map files match %r; game and saves are unchanged." % (len(selected), args.area), flush=True)
    rows = []
    for path in selected:
        relative = path.relative_to(romfs / "Banc").as_posix()
        rows.extend(chest_records(reader.byml(path), relative))
    print(json.dumps({"area_filter": args.area, "chest_entries": len(rows),
                      "unique_chest_hashes": len({r["actor_hash"] for r in rows}),
                      "chests": rows}, indent=2))
    if not rows:
        print("No matches; available map folders:")
        print(json.dumps(sorted({p.relative_to(romfs / "Banc").parts[0] for p in maps}), indent=2))
    print("These actor hashes are NOT AP location IDs or verified completion flags.")
    print("Keep Mido's chests unopened. Send this console output, not your game files or save.")


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print("PROBE STOPPED:", error, file=sys.stderr)
        sys.exit(1)
