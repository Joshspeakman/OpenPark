#!/usr/bin/env python3
"""licenses.py collect <App.app> <the project's LICENSE>    the licence texts of everything the app ships, in Contents/Resources/Licenses
licenses.py check <App.app>                              fails when one is missing (check_release.py runs this too)

licenses/components.json lists what is shipped; the texts beside it are the upstream projects' own, from the versions shipped.
The check goes by what is really in the app (its files, the members of toolkit.tar.xz, the wheels): a file no component
covers, a component with nothing shipped, a text that is missing or differs, a library built into a binary that isn't
listed, and a component under the GPL or LGPL (its source would have to go with it) all fail. So does anything of an
emulator: no app ships emulator code, whatever its licence."""
import json, os, re, shutil, sys, tarfile

HERE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "licenses")
SETUP = os.path.join("Contents", "Resources", "setup")
# text a library leaves in a binary it is built into: found and not listed in components.json, the check fails
MARKS = {
    # what LLVM's clang and lld, and Python, can hold
    "Polly": b"-polly-", "isl": b"/External/isl/", "IMath": b"sioimath", "Zstandard": b"ZSTD_CCtx", "xxHash": b"XXH3", "BLAKE3": b"llvm_blake3",
    "LLVM's regular expressions": b"llvm_regcomp", "ConvertUTF": b"ConvertUTF", "OpenSSL": b"OPENSSL_init_ssl", "SQLite": b"SQLite format 3", "Expat": b"expat_2.",
    "libffi": b"ffi_call", "libmpdec": b"mpd_qadd", "bzip2": b"libbzip2: internal error", "XZ Utils (liblzma)": b"lzma_code", "libuuid": b"__uuid_generate_time",
    "HACL*": b"Hacl_Hash", "BLAKE2": b"blake2b_",
    # others that could come with a new toolkit or library
    "Tcl/Tk": b"tcl_library", "FFmpeg": b"libavcodec", "GLib": b"G_MESSAGES_DEBUG", "SDL": b"SDL_VIDEODRIVER", "libpng": b"libpng version", "zlib": b" inflate 1.",
    "FreeType": b"FREETYPE_PROPERTIES", "UPX": b"UPX!", "Capstone": b"cs_disasm_iter"}
# emulators: in a file's name, in a binary, or loaded by a Python file (its comments may name them)
EMULATOR_NAME = re.compile(r"unicorn|qemu", re.I)
EMULATOR_CODE = (b"uc_emu_start", b"QEMU", b"qemu")
EMULATOR_IMPORT = re.compile(rb"^\s*(import|from)\s+unicorn\b", re.M)


def read(path):
    """A file's bytes; empty when it isn't there."""
    if not os.path.isfile(path):
        return b""
    with open(path, "rb") as f:
        return f.read()


def components():
    return json.loads(read(os.path.join(HERE, "components.json")))["components"]


def shipped(app):
    """(name, bytes) of every file in the app: app:<path>, toolkit:<member of toolkit.tar.xz>, wheel:<file>/<member>."""
    import zipfile
    for base, dirs, names in os.walk(os.path.join(app, "Contents")):
        dirs.sort()
        rel = os.path.relpath(base, os.path.join(app, "Contents"))
        if rel.startswith(("_CodeSignature", os.path.join("Resources", "Licenses"))):
            continue
        for n in sorted(names):
            p = os.path.join(base, n)
            if os.path.islink(p):
                continue
            if n == "toolkit.tar.xz":
                with tarfile.open(p) as t:
                    for m in t:
                        if m.isfile():
                            yield "toolkit:" + m.name, t.extractfile(m).read()
            elif n.endswith(".whl"):
                with zipfile.ZipFile(p) as z:
                    for m in z.namelist():
                        if not m.endswith("/"):
                            yield "wheel:" + n + "/" + m, z.read(m)
            else:
                yield "app:" + os.path.normpath(os.path.join(rel, n)), read(p)


