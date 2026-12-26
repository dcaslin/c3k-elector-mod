#!/usr/bin/env python3
"""Lightweight static checks for the mods in this repo (Elector Status, Character Booster).

This is NOT a substitute for loading the mod in CK3. It catches mechanical
mistakes (unbalanced braces, missing loc keys, bad encoding, slot-count drift,
accidental vanilla overrides, iterator names absent from the game binary)
before you spend a game launch on them.

Usage: python3 scripts/validate.py [--no-game] [--record-cbs]
  --no-game      skip checks that need the local CK3 install
  --record-cbs   accept the installed game's casus belli rules as the reviewed ones
                 (run after re-checking the War Planner against a new game version)
Config: CK3_GAME_DIR env var or config/local.env (see config/local.env.example).
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
MOD = REPO / "elector_status"
BOOSTER = REPO / "character_booster"
MODS = (MOD, BOOSTER)
DEFAULT_GAME_DIR = (
    Path.home()
    / "Library/Application Support/Steam/steamapps/common/Crusader Kings III/game"
)
BOM = b"\xef\xbb\xbf"

errors: list[str] = []
notes: list[str] = []


def err(msg: str) -> None:
    errors.append(msg)


def rel(p: Path) -> str:
    return str(p.relative_to(REPO))


def strip_comments_and_strings(text: str) -> str:
    """Remove "..." strings and # comments so braces can be counted."""
    out = []
    for line in text.splitlines():
        line = re.sub(r'"[^"\n]*"', '""', line)
        out.append(line.split("#", 1)[0])
    return "\n".join(out)


def load_local_env() -> dict[str, str]:
    env_file = REPO / "config/local.env"
    values: dict[str, str] = {}
    if env_file.is_file():
        for line in env_file.read_text().splitlines():
            m = re.match(r'\s*([A-Z0-9_]+)="?(.*?)"?\s*$', line)
            if m and not line.lstrip().startswith("#"):
                values[m.group(1)] = os.path.expandvars(m.group(2))
    return values


def game_dir() -> Path:
    if os.environ.get("CK3_GAME_DIR"):
        return Path(os.environ["CK3_GAME_DIR"])
    return Path(load_local_env().get("CK3_GAME_DIR", DEFAULT_GAME_DIR))


def check_script_files() -> dict[str, str]:
    texts: dict[str, str] = {}
    for p in sorted(p for mod in MODS for p in mod.rglob("*.txt")):
        raw = p.read_bytes()
        if not raw.startswith(BOM):
            err(f"{rel(p)}: missing UTF-8 BOM (CK3 logs 'should be in utf8-bom encoding')")
        text = raw.decode("utf-8-sig")
        texts[rel(p)] = text
        depth = 0
        for lineno, line in enumerate(strip_comments_and_strings(text).splitlines(), 1):
            for ch in line:
                depth += ch == "{"
                depth -= ch == "}"
                if depth < 0:
                    err(f"{rel(p)}:{lineno}: unmatched '}}'")
                    depth = 0
        if depth:
            err(f"{rel(p)}: {depth} unclosed '{{'")
    return texts


def check_localization() -> dict[str, str]:
    keys: dict[str, str] = {}
    for p in sorted(p for mod in MODS for p in (mod / "localization").rglob("*.yml")):
        raw = p.read_bytes()
        if not raw.startswith(BOM):
            err(f"{rel(p)}: missing UTF-8 BOM (CK3 ignores the file without it)")
        lang = p.parent.name
        if not p.name.endswith(f"_l_{lang}.yml"):
            err(f"{rel(p)}: filename must end with _l_{lang}.yml")
        lines = raw.decode("utf-8-sig").splitlines()
        if not lines or lines[0].strip() != f"l_{lang}:":
            err(f"{rel(p)}:1: first line must be 'l_{lang}:'")
        for lineno, line in enumerate(lines[1:], 2):
            if not line.strip() or line.lstrip().startswith("#"):
                continue
            m = re.match(r'^ ([A-Za-z0-9_.\-]+):\d* "(.*)"\s*(#.*)?$', line)
            if not m:
                err(f"{rel(p)}:{lineno}: unparseable loc line: {line!r}")
                continue
            key, value = m.group(1), m.group(2)
            if key in keys:
                err(f"{rel(p)}:{lineno}: duplicate loc key {key}")
            if value.count("[") != value.count("]"):
                err(f"{rel(p)}:{lineno}: unbalanced [] in {key}")
            if value.count("$") % 2:
                err(f"{rel(p)}:{lineno}: odd number of $ in {key}")
            keys[key] = value
    return keys


