#!/usr/bin/env python3
"""
Builds public/files/create-mod-all.mrpack, the Minecraft server's modpack,
from the Prism Launcher instance it's played in.

The .mrpack is a zip holding only modrinth.index.json: the Minecraft and loader
versions, and each mod's hashes and Modrinth URL. Launchers download and verify
the mods themselves, so the pack is a few dozen KB and redistributes no jars.
No configs (mods write their own defaults), settings, worlds, caches, resource
packs or server list.

Every mod must be installed from Modrinth through Prism's mod browser, which
records its source in mods/.index. Before writing, each jar is checked against
that record and Modrinth confirms every file by hash. The mods' own dependency
rules are checked too, as NeoForge does at startup, since Modrinth's listings
miss some.

    python3 tools/make_modpack.py                    # the default instance
    python3 tools/make_modpack.py "<instance folder>" [--version 2026.11.02]

Needs Python 3.11+ (tomllib) and nothing else. Players import the result in
Prism (Add Instance, Import, paste https://techtrash.org/files/create-mod-all.mrpack)
or open it with the Modrinth App.
"""
import argparse
import datetime
import functools
import hashlib
import io
import json
import re
import sys
import tomllib
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "public" / "files" / "create-mod-all.mrpack"
INSTANCE = Path.home() / ".local/share/PrismLauncher/instances/1.21.1 Create Mod All"
NAME = "1.21.1 Create Mod All"
SUMMARY = "Create and its addons, for Minecraft 1.21.1 on NeoForge."

# Download hosts the .mrpack format allows.
HOSTS = {"cdn.modrinth.com", "github.com", "raw.githubusercontent.com", "gitlab.com"}
# Prism component uids and their .mrpack names.
LOADERS = {
    "net.minecraft": "minecraft",
    "net.neoforged": "neoforge",
    "net.minecraftforge": "forge",
    "net.fabricmc.fabric-loader": "fabric-loader",
    "org.quiltmc.quilt-loader": "quilt-loader",
}
API = "https://api.modrinth.com/v2"
# NeoForge's VersionSupportMatrix: on 1.21.1, ranges written for 1.21 or NeoForge 21.0 pass too.
ALSO_OK = {"1.21.1": {"minecraft": ["1.21"], "neoforge": ["21.0.167"]}}
PRE_RELEASE = {"alpha", "a", "beta", "b", "milestone", "m", "rc", "cr", "pre", "snapshot"}


def fail(message):
    sys.exit(f"make_modpack.py: {message}")


def digest(path, algorithm):
    h = hashlib.new(algorithm)
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def modrinth_files(sha512s):
    """{sha512: (url, sha1)} for each file Modrinth has, in one request."""
    request = urllib.request.Request(
        f"{API}/version_files",
        data=json.dumps({"hashes": sha512s, "algorithm": "sha512"}).encode(),
        headers={"content-type": "application/json", "user-agent": "techtrash.org make_modpack.py"},
    )
    with urllib.request.urlopen(request) as response:
        versions = json.load(response)
    found = {}
    for wanted, version in versions.items():
        for file in version["files"]:
            if file["hashes"]["sha512"] == wanted:
                found[wanted] = (file["url"], file["hashes"]["sha1"])
    return found


# --- startup check, as NeoForge does it ---------------------------------------

def version_parts(version):
    return [int(p) if p.isdigit() else p.lower() for p in re.findall(r"\d+|[a-zA-Z]+", str(version))]


def compare(a, b):
    """Maven-style, roughly: 1.0-beta.1 < 1.0 = 1.0.0 < 1.0.1."""
    a, b = version_parts(a), version_parts(b)
    for x, y in zip(a, b):
        if x == y:
            continue
        if isinstance(x, int) and isinstance(y, int):
            return -1 if x < y else 1
        if isinstance(x, int) or isinstance(y, int):
            return 1 if isinstance(x, int) else -1
        return -1 if x < y else 1
    rest, sign = (a[len(b):], 1) if len(a) > len(b) else (b[len(a):], -1)
    for x in rest:
        if x != 0:
            return -sign if x in PRE_RELEASE else sign
    return 0


def in_range(version, spec):
    spec = (spec or "").strip()
    if not spec.startswith(("[", "(")):
        return True   # "" or "*" is any, and a bare version is only a recommendation
    for low_bracket, inside, high_bracket in re.findall(r"([\[(])([^\])]*)([\])])", spec):
        if "," not in inside:   # [1.21.1] is exactly that
            if compare(version, inside.strip()) == 0:
                return True
            continue
        low, high = (part.strip() for part in inside.split(",", 1))
        above = not low or compare(version, low) > 0 or (low_bracket == "[" and compare(version, low) == 0)
        below = not high or compare(version, high) < 0 or (high_bracket == "]" and compare(version, high) == 0)
        if above and below:
            return True
    return False


def declarations(jar, where, mods, rules):
    """Collects mod ids (with versions) and dependency rules from a jar and its jar-in-jars."""
    names = jar.namelist()
    toml = next((n for n in ("META-INF/neoforge.mods.toml", "META-INF/mods.toml") if n in names), None)
    if toml:
        data = tomllib.loads(jar.read(toml).decode("utf-8", "replace"))
        for mod in data.get("mods", []):
            version = str(mod.get("version", "0"))
            if "${" in version:   # ${file.jarVersion}
                found = re.search(r"(?m)^Implementation-Version:\s*(\S+)", jar.read("META-INF/MANIFEST.MF").decode("utf-8", "replace")) if "META-INF/MANIFEST.MF" in names else None
                version = found.group(1) if found else "0"
            mods.setdefault(mod["modId"], []).append(version)
        for owner, entries in (data.get("dependencies") or {}).items():
            for d in entries if isinstance(entries, list) else [entries]:
                kind = str(d.get("type", "required" if d.get("mandatory", True) else "optional")).lower()
                rules.add((owner, d["modId"], kind, str(d.get("versionRange", "")), where))
    nested = {n for n in names if n.startswith("META-INF/jarjar/") and n.endswith(".jar")}
    if "META-INF/jarjar/metadata.json" in names:
        nested |= {j["path"] for j in json.loads(jar.read("META-INF/jarjar/metadata.json")).get("jars", [])}
    for name in sorted(nested & set(names)):
        declarations(zipfile.ZipFile(io.BytesIO(jar.read(name))), where, mods, rules)


