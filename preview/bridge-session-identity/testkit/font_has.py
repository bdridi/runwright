"""Test kit: does a font file map these characters (reads its cmap table, formats 4 and 12)?"""
import struct, sys

def tables(data, base):
    count = struct.unpack(">H", data[base + 4:base + 6])[0]
    return {data[o:o + 4]: struct.unpack(">II", data[o + 8:o + 16]) for o in range(base + 12, base + 12 + 16 * count, 16)}

def codepoints(data, base=0):
    start, _ = tables(data, base)[b"cmap"]
    found = set()
    for i in range(struct.unpack(">H", data[start + 2:start + 4])[0]):
        sub = start + struct.unpack(">I", data[start + 8 + 8 * i:start + 12 + 8 * i])[0]
        kind = struct.unpack(">H", data[sub:sub + 2])[0]
        if kind == 4:
            seg = struct.unpack(">H", data[sub + 6:sub + 8])[0] // 2
            ends = struct.unpack(">%dH" % seg, data[sub + 14:sub + 14 + 2 * seg])
            starts = struct.unpack(">%dH" % seg, data[sub + 16 + 2 * seg:sub + 16 + 4 * seg])
            deltas = struct.unpack(">%dh" % seg, data[sub + 16 + 4 * seg:sub + 16 + 6 * seg])
            ranges_at = sub + 16 + 6 * seg
            ranges = struct.unpack(">%dH" % seg, data[ranges_at:ranges_at + 2 * seg])
            for n in range(seg):
                for code in range(starts[n], ends[n] + 1):
                    if ranges[n] == 0:
                        glyph = (code + deltas[n]) & 0xFFFF
                    else:
                        at = ranges_at + 2 * n + ranges[n] + 2 * (code - starts[n])
                        glyph = struct.unpack(">H", data[at:at + 2])[0]
                    if glyph:
                        found.add(code)
        elif kind == 12:
            groups = struct.unpack(">I", data[sub + 12:sub + 16])[0]
            for g in range(groups):
                first, last, _ = struct.unpack(">III", data[sub + 16 + 12 * g:sub + 28 + 12 * g])
                found.update(range(first, last + 1))
    return found

for path in sys.argv[2:]:
    data = open(path, "rb").read()
    bases = [0]
    if data[:4] == b"ttcf":
        bases = struct.unpack(">%dI" % struct.unpack(">I", data[8:12])[0], data[12:12 + 4 * struct.unpack(">I", data[8:12])[0]])[:1]
    have = codepoints(data, bases[0])
    print(path.split("/")[-1], " ".join("%s=%s" % (c, "yes" if ord(c) in have else "NO") for c in sys.argv[1]))