def check_loc_references(texts: dict[str, str], loc: dict[str, str]) -> None:
    ref_re = re.compile(r"\b(?:title|desc|name|localization_key)\s*=\s*([A-Za-z0-9_.]+)\s*(?:#.*)?$")
    for path, text in texts.items():
        if not (
            path.startswith("elector_status/events")
            or "character_interactions" in path
            or "customizable_localization" in path
        ):
            continue
        for lineno, line in enumerate(text.splitlines(), 1):
            m = ref_re.search(line.split("#", 1)[0])
            if m and m.group(1) not in loc:
                err(f"{path}:{lineno}: loc key {m.group(1)} not defined")
    for path, text in texts.items():
        if "character_interactions" in path:
            for name in re.findall(r"^([a-z0-9_]+)\s*=\s*\{", text, re.M):
                if name not in loc:
                    err(f"{path}: interaction {name} has no name loc key '{name}'")


def check_events(texts: dict[str, str]) -> None:
    for path, text in texts.items():
        if not path.startswith("elector_status/events"):
            continue
        ns = re.search(r"^namespace\s*=\s*(\w+)", text, re.M)
        if not ns:
            err(f"{path}: missing namespace")
            continue
        for ev in re.findall(r"^([\w.]+)\s*=\s*\{", text, re.M):
            if not ev.startswith(ns.group(1) + "."):
                err(f"{path}: event {ev} outside namespace {ns.group(1)}")


def check_slots(texts: dict[str, str], loc: dict[str, str]) -> None:
    effects = texts.get("elector_status/common/scripted_effects/elector_status_effects.txt", "")
    events = texts.get("elector_status/events/elector_status_events.txt", "")
    saved = [(int(n), int(c)) for n, c in re.findall(r"N = (\d+) COUNT = (\d+)", effects)]
    desc_slots = [int(n) for n in re.findall(r"exists = scope:elector_status_title_(\d+)", events)]
    loc_slots = sorted(int(k.rsplit("_", 1)[1]) for k in loc if k.startswith("elector_status.0001.line_"))
    n = len(saved)
    if [s for s, _ in saved] != list(range(n)):
        err(f"scripted effect slots are not 0..{n - 1} in order: {saved}")
    for s, c in saved:
        if c != s + 1:
            err(f"slot {s}: COUNT must be {s + 1}, got {c}")
    # desc has slot 0 once for the intro first_valid, then one line per slot
    if sorted(set(desc_slots)) != list(range(n)):
        err(f"event desc slots {sorted(set(desc_slots))} != 0..{n - 1}")
    pairs = re.findall(
        r"exists = scope:elector_status_title_(\d+) \}\s*desc = elector_status\.0001\.line_(\d+)", events
    )
    for t, line in pairs:
        if t != line:
            err(f"event desc: slot {t} trigger shows line_{line}")
    if len(pairs) != n:
        err(f"event desc has {len(pairs)} slot lines, expected {n}")
    if loc_slots != list(range(n)):
        err(f"loc line slots {loc_slots} != 0..{n - 1}")
    overflow = re.search(r"count >= (\d+)", effects.split("elector_status_collect_titles_effect", 1)[-1])
    if not overflow or int(overflow.group(1)) != n + 1:
        err(f"overflow guard must be 'count >= {n + 1}'")
    if str(n) not in loc.get("elector_status.0001.overflow", ""):
        err(f"overflow loc text should mention the slot count {n}")
    notes.append(f"{n} title slots consistent across effect, event, and loc")


TOOLTIP_KEY = "CHARACTER_TOOLTIP_INSTRUCTION"


