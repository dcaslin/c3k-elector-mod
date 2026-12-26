# AGENTS.md

Instructions for agents (and humans) continuing work on this repo. Workspaces are
ephemeral git worktrees; everything needed to continue lives here, not in local state.

## What this is

Two independent Crusader Kings III (CK3) mods that share this repo's scripts:

- `elector_status/` — **Elector Status**, read-only information (published on the Workshop).
- `character_booster/` — **Character Booster**, a single-player cheat window (local only).
  Keep the two separate: neither may use the other's files or keys.

Elector Status has three read-only features:

- **Hover tooltip:** every character portrait tooltip (map, character view, outliner,
  character finder) gains a block when that character is an elector for a title the
  player holds. It shows up to 3 titles, who they currently vote for, whether their vote is
  forced, and the player's hook / known blackmailable secret on them. Non-electors'
  tooltips are unchanged.
- **Interaction:** right-click → **Elector Status** lists every matching title (up to 20).
- **War Planner:** a window that ranks the wars the player can declare by counties gained.
  Opened from right-click → **War Planner** on a ruler (their realm only) or on yourself
  (whole world), or from the decision.

Nothing changes votes, characters, laws, or succession, and the planner never declares a
war itself. Its button only opens the vanilla Declare War window.

Target game version: **CK3 1.20.1.1 (Crozier)** (War Planner measured on 1.20.1.2) on macOS (`supported_version="1.20.*"`).
The user is staying on Crozier (decided 2026-12-25; Steam is pinned to the `1.20.1` branch), so
don't spend effort on compatibility with later versions. The launcher app reports a newer
version; that isn't the game's version.

## Layout

```
elector_status/                      # the mod itself; this folder is what gets installed
  descriptor.mod                     # mod metadata (install script adds path=)
  common/character_interactions/elector_status_interactions.txt
  common/scripted_effects/elector_status_effects.txt
  common/customizable_localization/elector_status_custom_loc.txt   # tooltip lines
  events/elector_status_events.txt
  localization/english/elector_status_l_english.yml
  */elector_status_war_planner_*     # War Planner: script values, triggers, effects, scripted
                                     # guis, interaction, decision, loc
  gui/elector_status_war_planner.gui # the planner window
  gui/scripted_widgets/              # adds that window without overriding a vanilla file
  localization/replace/english/elector_status_replace_l_english.yml  # the one vanilla key we replace
character_booster/                   # the second mod
  common/script_values/character_booster_amounts.txt   # what every button adds; edit here
  common/script_values/character_booster_display.txt   # numbers the window can't read itself
  common/scripted_guis/, scripted_effects/             # what the buttons do
  gui/character_booster_window.gui                     # window, row types, HUD button
scripts/install-macos.sh             # copy a mod into the stable CK3 mod dir
scripts/validate.py                  # static checks (no game launch)
scripts/war_planner_cbs.json         # how the planner treats each vanilla casus belli (CB)
scripts/load-test-macos.sh           # headless CK3 parse/load test
config/local.env.example             # machine-specific path overrides
docs/TESTING.md                      # in-game test plan
```

## Architecture: hover tooltip

The last paragraph of every portrait tooltip (`cooltip_type` in vanilla
`gui/shared/cooltip.gui`, instantiated from `gui/shared/portraits.gui` and
`gui/hud_outliner.gui`) is the multi-line loc key `CHARACTER_TOOLTIP_INSTRUCTION`
("Click to view / Right-click to interact"), with `Character` in context. The mod replaces
**only that loc key** (via `localization/replace/`). It keeps the vanilla text and prepends
six `[Character.Custom2('ElectorStatusTT…', GetPlayer)]` calls. No GUI file is overridden.

Each custom loc (`common/customizable_localization/elector_status_custom_loc.txt`) runs with
`root` = hovered character and `scope:second` = player. It returns `elector_status_tt_empty`
unless `any_election_title = { holder = scope:second }`.

- `ElectorStatusTTTitle0..2`: `setup_scope` picks slot N as the top-tier title remaining
  after excluding the titles slots 0..N-1 would pick (`elector_status_tt_prev*`, compared
  with `this ?= scope:…` so unset scopes don't error). Every lookup is position 0. It also
  saves the candidate the elector currently votes for (`random_election_candidate` +
  `has_election_vote_of`). **Never use `position = N` in custom loc:** the engine logs "Given
  position was bigger than the list" on every render when the list is shorter
  (`check_range_bounds` only silences min/max). The first tooltip build did this and wrote
  4k+ error lines in one session; validate.py now rejects it. The loc line shows the title, the vote, and
  `(vote forced)` when the GUI function `Title.CanCharacterControlVote(elector)` is false.
  That is the same check vanilla `gui/shared/succession_election_widgets.gui` uses to show
  `SUCCESSION_ELECTION_WINDOW_VOTE_BREAKDOWN_FORCED_VOTE`. There is **no script trigger**
  for forced votes in 1.20.1.1; this GUI function is the only access.
- `ElectorStatusTTHook`: strong/weak × usable/cooldown via `has_strong_usable_hook`,
  `has_strong_hook`, `has_usable_hook`, `has_hook`. Otherwise "you know a blackmailable
  secret" via vanilla's `is_blackmailable_secret_trigger` + `is_known_by` (the same checks as
  the vanilla Blackmail interaction; unknown secrets are never revealed).
