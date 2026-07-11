---
name: init
description: One-time onboarding for meal-planner. Scaffolds the data-home layout (meals/, menus/, boards/, deals/, docs/knowledge/, plans/), writes config.yml with the user's ZIP code and stores, and seeds meal cards from an existing meal-history corpus, a short interview, or empty. Use when the user runs /meal-planner:init, sets up meal planning for the first time, or points the plugin at a new data repo.
---

# meal-planner: init

Onboard a data home for weekly meal planning. Run this once per data repo. All
work happens in the **current working directory** (the data home) — never in the
plugin install directory.

`${CLAUDE_PLUGIN_ROOT}` is the plugin's install path; the wrapper script lives at
`${CLAUDE_PLUGIN_ROOT}/scripts/meal_deals.py` and runs via `uv run`.

## Steps

1. **Scaffold the layout.** Run:

   ```bash
   uv run "${CLAUDE_PLUGIN_ROOT}/scripts/meal_deals.py" scaffold --data-home .
   ```

   This creates `meals/`, `menus/`, `boards/`, `deals/`, `docs/knowledge/`,
   `plans/`, initialises a git repo if the directory isn't one yet, and writes a
   `config.yml` stub. It is idempotent — safe to re-run.

2. **Set the ZIP and stores.** Read `config.yml`. If `zip` is empty, ask the user
   for their ZIP code (the grocery-deal fetch needs it) and which stores they
   shop — default `publix` and `kroger`, the only two the fetcher supports. Write
   the values into `config.yml`.

3. **Seed meal cards.** Ask how they want to start:
   - **From a corpus** — if the user has prior meal-history notes, session logs, or
     a list of meals they like, seed cards from it. Load the seeder and call
     `meal_deals.seed(data_home, [corpus_text], context_text=preferences_text)`,
     or run it via a short inline `uv run` python invocation. It parses the liked
     dishes, the tracked-brand watchlist, and avoid/limit preference rules, writes
     one `meals/<slug>.md` card per dish (never overwriting), and merges brands +
     preferences into `config.yml`.
   - **Interview** — if they have no corpus, ask for 5–15 meals the family likes
     and any hard preferences (dislikes, per-week limits). Write a card per meal
     with `write_card`, and record preferences in `config.yml`.
   - **Empty** — scaffold only; cards accrue as they plan.

4. **Reconcile any existing menus.** If `menus/` already has files, run
   `meal_deals.reconcile_menus(data_home)` and report any dinners that have no
   matching card — never fabricate cards for them; offer to add cards explicitly.

5. **Confirm.** Report card count, ZIP, stores, and preference rules captured, and
   point the user at `/meal-planner:week` to plan the week.

## Notes

- Meal cards carry YAML frontmatter (`name`, `ingredients`, `brands`,
  `last_cooked`, `times_cooked`, `verdicts`, `variations`, `prices_paid`) plus a
  prose body. Ingredients start empty and fill in as the user cooks and as the
  weekly flow learns.
- Preference rules (e.g. "avoid ground chicken (max 1/week)") drive the rotation
  guard and drafting in `/meal-planner:week`.
