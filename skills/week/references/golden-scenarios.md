# Lock-grammar golden scenarios

These are the canonical worked examples for the A/B/C option grammar and 🔒
partial locks (adapted from the hermes meal-planner). They are the acceptance
bar for the drafting behavior in `SKILL.md` step 4 — the board round-trip is
enforced by code (`tests/test_rotation.py`); the *interpretation* of lock
commands is enforced by matching these scenarios.

## Addressing patterns the skill must recognize

- `A2`, `A1 and A3`, `A2-A4` — specific slots in an option
- `keep A2-A4, swap A1` — partial lock: regenerate only the named slots
- `lock A1 and A3; replace A2; drop A4` — multiple operations at once
- `combine A1, B3, C2 into Option D` — cross-option merge into a new letter
- `replace A1 with something under $10` — constraint-driven swap of one slot

## Scenario 1 — partial lock, single swap

**Board before** (`boards/2026-04-15.md`):

```
## Option A
1. Ground Chicken Taco Bake (Black Beans, Corn)
2. Bourbon Chicken (Rice)
3. Beef & Tortellini Bake (Steamed Broccoli)
4. Creamy Garlic Pork Chops (Roasted Broccoli)
✨ Variation: Beef Tacos → Chicken Nachos
```

**User:** "keep A2, swap A1, A3, A4"

**Wrong:** regenerate all four; renumber; jump to Option D.

**Right:**
1. Echo: "Locking **A2** (Bourbon Chicken). Redrafting A1, A3, A4."
2. Regenerate only A1, A3, A4. A2 stays verbatim, same slot number.
3. Present as **Option A (v2)** — same letter.
4. Write the new board file with 🔒 on A2:

```
## Option A (v2)
1. Chicken Fajita Bowls (Peppers, Rice)
2. 🔒 Bourbon Chicken (Rice)
3. Sheet-Pan Sausage & Peppers (Roasted Veg)
4. Baked Ziti (Garlic Bread)
✨ Variation: Beef Tacos → Chicken Nachos
```

Round-trip check: `parse_board` on the v2 file returns `A2.locked == True`,
all others `False`, `version == 2`.

## Scenario 2 — carve a locked set over multiple turns

Turn 1: "lock A1 and A3" → mark A1, A3 locked; leave A2, A4 open; version bumps.
Turn 2: "now lock A2" → A1, A2, A3 locked; only A4 open. Locks are cumulative
across turns and always persisted to the board file, so a second device reading
the file sees the same locked set.

## Scenario 3 — explicit confirmation only

"yeah that looks good" / "sounds fine" are **not** confirmation — keep iterating.
Only an explicit "go with Option A" / "lock Option A for the week" graduates the
board. On confirmation, hand to `/meal-planner:confirm` (do not write the menu
from this skill).