- Inside custom-loc output keys, `ROOT.Char` is the custom-loc root and `SCOPE.sTitle('x')`
  resolves `setup_scope` saves (vanilla precedent: `love_letter_text`).

`validate.py` fails if the vanilla text inside the override no longer matches the installed
game (check after every CK3 patch). Another mod that also replaces
`CHARACTER_TOOLTIP_INSTRUCTION` would conflict; the last one loaded wins.

## Architecture: interaction

1. `elector_status_interaction` (category succession, `auto_accept = yes`, players only,
   no diplomatic range limit). `on_accept` fires `elector_status.0001` on `scope:actor`.
   Interaction scopes `scope:actor` / `scope:recipient` carry into the event.
2. `elector_status.0001` `immediate` runs `elector_status_collect_titles_effect`, which in
   `scope:recipient` copies matching titles into numbered saved scopes
   `elector_status_title_0..19` via `ordered_election_title` (`order_by = tier`,
   `limit = { holder = scope:actor }`, `position = N`).
3. The event `desc` concatenates one `triggered_desc` per slot, so the list renders as
   bullet lines; `first_valid` picks the "is an elector" or "is not an elector" intro.
   More than 20 matches shows an overflow line.

Why this shape:

- **Eligibility comes from the engine.** `election_title` is the engine list "Iterate
  through all titles the scoped character can vote on" (scope: character, target:
  landed_title; confirmed in the 1.20.1.1 `triggers.log`/`effects.log`, and used by vanilla
  `common/important_actions/00_inheritance_actions.txt`). Every `common/succession_election`
  type (Feudal, Princely, Gaelic/Tanistry, Saxon, Scandinavian, Tribal, Confederation,
  clerical) and any modded type is covered with no rule re-implementation. Do not
  hand-code elector rules.
- **Localization can't iterate lists**, hence numbered slots. Each slot is guarded by
  `any_election_title = { count >= N+1 holder = scope:actor }` because `ordered_`
  *caps* an out-of-range `position` to the last element (it would duplicate titles).
  Same guard + position pattern as vanilla `common/activities/activity_types/coronation.txt`.
- **No persistent state.** Saved scopes and scope values die with the event. No flags,
  variables, on_actions, or periodic scans. No vanilla file is overridden; all files use
  unique `elector_status_` names (validate.py checks for path collisions). The only vanilla
  override is the single replaced loc key described above.
- The confirmation window (Send → event) is accepted for v1: `needs_confirmation` would
  skip it but is documented as deprecated.

Changing the slot count means editing all three: the `N = .. COUNT = ..` calls and the
overflow `count >=` in the effects file, the `triggered_desc` blocks in the event, and the
`line_N` / overflow keys in loc. `validate.py` fails if they drift.

## Architecture: War Planner

Flow: the interaction, decision, or a button (scripted GUI) calls
`elector_status_wp_refresh_effect`, which scans once and fills 25 sorted result slots.
Nothing runs in the background. Working data is in local variables; results are global
variables `elector_status_wp_<slot>_<field>`, listed in the global list
`elector_status_wp_rows` that the window uses as its datamodel. Closing the window deletes them.

- **B key:** an invisible 1x1 widget (`elector_status_war_planner_hotkey`) with `shortcut = "_b"`, one
  of the spare key names vanilla's `gui/shortcuts.shortcuts` keeps for modders. It toggles the world view.
- World view: one row (the best war) per independent ruler. Ruler view: every war.
- **Legality comes from the engine:** `has_cb_on` runs the full check that at least one title
  is valid for a CB. `can_declare_war` does **not** check a CB's own title rules (it accepts a
  county CB aimed at a kingdom), so `*_cb_triggers.txt` repeats each CB's title rules.