def check_tooltip(texts: dict[str, str], loc: dict[str, str]) -> None:
    custom = texts.get("elector_status/common/customizable_localization/elector_status_custom_loc.txt", "")
    defined = set(re.findall(r"^([A-Za-z0-9_]+)\s*=\s*\{", custom, re.M))
    replaced = loc.get(TOOLTIP_KEY, "")
    called = re.findall(r"Character\.Custom2\('([A-Za-z0-9_]+)', GetPlayer\)", replaced)
    if not called:
        err(f"{TOOLTIP_KEY} replacement calls no custom loc")
    for key in called:
        if key not in defined:
            err(f"{TOOLTIP_KEY} calls undefined custom loc {key}")
    for key in defined - set(called):
        err(f"custom loc {key} is defined but never called from {TOOLTIP_KEY}")

    if re.search(r"\bposition\s*=", strip_comments_and_strings(custom)):
        err("custom loc must not use `position =`: it logs an error on every tooltip render "
            "when the list is shorter (seen in-game, 4k+ lines)")
    blocks = dict(re.findall(r"^(ElectorStatusTTTitle\d+) = \{(.*?)^\}", custom, re.M | re.S))
    n = len(blocks)
    for name, body in blocks.items():
        i = int(name.removeprefix("ElectorStatusTTTitle"))
        for entry in re.split(r"\n\ttext = \{", body)[1:]:
            if "fallback = yes" in entry:
                continue
            saved = re.findall(r"save_scope_as = elector_status_tt_prev(\d+)", entry)
            if saved != [str(j) for j in range(i)]:
                err(f"{name}: each entry must save elector_status_tt_prev0..{i - 1} in order, got {saved}")
            final = entry.split("save_scope_as = elector_status_tt_title", 1)[0].rsplit("ordered_election_title", 1)[-1]
            excluded = sorted(set(re.findall(r"this \?= scope:elector_status_tt_prev(\d+)", final)))
            if excluded != [str(j) for j in range(i)]:
                err(f"{name}: final lookup must exclude prev0..{i - 1}, got {excluded}")
    if [f"ElectorStatusTTTitle{i}" for i in range(n)] != [k for k in called if k.startswith("ElectorStatusTTTitle")]:
        err(f"{TOOLTIP_KEY} must call ElectorStatusTTTitle0..{n - 1} in order")
    more = re.search(r"^ElectorStatusTTMore = \{.*?count >= (\d+)", custom, re.M | re.S)
    if not more or int(more.group(1)) != n + 1:
        err(f"ElectorStatusTTMore must trigger at count >= {n + 1}")
    notes.append(f"tooltip: {len(called)} custom loc calls, {n} title slots")


def check_tooltip_drift(loc: dict[str, str], gdir: Path) -> None:
    """The replaced key must end with the current vanilla text, or a game update changed it."""
    vanilla_file = gdir / "localization/english/gui/common_l_english.yml"
    m = re.search(rf'^ {TOOLTIP_KEY}:\d* "(.*)"\s*$', vanilla_file.read_text(encoding="utf-8-sig"), re.M)
    if not m:
        err(f"{TOOLTIP_KEY} not found in {vanilla_file}; vanilla moved it, re-check the override")
        return
    ours = loc.get(TOOLTIP_KEY, "")
    tail = re.split(r"\[Character\.Custom2\('[A-Za-z0-9_]+', GetPlayer\)\]", ours)[-1]
    if tail != m.group(1):
        err(f"{TOOLTIP_KEY}: vanilla text changed; update the override.\n  vanilla: {m.group(1)}\n  ours:    {tail}")
    else:
        notes.append(f"{TOOLTIP_KEY} override matches current vanilla text")


PLANNER_EFFECTS = "elector_status/common/scripted_effects/elector_status_war_planner_effects.txt"
PLANNER_GUI = MOD / "gui/elector_status_war_planner.gui"
PLANNER_CBS = REPO / "scripts/war_planner_cbs.json"
CB_USES = {"sized", "unsized", "skipped"}