def collected(app, member_dir):
    """One text of every licence file under member_dir of the app's toolkit (pip's own and its vendored packages')."""
    out = []
    with tarfile.open(os.path.join(app, SETUP, "toolkit.tar.xz")) as t:
        for m in t:
            if m.isfile() and m.name.startswith(member_dir):
                out.append((m.name[len(member_dir):], t.extractfile(m).read().decode("utf-8", "replace")))
    return "".join("==== %s ====\n\n%s\n\n" % (n, d.strip()) for n, d in sorted(out))


def index(comps):
    lines = ["This app ships the following. Each one's licence is in this folder.", "The game itself is not included.", ""]
    for c in comps:
        lines += ["%s%s" % (c["name"], " " + c["version"] if c["version"] else ""), "  Licence: %s (%s)" % (c["license"], ", ".join(c["texts"])), "  " + c["use"], "  " + c["url"], ""]
    return "\n".join(lines)


def collect(app, own):
    out = os.path.join(app, "Contents", "Resources", "Licenses")
    shutil.rmtree(out, ignore_errors=True)
    os.makedirs(out)
    comps = components()
    for c in comps:
        for t in c["texts"]:
            if c.get("covers") == ["app:"]:
                shutil.copyfile(own, os.path.join(out, t))
            elif c.get("collect"):
                with open(os.path.join(out, t), "w") as f:
                    f.write(collected(app, c["collect"]))
            else:
                shutil.copyfile(os.path.join(HERE, t), os.path.join(out, t))
    with open(os.path.join(out, "Licenses.txt"), "w") as f:
        f.write(index(comps))


def owner(comps, name):
    """The component a shipped file belongs to: the one with the longest matching "covers"."""
    best = None
    for c in comps:
        for p in c.get("covers", []):
            if name.startswith(p) and (best is None or len(p) > best[1]):
                best = (c["name"], len(p))
    return best and best[0]


def check(app, files=None):
    comps, problems, used = components(), [], set()
    names = {c["name"] for c in comps}
    folder = os.path.join(app, "Contents", "Resources", "Licenses")
    for name, data in files if files is not None else shipped(app):
        who = owner(comps, name)
        if not who:
            problems.append("no licence listed for " + name)
        used.add(who)
        binary = data[:4] in (b"\xcf\xfa\xed\xfe", b"\xca\xfe\xba\xbe", b"!<ar")
        if EMULATOR_NAME.search(name) or binary and any(m in data for m in EMULATOR_CODE) or name.endswith(".py") and EMULATOR_IMPORT.search(data):
            problems.append("emulator code: " + name)
        if binary:                                              # the libraries built into it
            for lib, mark in MARKS.items():
                if mark in data and lib not in names:
                    problems.append("%s has %s built in, which components.json doesn't list" % (name, lib))
    for c in comps:
        if c.get("covers") and c["name"] not in used:
            problems.append("components.json lists %s, but the app ships nothing of it" % c["name"])
        if c.get("inside") and c["inside"] not in used:
            problems.append("components.json lists %s inside %s, which the app doesn't ship" % (c["name"], c["inside"]))
        if not c.get("texts"):
            problems.append("no licence text named for " + c["name"])
        for t in c.get("texts", []):
            p = os.path.join(folder, t)
            have = read(p)
            ref = os.path.join(HERE, t)
            if len(have) < 200:
                problems.append("the licence of %s is missing: Licenses/%s" % (c["name"], t))
            elif os.path.exists(ref) and read(ref) != have:
                problems.append("Licenses/%s isn't the text of %s's licence" % (t, c["name"]))
            elif c.get("collect") and have.decode() != collected(app, c["collect"]):
                problems.append("Licenses/%s doesn't match what the app ships" % t)
        if c["license"].startswith(("GPL", "LGPL")):
            problems.append("%s is %s: its source would have to go with it" % (c["name"], c["license"]))
    if read(os.path.join(folder, "Licenses.txt")).decode() != index(comps):
        problems.append("Licenses/Licenses.txt is missing or out of date")
    return problems


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "collect":
        collect(sys.argv[2], sys.argv[3])
    elif len(sys.argv) == 3 and sys.argv[1] == "check":
        found = check(sys.argv[2])
        for line in found:
            print("LICENCE CHECK FAILED:", line)
        print("licence check: %d components, %d problems" % (len(components()), len(found)))
        sys.exit(1 if found else 0)
    else:
        sys.exit(__doc__)