- **Counties gained is measured, never the title's nominal size.** These rules came from
  fighting forced wars in game and comparing realm size before and after:
  - Title CBs (holy wars, conquest, single de jure, invasion...): counties de jure under the
    target title that the defender or someone below them holds.
  - "Seize All De Jure Lands": the same, for land de jure under the player's titles **and the
    titles of the player's vassals**.
  - Vassalization-type CBs: the defender's whole realm.
  - Claims: the title's de jure land in the realm. If the holder keeps no other title of that
    rank or higher, everything else they rule comes too, because they drop a rank and swear fealty.
  - A claimant who would reach the player's own rank becomes independent, so the player
    gains nothing (and can lose land). Those claims are left out.
  - Weak claims work for adult claimants. Only minors and claimants whose rite weakens their
    gender's claims need a weak title holder.
  - Several claims in one war need `innovation_chronicle_writing` (own) or
    `innovation_divine_right` (someone else's).
- CBs whose gain isn't known (land may go to a beneficiary, a liege, or move the realm) are
  marked `unsized` in `war_planner_cbs.json` and shown as "?" in the ruler view only.
  Don't give one a number without measuring it.
- `GetTruceEndDate` can't be turned into text in 1.20 (it is a function, not a promote), so
  the window only says that a truce exists.
- Not built: blocked wars, map highlighting, search.

**Claimants to recruit** (global variable `elector_status_wp_recruits`) reuses the claim code for people
outside the player's court. World view: the best person per ruler. Ruler view: the best option per person.

- `_route` says how to get them: `join` (would accept an invite), `guest`, `prisoner`, `abduct`. The row
  button opens the matching vanilla window. "Would join" is `is_character_interaction_potentially_accepted`.
- Measured by having every listed person join on a 1157 save: the war list then showed the promised gain
  for 37 of 37, and all 9 real invites sent were accepted.
- `can_declare_war` accepts a claimant from anywhere and is exact, but only against a ruler the player
  already has a `claim_cb` war on. Otherwise it always says no, so
  `elector_status_wp_recruit_claim_trigger` relies on the mirrored rules plus "has land in the realm" there.
- A claim can't be used while its claimant is imprisoned. An abducted person must be released with the
  recruit option first.
- When a test makes someone join with `add_courtier`, also run `return_to_court = yes`, as the vanilla
  invite does. Without it, a pool guest's claims never appear in the Declare War window.
- Speed: a late-game world has about 8,000 outside claimants. `elector_status_wp_claim_bound_value` caps
  what each could gain, so only the promising ones are fully worked out (10 s down to 2 to 3 s).
  The caps are temporary variables on titles and characters, removed in the same effect.

**After a CK3 patch:** `validate.py` fails for every new CB and every changed CB the planner
uses. Re-check the rules, then run `scripts/validate.py --record-cbs`.

**Measuring a gain:** launch CK3 with `-userdir=<folder>/` (trailing slash) so the real
settings and saves aren't touched; `CFFIXED_USER_HOME` is ignored and `-nographics` crashes.
Put a throwaway test mod in that folder which saves the player's county count, runs
`start_war` with the CB and `target_title`, ends it with `end_war = attacker`, and logs the
difference with `debug_log`. Use `set_player_character` first, because vanilla waives some
rules (such as borders for conquest) only for human players. `-loadsave=<name>` or
`-skip -play=k_france -bookmark=bm_1066_rags_to_riches` starts straight in a game.
Set `display_mode` to `windowed` in that folder's `pdx_settings.txt`, and capture only the game's
window (`screencapture -l <window id>`): full-screen captures record whatever the user is doing.

## Architecture: Character Booster

- **Window:** open while global variable `character_booster_open` is set. The target is
  `character_booster_target`; when unset, the window follows the player, including after
  succession. `character_booster_body` is instantiated twice (player / other target) because a
  datacontext can't be conditional. The selected tab is a UI-only `GetVariableSystem` variable.
- **Buttons:** each row sets `datacontext = GetScriptedGui(...)`; the shared row type calls it with
  root = the selected character and `scope:size` = `flag:small|medium|large`.
  `character_booster_amount_effect` turns that into `scope:amount` from the amounts file. Labels
  read the same script values, so an edit changes both.
- **`force_character_skill_recalculation = yes`** must follow every skill or trait XP change.
  Without it, skills only update at the next daily tick, so buttons look dead while paused.
- **Traits:** the GUI can't pass a trait track's key to script, so there is one row and one
  scripted gui per track of every leveled trait in `common/traits/00_traits.txt`. Left out on
  purpose: infirm, withering_mind, clouded_eyes, faltering_heart, fragile_bones (their XP makes
  the illness worse). Scars have a row but "Max all" skips them because they lower health.
- **Collect button:** `character_booster_collect_effect` repeats the `on_accept` steps of vanilla
  `demand_payment_interaction` for everyone who can pay in full, except electors for the player's
  titles. `run_interaction` also works but queues one banner per person.
  `golden_obligation_value` is only right with `scope:actor` (x1.5 for strong hooks) and
  `scope:recipient` (extra from rich landless characters) set. The vanilla alert sets neither, so it
  can show less. Temporary scopes saved inside a `limit` are gone after it; save them again.
- **Limits seen in game:** attributes stop at 100, dread at 100, trait tracks at 100, stress at 0,
  and legitimacy at its top level. 1000 lifestyle XP becomes a perk point at once. Stress loss is
  scaled by the character's own modifiers, so -25 can remove more. Wanderer needs its DLC
  (`has_dlc_feature = wandering_nobles`).

## Conventions

- All script `.txt` and loc `.yml` files must be **UTF-8 with BOM** (CK3 logs
  "should be in utf8-bom encoding" otherwise). Loc files: `*_l_english.yml`, first line
  `l_english:`, entries indented one space.
- Tabs for indentation in script, matching vanilla.
- Prefix every key, event namespace, and variable with the mod's name (`elector_status` or
  `character_booster`).