def check_window(path: Path, texts: dict[str, str], loc: dict[str, str]) -> None:
    """Text keys and scripted guis used by a .gui file must exist."""
    gui = path.read_text(encoding="utf-8-sig")
    code = strip_comments_and_strings(gui)
    if code.count("{") != code.count("}"):
        err(f"{rel(path)}: unbalanced braces")
    for key in set(re.findall(r'\b(?:text|tooltip) = "([a-z_]\w+)"', gui)):
        if key not in loc:
            err(f"{rel(path)}: loc key {key} not defined")
    guis = "\n".join(t for p, t in texts.items() if "/scripted_guis/" in p)
    for name in set(re.findall(r"GetScriptedGui\( '(\w+)' \)", gui)):
        if not re.search(rf"^{name} = \{{", guis, re.M):
            err(f"{rel(path)}: scripted gui {name} not defined")


def check_booster(texts: dict[str, str], loc: dict[str, str]) -> None:
    gui_path = BOOSTER / "gui/character_booster_window.gui"
    check_window(gui_path, texts, loc)
    gui = gui_path.read_text(encoding="utf-8-sig")
    amounts = texts.get("character_booster/common/script_values/character_booster_amounts.txt", "")
    defined = set(re.findall(r"^(character_booster_\w+) = -?[\d.]+", amounts, re.M))
    script = strip_comments_and_strings("\n".join(t for p, t in texts.items() if p.startswith("character_booster/")))
    wanted = {f"character_booster_{row}_{size}" for row in re.findall(r"ROW = (\w+)", script)
              for size in ("small", "medium", "large")}
    shown = set(re.findall(r"ScriptValue\( '(character_booster_\w+_(?:small|medium|large))' \)", gui))
    if not (defined == wanted == shown):
        err(f"Character Booster amounts differ between amounts file, effects and labels: {(defined ^ wanted) | (defined ^ shown)}")
    if "elector_status" in script + gui:
        err("character_booster must stay independent of elector_status")
    notes.append(f"Character Booster: {len(defined)} amounts match their buttons and labels")


def check_planner(texts: dict[str, str], loc: dict[str, str]) -> None:
    """Slot counts, CB names, and window text of the War Planner."""
    effects = texts.get(PLANNER_EFFECTS, "")
    filled = [int(n) for n in re.findall(r"elector_status_wp_slot_effect = \{ N = (\d+)", effects)]
    cleared = [int(n) for n in re.findall(r"elector_status_wp_clear_slot_effect = \{ N = (\d+)", effects)]
    n = len(filled)
    if not n or sorted(filled) != list(range(n)) or cleared != list(range(n)):
        err(f"War Planner slots differ: filled {filled}, cleared {cleared}")
    for key in ("elector_status_wp_world_wars", "elector_status_wp_world_recruits"):
        if f"Top {n} shown" not in loc.get(key, ""):
            err(f"{key} should say 'Top {n} shown'")

    for route in set(re.findall(r"elector_status_wp_c_route value = flag:(\w+)", effects)):
        if f"elector_status_wp_how_{route}" not in loc:
            err(f"recruit route {route} has no loc key elector_status_wp_how_{route}")

    check_window(PLANNER_GUI, texts, loc)
    for key, value in loc.items():
        # Names inside GetGlobalVariable are variables, not text.
        value = re.sub(r"GetGlobalVariable\( '\w+' \)", "", value)
        for ref in re.findall(r"'(elector_status_wp_\w+)'", value):
            if ref not in loc and not any(k.startswith(ref) for k in loc):
                err(f"loc key {key} refers to undefined {ref}")

    cbs = json.loads(PLANNER_CBS.read_text())
    code = strip_comments_and_strings("\n".join(t for p, t in texts.items() if "war_planner" in p))
    for cb, entry in cbs.items():
        used = re.search(rf"\b{cb}\b", code) is not None
        if entry["use"] not in CB_USES:
            err(f"{PLANNER_CBS.name}: {cb} has unknown use {entry['use']!r}")
        elif used != (entry["use"] != "skipped"):
            err(f"{PLANNER_CBS.name}: {cb} is marked {entry['use']} but the planner {'uses' if used else 'does not use'} it")
        if used and f"elector_status_wp_cb_{cb}" not in loc:
            err(f"War Planner has no name for {cb} (elector_status_wp_cb_{cb})")
    notes.append(f"War Planner: {n} slots, {sum(e['use'] != 'skipped' for e in cbs.values())} war types named")


