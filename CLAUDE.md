Be brief.  Use ponytail.

## docs/reference/ is the fixture corpus (read-only)

`docs/reference/` holds real production data from prior meal-planning attempts:

- `docs/reference/zeroclaw-memory/memory/` — session logs with the canonical liked-meals list (~35 dishes, `2026-04-18.md:53`), 18 tracked brands (`2026-04-18.md:113-133`), and preference rules (ground chicken max 1/week, no mushrooms, no seafood).
- `docs/reference/meal-planning/` — canonical data files: MEALS.md, SIDES.md, CONTEXT.md, DINNER_LOG.md (contains a real stalled entry), `menus/*.md` (including `2026-04-12.md`, whose "all matched to MEALS.md" note is false — a known dirty-data case).
- `docs/reference/hermes-meal-planner/`, `docs/reference/openclaw-imports/` — prior SKILL.md attempts; the hermes option/lock/confirm grammar is the interaction spec.

**Never modify, move, or delete anything under `docs/reference/`.** It is ground truth, not scaffolding.

## TDD from docs/reference/ (MANDATORY when building the plugin)

Any code (parsers, seeders, board builders, rotation guards, config readers) and any skill behavior with testable logic is written test-first, and the fixtures are **real files from `docs/reference/`, not synthetic data**:

1. Before writing a component, pick the reference file(s) that exercise it and write the failing test against them. Examples:
   - Meal-card seeder: must extract the ~35 dishes from `docs/reference/zeroclaw-memory/memory/2026-04-18.md` (list starts line 53).
   - Menu/actuals parser: must handle `docs/reference/meal-planning/menus/2026-04-19.md` (deal-annotated dinners) AND `2026-04-12.md` (retroactive log, false match note — dirty data must not crash or corrupt cards).
   - Rotation guard: computed from the `menus/*.md` series; must not trust menu notes over meal cards.
   - Preference rules: parsed from CONTEXT.md-shaped prose ("avoid ground chicken (max 1/week)").
2. Copy needed reference excerpts into `tests/fixtures/` if isolation is required; the copy cites its source path. Originals stay untouched.
3. Skill (markdown) behavior gets golden-scenario checks where feasible: given a reference menu + board state, the documented lock grammar ("keep A2, swap A1") produces the documented result.
4. Ponytail still applies: one small runnable check per logic unit, no frameworks beyond pytest, no fixture factories. But the data in the test comes from `docs/reference/` — a test that passes on synthetic data and fails on `2026-04-12.md` is the failure mode this rule exists to prevent.