- Before using any trigger/effect/iterator, confirm it in the generated script docs (below)
  and preferably find a vanilla usage. Don't describe untested script as working.

## Paths and configuration

Defaults (override with env vars or `config/local.env`, copied from the example):

| Variable | Default |
|---|---|
| `CK3_USER_DIR` | `~/Documents/Paradox Interactive/Crusader Kings III` |
| `CK3_GAME_DIR` | `~/Library/Application Support/Steam/steamapps/common/Crusader Kings III/game` |

Never point CK3 at this workspace. The installed copy lives at
`$CK3_USER_DIR/mod/elector_status/` with descriptor `$CK3_USER_DIR/mod/elector_status.mod`.

## Install

```sh
scripts/install-macos.sh            # validates, then rsyncs Elector Status into the CK3 mod dir
scripts/install-macos.sh character_booster   # the same for Character Booster
scripts/install-macos.sh --dry-run  # show paths only
```

Then enable the mod in a playset in the Paradox launcher. Re-run the script
after every change; the installed copy is a mirror (`rsync --delete`, scoped to its folder).

## Verification (three levels; say which one you did)

1. **Static** — `python3 scripts/validate.py` (about 1s): BOMs, brace balance, loc file format,
   referenced loc keys exist, slot-count consistency, no vanilla path collisions, and every
   `any_/every_/random_/ordered_` list name appears in the CK3 binary. `--no-game` skips
   the install-dependent checks. Catches typos only; it knows nothing about scopes.
2. **Headless load test** — `scripts/load-test-macos.sh [mod]` (about 40s; Steam running, CK3 closed,
   mod installed). Launches CK3 with only this mod, runs `script_docs`, exits, and fails on
   any `error.log` line mentioning `elector_status`. CK3 reports unknown triggers/effects
   and unknown loc keys in dynamic descs at load. It restores `dlc_load.json` and logs
   on exit. Proves the mod parses; does not prove behaviour.
3. **In-game** — follow `docs/TESTING.md`. Only this level verifies results. Agents
   can't drive the game; ask the user to run it and send screenshots. Then run
   `python3 scripts/error-log-summary.py` yourself (works while CK3 is running) and expect
   0 lines. Runtime-only errors (tooltip loc functions, list errors in custom loc) appear
   only here; levels 1 and 2 can't see them.

## Development mode, script docs, error.log

- **Debug mode:** Steam → CK3 → Properties → Launch Options: `-debug_mode`
  (add `-suppress_error_log` to stop error.log auto-opening). Gives the `~` console and
  an error counter. Other flags: `game/_commandline_options.info` in the CK3 install.
- **Generate API docs** (no GUI interaction needed):
  ```sh
  cd "$HOME/Library/Application Support/Steam/steamapps/common/Crusader Kings III/binaries/ck3.app/Contents/MacOS"
  ./ck3 -debug_mode -suppress_error_log -run_console_action=script_docs
  ```
  Writes `triggers.log`, `effects.log`, `event_targets.log` to `$CK3_USER_DIR/logs/`.
  In-game console equivalents: `script_docs`, `dump_data_types` (loc/GUI data functions).
  The load test runs `script_docs` too. Never commit these outputs (`.gitignore` covers it).
- **error.log:** `$CK3_USER_DIR/logs/error.log`, rewritten every launch.
  `grep elector_status "$HOME/Documents/Paradox Interactive/Crusader Kings III/logs/error.log"`.
  Loc data-function errors (for example a bad `[scope.Function]`) only appear after the event
  or tooltip has actually been displayed, so check again after in-game testing. The headless
  load test cannot catch them.
- **Character finder:** its filter categories are hard-coded in the engine (not in any
  script file), so a true "electors only" filter isn't moddable. Portrait hovers in the finder
  already show the tooltip block. A per-row marker would require overriding the vanilla GUI
  type `widget_character_list_item_finder` (`gui/shared/lists.gui`). The user decided the
  tooltip is enough (2026-10-17), so don't add it unless asked.

## Do not commit

Vanilla game files or excerpts beyond short API references, saves (`*.ck3`), logs,
generated script docs/data types, or `config/local.env`.
