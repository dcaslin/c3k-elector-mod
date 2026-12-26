# c3k-elector-mod

Crusader Kings III mod: **Elector Status**. Hover any character to see whether they are an elector
for titles you hold, how they vote, whether their vote is forced, and your hook/secret leverage
on them. Right-click → Elector Status gives the full list. Covers every elective
law (Tanistry, Saxon, Feudal, Princely, Scandinavian, Tribal, Confederation, clerical, and
modded ones) because it reads the game's own elector data. It is read-only.

It also has a **War Planner**: a window that ranks the wars you can declare right now by how
many counties each would add to your realm. Press **B** (or take the **Open the War Planner** decision) to compare
every ruler in the world, or right-click a ruler → War Planner to see every war against
them. It never declares a war; its button opens the normal Declare War window.

Its **Claimants to recruit** tab lists people outside your court whose claims would win you land if
they joined you. It shows who would accept an invite, who you would have to abduct, and which of your
prisoners are useful. The buttons open the game's own windows for each.

Built for CK3 1.20.1.1.

## Example

![Elector Status details in a character hover tooltip](docs/images/elector-tooltip-example.png)

```sh
scripts/install-macos.sh        # install to ~/Documents/Paradox Interactive/Crusader Kings III/mod
python3 scripts/validate.py     # static checks
scripts/load-test-macos.sh      # headless CK3 load test
```

Then enable "Elector Status" in your launcher playset.

## Character Booster

A separate, single-player cheat mod in `character_booster/`. Its window adds resources, permanent
attributes, lifestyle experience, and trait experience to you, your heir, your spouse, or anyone
you right-click. Open it with the **Booster** button at the bottom left, the decision, or
right-click → Character Booster. To change what a button adds, edit
`character_booster/common/script_values/character_booster_amounts.txt` and reinstall.

When you can use Demand Payment on people who hold the full amount, a **Collect** button appears next
to **Booster**. One click collects from all of them, using up those hooks. It skips anyone who votes in
elections for your titles.

```sh
scripts/install-macos.sh character_booster
```
 See [AGENTS.md](AGENTS.md) for the
architecture and development workflow, and [docs/TESTING.md](docs/TESTING.md) for the
in-game test plan.