def vanilla_cbs(gdir: Path) -> dict[str, str]:
    """Hash of every vanilla casus belli, ignoring comments and whitespace."""
    out: dict[str, str] = {}
    for f in sorted((gdir / "common/casus_belli_types").glob("*.txt")):
        text = "\n".join(line.split("#", 1)[0] for line in f.read_text(encoding="utf-8-sig").splitlines())
        for m in re.finditer(r"^(\w+)\s*=\s*\{.*?^\}", text, re.M | re.S):
            out[m.group(1)] = hashlib.sha256(" ".join(m.group(0).split()).encode()).hexdigest()[:12]
    return out


def check_planner_cb_drift(gdir: Path, record: bool) -> None:
    cbs = json.loads(PLANNER_CBS.read_text())
    vanilla = vanilla_cbs(gdir)
    for cb in vanilla.keys() - cbs.keys():
        err(f"new vanilla casus belli {cb}: decide how the War Planner treats it and add it to {PLANNER_CBS.name}")
    for cb in cbs.keys() - vanilla.keys():
        err(f"vanilla casus belli {cb} is gone; remove it from the War Planner and {PLANNER_CBS.name}")
    if record:
        for cb in cbs.keys() & vanilla.keys():
            cbs[cb]["vanilla"] = vanilla[cb]
        PLANNER_CBS.write_text(json.dumps(cbs, indent="\t") + "\n")
        notes.append(f"recorded the installed rules in {PLANNER_CBS.name}")
        return
    for cb, entry in cbs.items():
        if entry["use"] != "skipped" and cb in vanilla and entry.get("vanilla") != vanilla[cb]:
            err(f"vanilla changed casus belli {cb}: re-check its rules in the War Planner, then run --record-cbs")
    notes.append(f"all {len(vanilla)} vanilla casus belli are accounted for")


def check_no_vanilla_overrides(gdir: Path) -> None:
    for mod in MODS:
        for p in mod.rglob("*"):
            if p.is_file() and p.name not in ("descriptor.mod", ".DS_Store"):
                vanilla = gdir / p.relative_to(mod)
                if vanilla.exists():
                    err(f"{rel(p)} overrides vanilla file {vanilla}")
    notes.append("no mod file path collides with a vanilla file")


def check_iterators_in_binary(texts: dict[str, str], gdir: Path) -> None:
    binary = gdir.parent / "binaries/ck3.app/Contents/MacOS/ck3"
    if not binary.is_file():
        notes.append(f"skipped binary check (not found: {binary})")
        return
    used: set[str] = set()
    for text in texts.values():
        used.update(re.findall(r"\b(?:any|every|random|ordered)_([a-z_]+)\s*=", strip_comments_and_strings(text)))
    out = subprocess.run(["strings", "-n", "4", str(binary)], capture_output=True, text=True, check=True).stdout
    names = set(out.splitlines())
    for list_name in sorted(used):
        if list_name not in names:
            err(f"iterator list '{list_name}' not found in {binary.name} strings")
    notes.append(f"iterator lists present in game binary: {', '.join(sorted(used))}")


def main() -> int:
    use_game = "--no-game" not in sys.argv[1:]
    for mod in MODS:
        if not (mod / "descriptor.mod").is_file():
            err(f"{mod.name}/descriptor.mod missing")
    texts = check_script_files()
    loc = check_localization()
    check_loc_references(texts, loc)
    check_events(texts)
    check_slots(texts, loc)
    check_tooltip(texts, loc)
    check_planner(texts, loc)
    check_booster(texts, loc)
    if use_game:
        gdir = game_dir()
        if gdir.is_dir():
            check_no_vanilla_overrides(gdir)
            check_tooltip_drift(loc, gdir)
            check_planner_cb_drift(gdir, "--record-cbs" in sys.argv[1:])
            check_iterators_in_binary(texts, gdir)
        else:
            notes.append(f"skipped game checks (CK3 game dir not found: {gdir})")

    for n in notes:
        print(f"ok: {n}")
    for e in errors:
        print(f"ERROR: {e}", file=sys.stderr)
    print("static validation " + ("FAILED" if errors else "passed") + " (this is not an in-game test)")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