def startup_problems(jars, game):
    """What NeoForge would refuse to start with: missing or out-of-range required mods, and incompatible ones."""
    mods, rules = {}, set()
    for jar in jars:
        declarations(zipfile.ZipFile(jar), jar.name, mods, rules)
    have = {mod: max(versions, key=functools.cmp_to_key(compare)) for mod, versions in mods.items()}
    have.update(game)
    also = ALSO_OK.get(game.get("minecraft"), {})
    problems = set()
    for owner, target, kind, spec, where in rules:
        if owner not in have:
            continue
        if kind in ("required", "optional"):   # an optional one's range still counts when it's installed
            if target not in have:
                if kind == "required":
                    problems.add(f"{where}: {owner} needs {target} {spec or ''}, which isn't installed")
            elif not in_range(have[target], spec) and not any(in_range(v, spec) for v in also.get(target, [])):
                problems.add(f"{where}: {owner} needs {target} {spec}, not {have[target]}")
        elif kind == "incompatible" and target in have and in_range(have[target], spec or "[0,)"):
            problems.add(f"{where}: {owner} won't load with {target} {have[target]} (it refuses {spec or 'any version'})")
    return sorted(problems)


def main():
    args = argparse.ArgumentParser(description="Builds the modpack from a Prism instance.")
    args.add_argument("instance", nargs="?", type=Path, default=INSTANCE)
    args.add_argument("--version", default=datetime.date.today().strftime("%Y.%m.%d"),
                      help="the pack's version (default: today's date, as 2026.11.02)")
    opts = args.parse_args()

    game = opts.instance / "minecraft"
    if not game.is_dir():
        game = opts.instance / ".minecraft"
    mods = game / "mods"
    if not mods.is_dir():
        fail(f"no mods folder in {opts.instance}")

    components = json.loads((opts.instance / "mmc-pack.json").read_text())["components"]
    dependencies = {LOADERS[c["uid"]]: c["version"] for c in components if c["uid"] in LOADERS}
    if "minecraft" not in dependencies or len(dependencies) < 2:
        fail(f"couldn't tell the Minecraft version and the loader from mmc-pack.json: {dependencies}")

    # Prism's record per mod (source and hash)
    records = {}
    for path in (mods / ".index").glob("*.pw.toml"):
        record = tomllib.loads(path.read_text())
        records[record["filename"]] = record

    jars = sorted(p for p in mods.iterdir() if p.suffix == ".jar")
    problems = []
    files = []
    for jar in jars:
        record = records.get(jar.name)
        download = (record or {}).get("download", {})
        if not record or download.get("mode") != "url" or "modrinth" not in record.get("update", {}):
            problems.append(f"{jar.name}: not installed from Modrinth through Prism")
            continue
        if urllib.parse.urlparse(download["url"]).hostname not in HOSTS:
            problems.append(f"{jar.name}: downloads from {download['url']}, a host launchers won't use")
            continue
        sha512 = digest(jar, "sha512")
        if download.get("hash-format") == "sha512" and download.get("hash") != sha512:
            problems.append(f"{jar.name}: isn't the file Prism downloaded (its hash has changed)")
            continue
        files.append({
            "path": f"mods/{jar.name}",
            "hashes": {"sha1": digest(jar, "sha1"), "sha512": sha512},
            "downloads": [download["url"]],
            "fileSize": jar.stat().st_size,
        })
    if problems:
        fail("these mods can't go in the pack:\n  " + "\n  ".join(problems))

    # the mods must load together
    if {"neoforge", "forge"} & set(dependencies):
        problems = startup_problems(jars, dependencies)
        if problems:
            fail("the game won't start with these mods:\n  " + "\n  ".join(problems))

    # Modrinth must serve each exact file
    confirmed = modrinth_files([f["hashes"]["sha512"] for f in files])
    for f in files:
        url, sha1 = confirmed.get(f["hashes"]["sha512"], (None, None))
        if not url:
            problems.append(f"{f['path']}: Modrinth doesn't have this exact file")
        elif sha1 != f["hashes"]["sha1"]:
            problems.append(f"{f['path']}: Modrinth's sha1 for it doesn't match")
        else:
            f["downloads"] = [url]
    if problems:
        fail("Modrinth couldn't confirm:\n  " + "\n  ".join(problems))

    index = {
        "formatVersion": 1,
        "game": "minecraft",
        "versionId": opts.version,
        "name": NAME,
        "summary": SUMMARY,
        "files": files,
        "dependencies": dependencies,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(OUT, "w", zipfile.ZIP_DEFLATED) as pack:
        pack.writestr("modrinth.index.json", json.dumps(index, indent=2) + "\n")
    loader = ", ".join(f"{k} {v}" for k, v in dependencies.items())
    print(f"{OUT.relative_to(ROOT)}: {len(files)} mods, {loader}, version {opts.version}, "
          f"{OUT.stat().st_size / 1024:.0f} KB (the mods themselves: {sum(f['fileSize'] for f in files) / 1e6:.0f} MB, "
          f"downloaded from Modrinth on import)")


if __name__ == "__main__":
    main()
