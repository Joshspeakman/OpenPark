#!/usr/bin/env python3
"""check_release.py <App.app> <game folder> <game.json>: fails if anything from the game got into a release.

No game files by name, and no file in the app (or in its toolkit archive and wheels) may contain stretches of the game's
own executable code. Nor may the app carry the home folder or account name of the person who built it, a binary that
needs a newer macOS than Info.plist says, or anything whose licence text isn't in it (licenses.py)."""
import getpass, json, os, plistlib, struct, sys, tarfile
import licenses

app, game, cfgp = sys.argv[1:4]
cfg = json.load(open(cfgp))
BAD = (".exe", ".dll", ".mpq", ".lng", ".bik", ".smk", ".wav", ".m3d", ".asi", ".tank", ".dsmap", ".dsres")
ALLOW_LIST = os.path.join("Resources", "setup", "lists")


def ci(folder, rel):
    here = folder
    for part in rel.split("/"):
        names = {n.lower(): n for n in os.listdir(here)}
        here = os.path.join(here, names[part.lower()])
    return here


def macho_text(d):
    """A Mach-O's (thin, 32- or 64-bit, or the first slice of a fat file) __TEXT,__text: (file offset, size), or None."""
    magic = struct.unpack_from(">I", d, 0)[0]
    if magic in (0xcafebabe, 0xcafebabf):                       # fat: the first architecture (its fat_arch offset field)
        off = struct.unpack_from(">I", d, 16)[0]
        t = macho_text(d[off:])
        return (t[0] + off, t[1]) if t else None
    m = struct.unpack_from("<I", d, 0)[0]
    if m not in (0xfeedface, 0xfeedfacf):
        return None
    is64 = m == 0xfeedfacf
    ncmds = struct.unpack_from("<I", d, 16)[0]
    p = 32 if is64 else 28
    for _ in range(ncmds):
        cmd, size = struct.unpack_from("<II", d, p)
        if cmd in (0x1, 0x19):                                   # LC_SEGMENT, LC_SEGMENT_64
            nsect = struct.unpack_from("<I", d, p + (64 if is64 else 48))[0]
            q = p + (72 if is64 else 56)
            for _ in range(nsect):
                sect, seg = d[q:q + 16].rstrip(b"\0"), d[q + 16:q + 32].rstrip(b"\0")
                if seg == b"__TEXT" and sect == b"__text":
                    if is64:
                        sz, off = struct.unpack_from("<QI", d, q + 40)
                    else:
                        sz, off = struct.unpack_from("<II", d, q + 36)
                    return off, sz
                q += 80 if is64 else 68
        p += size
    return None


def code_samples(path):
    """A few 48-byte stretches of the file's first executable section (a Windows PE, or a Mac Mach-O: Homeworld)."""
    d = open(path, "rb").read()
    t = macho_text(d)
    if t:
        raw, size = t
        return [d[raw + size * k // 9: raw + size * k // 9 + 48] for k in range(1, 9)]
    pe = struct.unpack_from("<I", d, 0x3c)[0] if len(d) > 0x40 else 0
    if d[:2] != b"MZ" or d[pe:pe + 4] != b"PE\0\0":     # neither PE nor Mach-O (a DOS/4GW LE program: Theme Park): the whole file
        return [d[len(d) * k // 9: len(d) * k // 9 + 48] for k in range(1, 9)]
    n = struct.unpack_from("<H", d, pe + 6)[0]
    opt = struct.unpack_from("<H", d, pe + 20)[0]
    for i in range(n):
        o = pe + 24 + opt + 40 * i
        if struct.unpack_from("<I", d, o + 36)[0] & 0x20000000:
            size, raw = struct.unpack_from("<II", d, o + 16)
            return [d[raw + size * k // 9: raw + size * k // 9 + 48] for k in range(1, 9)]
    return []


def macho_minos(d):
    """The oldest macOS a 64-bit Mach-O (each slice of a fat one) runs on, as (major, minor) pairs."""
    if len(d) < 32:
        return []
    if struct.unpack_from(">I", d, 0)[0] == 0xcafebabe:
        n = struct.unpack_from(">I", d, 4)[0]
        if n > 8:
            return []                                           # (a Java class file has the same magic)
        return [v for k in range(n) for v in macho_minos(d[struct.unpack_from(">I", d, 16 + 20 * k)[0]:])]
    if struct.unpack_from("<I", d, 0)[0] != 0xfeedfacf:
        return []
    out, p = [], 32
    for _ in range(struct.unpack_from("<I", d, 16)[0]):
        cmd, size = struct.unpack_from("<II", d, p)
        if cmd in (0x32, 0x24):                                 # LC_BUILD_VERSION, LC_VERSION_MIN_MACOSX
            v = struct.unpack_from("<I", d, p + (12 if cmd == 0x32 else 8))[0]
            out.append((v >> 16, v >> 8 & 255))
        p += size
    return out


samples = [s for rel in [cfg["exe"]] + [l["file"] for l in cfg.get("libs", [])] for s in code_samples(ci(game, rel))]
samples = [s for s in samples if len(set(s)) > 12]              # real code, not padding
info = plistlib.load(open(os.path.join(app, "Contents", "Info.plist"), "rb"))
oldest = tuple(int(x) for x in (info["LSMinimumSystemVersion"] + ".0").split(".")[:2])
private = [w.encode() for w in (os.path.expanduser("~"), getpass.getuser()) if len(w) > 3 and w not in ("root", "runner")]
problems, binaries = [], 0


def look(files):
    """The files as they go by, checked; licenses.check() reads the same pass."""
    global binaries
    for name, d in files:
        base = os.path.basename(name)
        if name.startswith("app:") and ALLOW_LIST not in name and (base.lower().endswith(BAD) or (base.startswith("lift_") and base.endswith((".c", ".o")))
                                                                   or base == "libgame.dylib" and "stub" not in name):
            problems.append("game file by name: " + name)
        elif ALLOW_LIST not in name and any(s in d for s in samples):
            problems.append("contains the game's code: " + name)
        if any(w in d for w in private):
            problems.append("contains this Mac's home folder or account name: " + name)
        m = macho_minos(d)
        binaries += bool(m)
        for v in m:
            if v > oldest:
                problems.append("needs macOS %d.%d, the app says %s: %s" % (*v, info["LSMinimumSystemVersion"], name))
        yield name, d


problems += ["licence: " + p for p in licenses.check(app, look(licenses.shipped(app)))]
for base, _, names in os.walk(app):                             # who packed the archives (tar headers name the account)
    for name in names:
        if name.endswith((".tar.xz", ".tar.gz")):
            with tarfile.open(os.path.join(base, name)) as t:
                if any(w.decode() in (m.uname, m.gname) for m in t for w in private):
                    problems.append("this Mac's account name is in the archive's headers: " + name)
for p in problems:
    print("RELEASE CHECK FAILED:", p)
print(f"release check: {len(samples)} code samples, {binaries} binaries for macOS {info['LSMinimumSystemVersion']} or older, "
      f"{len(licenses.components())} licences, {len(problems)} problems")
sys.exit(1 if problems else 0)
