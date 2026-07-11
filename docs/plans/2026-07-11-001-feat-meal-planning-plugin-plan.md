---
title: Meal Planning Plugin - Plan
type: feat
date: 2026-07-11
topic: meal-planning-plugin
artifact_contract: ce-unified-plan/v1
artifact_readiness: implementation-ready
product_contract_source: ce-brainstorm
execution: code
---

# Meal Planning Plugin - Plan

## Goal Capsule

- **Objective:** Ship a GitHub-installable Claude Code plugin that turns weekly Publix/Kroger deals plus a markdown meal-memory repo into a converged weekly menu and shopping list, replacing the Sunday-morning scramble.
- **Product authority:** docs/ideation/2026-07-11-meal-planning-skill-ideation.html (idea 1, user-merged foundation) plus the brainstorm dialogue of 2026-07-11.
- **Open blockers:** none for planning. Scheduled-task push on iOS is unvalidated but deferred to v1.1 by decision, not blocking.

---

## Product Contract

### Summary

A plugin anyone can install from GitHub and point at their own data repo: vendored deal-fetch scripts, a command-driven weekly flow (`/meal-planner:week` → iterate/lock → confirm → menu + per-store shopping list), meal cards and persistent option boards as markdown memory, weekly deal snapshots kept from week 1, and a variation slot that grows the meal database. kw skills upgrade the flow when installed; the plugin works fully without them.

### Problem Frame

Deals refresh Wednesday; shopping happens Sunday. Today the planning happens in a Sunday-morning scramble against the Publix flyer, and two prior skill attempts (hermes, openclaw) failed at the memory layer: drafts lived only in chat so multi-day convergence was impossible, outcome logging stalled in production (`docs/reference/meal-planning/DINNER_LOG.md` holds one entry: `[Pending User Input]`), and the meal list drifted from reality (`docs/reference/meal-planning/menus/2026-04-12.md` claims all meals matched MEALS.md; none do). Meanwhile no existing tool couples live sale data to generative meal planning — the external research found that gap open across the market.

### Key Decisions

- **Plugin + per-user data repo, distributed via GitHub.** The plugin ships behavior and holds no state; each user points it at their own data repo. The two-repo split is the multi-user distribution model, not friction to design away. Kevin iterates Phase A in a single repo (data scaffolding inside the plugin repo, migration-ready layout), then extracts the data repo in Phase B.
- **Command-driven v1, no schedules.** The user runs `/meal-planner:week` Wednesday-ish; scheduling is v1.1 once the flow is proven. Fewer moving parts for adopters.
- **kw skills are an optional enhancement.** Standalone path covers the full weekly flow; when the compound-knowledge plugin is detected, brainstorm/plan/review/compound stages route through it (Pipeline Mode for non-interactive steps).
- **Week keyed to the Wednesday flyer drop, not Sunday.** The information event drives the calendar; Sunday is execution day.
- **Boards and drafts persist as files.** Deliberately breaks the prior "drafts stay in chat" rule — the persistent option board is what makes Wed→Sat multi-device convergence possible.
- **Vendored scripts, no MCP.** `grocery_deals.py` is vendored as-is (Flipp API, requests-only, PEP 723) and called by skills via CLI. The fetch approach is settled.
- **Primary success signal is weekly retention.** When decisions conflict, favor what keeps the owner using it week after week.

### Actors

- A1. **Planner** — the data-repo owner who runs commands, locks options, confirms the menu, shops.
- A2. **Household** — eaters whose verdicts (liked/meh/reject) enter via the planner during the retro.
- A3. **Adopter** — a non-Kevin user installing the plugin from GitHub against a fresh data repo.

### Requirements

**Packaging and distribution**

- R1. The plugin installs from a GitHub marketplace repo and updates via the standard plugin update path; it contains no user state.
- R2. All deal fetching runs through the vendored `grocery_deals.py` invoked as a local script by skills — no MCP server anywhere.
- R3. All user state lives in a git repo the plugin is pointed at (Phase A: the plugin repo itself; Phase B: a separate data repo), in a layout that migrates by `git mv`.
- R4. First run against an empty data repo scaffolds the layout (`meals/`, `menus/`, `boards/`, `deals/`, `docs/knowledge/`, `plans/`) and writes a `config.yml` at the data-repo root holding per-user settings (ZIP code, stores); every fetch reads ZIP from it.
- R5. Onboarding seeds meal cards: from an existing corpus when present (Kevin: the ~35 meals, 18 tracked brands, and preference rules in `docs/reference/zeroclaw-memory/`), otherwise from a short intake interview; empty start is allowed.

**Weekly flow**

- R6. `/meal-planner:week` fetches both stores, runs a validation gate (non-empty names, plausible prices, both merchants present), and commits two artifacts: the raw deal snapshot (`deals/YYYY-MM-DD.json`, kept for cross-reference) and a ranked deal board diffing deals against the meal-card ingredient watchlist.
- R7. When the validation gate fails, the week proceeds from rotation + mood with a visible "flyer data suspect" flag — never invented sale claims.
- R8. Option drafting uses the hermes interaction grammar: Options A/B/C with stable slot addresses, partial locks, and explicit-confirmation-only.
- R9. The option board persists as a file and any session on any device resumes it exactly (locks intact).
- R10. Each weekly draft reserves one variation slot: a riff on a liked meal keyed to an actual sale item; a variation cooked and liked is promoted to a canonical meal card, and repeated rejection backs the slot off.
- R11. Confirmation writes the week's menu file and a basic per-store grouped shopping list.
- R12. The next `/meal-planner:week` opens with an actuals retro: it infers confirmed = cooked, asks one override question, and appends actuals (cooked/skipped/substituted, verdicts) to last week's menu.

**Memory and data**

- R13. Meal history lives as per-meal cards (last-cooked dates, prices paid, variations, verdicts, ingredients); rotation constraints are computed from cards, not re-read from prose.
- R14. Weekly deal snapshots accumulate from week 1; confirmed menus carry a projected total/savings, and the planner can record the real receipt total to close the loop.

**kw integration**

- R15. When kw skills are detected, the weekly flow routes its stages through them — kw-brainstorm (Pipeline Mode) seeded with the deal digest, kw-confidence for open slots, kw-plan + kw-review before confirmation (the data-accuracy reviewer receives the cached Deal JSON to verify sale claims), kw-work for the shop, kw-compound for retro learnings — invoked with the data repo as working directory.
- R16. Artifacts are written to kw-native paths (`docs/knowledge/`, `plans/`) with keyword-rich names whether or not kw is installed, so kw auto-search works the day it appears.

### Key Flows

- F1. **Weekly happy path**
  - **Trigger:** Planner runs `/meal-planner:week` on/after Wednesday.
  - **Steps:** Fetch both stores → validation gate → commit raw JSON + ranked board → open board seeded with candidates (including the variation slot) → planner iterates/locks across sessions and devices Thu–Sat → explicit confirm → menu + per-store list written → Sunday shop.
  - **Covers:** R6, R8, R9, R10, R11.
- F2. **Next-week retro**
  - **Trigger:** The following `/meal-planner:week`.
  - **Steps:** Infer confirmed = cooked → one override question → append actuals to last week's menu → update meal cards and rotation state → proceed to F1.
  - **Covers:** R12, R13.
- F3. **Adopter onboarding**
  - **Trigger:** Fresh install, first `/meal-planner:week` with no data layout.
  - **Steps:** Scaffold layout → capture ZIP/stores → seed cards (corpus, interview, or empty) → proceed to F1.
  - **Covers:** R3, R4, R5.

```mermaid
flowchart TB
  W["/meal-planner:week (Wed+)"] --> V{flyer data valid?}
  V -->|yes| B[commit raw JSON + ranked board]
  V -->|no| S[rotation + mood, 'flyer suspect' flag]
  B --> O[persistent option board A/B/C]
  S --> O
  O -->|"locks across sessions/devices, Thu-Sat"| C{explicit confirm}
  C --> M[menu + per-store shopping list]
  M --> R["next week: actuals retro -> meal cards"]
  R --> W
```

### Acceptance Examples

- AE1. **Covers R7.** Given the Wednesday fetch returns deals with empty product names for one merchant, when `/meal-planner:week` runs, then the board is built from rotation + mood, carries a visible "flyer data suspect" flag, and no sale price appears anywhere in the draft.
- AE2. **Covers R8, R9.** Given a board drafted Wednesday on iOS with A2 locked, when the planner opens Saturday in Claude Code and says "keep A2, swap A1", then A2 remains locked and addressed as A2, and only A1 regenerates.
- AE3. **Covers R12.** Given last week's menu was confirmed with four dinners, when the next `/meal-planner:week` runs and the planner answers "we skipped the skillet", then last week's menu gains an actuals section marking three cooked and one skipped, and the skillet's card records the skip.
- AE4. **Covers R15, R16.** Given the compound-knowledge plugin is not installed, when the full weekly flow runs, then every step completes standalone and the artifacts land in `docs/knowledge/` and `plans/` shaped for later kw discovery.

### Success Criteria

- Primary: the owner runs the weekly flow 4+ consecutive real weeks.
- Weekend convergence takes under 15 minutes of lock/confirm because ideation happened Wed–Sat.
- At least one adopter installs from GitHub and completes a week against their own data repo.

### Scope Boundaries

**Deferred for later**

- Scheduled tasks / proactive Wednesday push (v1.1, after the command-driven flow is proven; iOS push capability validated then).
- MRP shopping list: ingredient BOM explosion, pantry netting, split-trip savings threshold (ideation idea 2).
- Family voting on a shared board; pantry ledger; merchants beyond Publix and Kroger (merchant set is hardcoded in the vendored script).

**Outside this product's identity**

- Any MCP server or hosted service; recipe-import from external apps; nutrition tracking.

### Dependencies / Assumptions

- Flipp API remains reachable and its documented drift modes (empty names, None prices) are what the validation gate defends against.
- `uv` is installed on the user's machine — a documented README prerequisite (U1's README section includes the install one-liner); every skill invocation shells out via `uv run`.
- kw skills, when present, are installed via Claude Desktop and available across the owner's surfaces, including iOS.
- The planner is the data-repo owner; household verdicts arrive through the planner, not directly.
- `docs/reference/` in this repo is a read-only fixture corpus (real meals, menus, session logs, prior skill attempts) that drives test-first development of every parser, seeder, and board builder — see CLAUDE.md.

---

## Planning Contract

Product Contract preservation: unchanged, except the former "Outstanding Questions — deferred to planning" items are resolved below (KTD4, KTD5, KTD6).

### Key Technical Decisions

- KTD1. **Everything ships as plugin skills; plugin name `meal-planner`.** Claude Code deprecated plugin `commands/` in favor of `skills/`. Three user-facing skills: `/meal-planner:init` (onboarding), `/meal-planner:week` (state-detecting weekly driver), `/meal-planner:confirm` (graduate board → menu + list). Locks/swaps happen conversationally inside `week` via the hermes grammar — no separate lock skill.
- KTD2. **Vendored script is never edited.** `scripts/grocery_deals.py` is copied verbatim from the sibling repo (drop-in updatable); all plugin logic — `config.yml` reading, validation gate, snapshot/board writers — lives in a separate `scripts/meal_deals.py` wrapper. Skills invoke via `${CLAUDE_PLUGIN_ROOT}/scripts/…` with `uv run`. Dependency resolution: the wrapper carries its own PEP 723 header (`requests`, `pyyaml`) — the vendored script's header covers only itself; the repo root `pyproject.toml` (already scaffolded via `uv init`) carries a dev dependency group (`pytest`, `requests`, `pyyaml`) so the `uv run pytest` gate resolves in a clean checkout.
- KTD3. **The data home is the session cwd.** Skills read/write `config.yml`, `meals/`, `menus/`, `boards/`, `deals/`, `docs/knowledge/`, `plans/` relative to the working directory. Phase A: cwd is this plugin repo (data dirs at repo root, which also satisfies kw auto-search paths). Phase B: `git mv` the data dirs into a fresh repo; no code change — the user just runs sessions from the data repo. No pointer config needed.
- KTD4. **File schemas.** Meal cards: `meals/<slug>.md` with YAML frontmatter (`name`, `ingredients` list, `brands`, `last_cooked`, `times_cooked`, `verdicts` log, `variations`, `prices_paid`) + free prose. Boards: `boards/YYYY-MM-DD.md` (Wednesday-keyed) with slots as structured markdown (`A1 … 🔒`), lock state parseable. Deals: `deals/YYYY-MM-DD.json` = list of `Deal.to_dict()`; ranked board `deals/YYYY-MM-DD-board.md`. Menus: keep the hermes `menus/YYYY-MM-DD.md` shape + `## Actuals` section appended at retro.
- KTD5. **Watchlist matching is LLM-judged with persisted corrections.** The watchlist derives from meal-card `ingredients` + `brands` (seeded from the 18 zeroclaw brands). Raw Flipp strings are matched by the model at board-build time; confirmed matches accrete into `deals/ingredients-map.yml` so match precision compounds. No fuzzy-match code in v1.
- KTD6. **`config.yml` at data-home root:** `zip`, `stores` (default `[publix, kroger]`), `week_anchor: wednesday`, `variation_slot: true`. Extensible; unknown keys ignored.
- KTD7. **kw is a runtime-detected enhancement.** Standalone path is the default codepath. When kw skills are available, `week`/`confirm` route stages through them (kw-brainstorm Pipeline Mode seeded with the deal digest; kw-review's data-accuracy reviewer gets the raw Deal JSON; kw-compound saves retro learnings). Invocations run with the data home as cwd (kw writes relative paths).
- KTD8. **No plugin-shipped scheduling.** Platform constraint: plugins cannot declare scheduled tasks. v1.1 ships a documented `/schedule` recipe in the README instead.
- KTD9. **TDD from `docs/reference/` fixtures** (CLAUDE.md mandate). Every parser/seeder/builder gets a failing test against real reference files first; excerpts copied to `tests/fixtures/` cite their source path.

### High-Level Technical Design

```mermaid
flowchart TB
  subgraph plugin [meal-planner plugin - stateless, versioned]
    W["skills: init / week / confirm"]
    WR[scripts/meal_deals.py wrapper]
    GD[scripts/grocery_deals.py vendored]
  end
  subgraph data [data home - session cwd, git repo]
    CF[config.yml]
    MC[meals/ cards]
    BD[boards/ option boards]
    DJ[deals/ snapshots + ranked boards]
    MN[menus/ + Actuals]
    KW[docs/knowledge/ + plans/]
  end
  W --> WR --> GD -->|Flipp API| EXT[(backflipp.wishabi.com)]
  WR -->|reads zip| CF
  WR -->|writes| DJ
  W -->|derive watchlist| MC
  W -->|draft/lock| BD
  W -->|confirm| MN
  W -->|digests, learnings| KW
  KWS[/kw skills, optional/] -.->|detected at runtime| W
```

Directional guidance, authoritative for component boundaries: skills orchestrate, the wrapper owns deterministic logic, the vendored fetcher is a black box, and every arrow into the data subgraph is a plain file write in the cwd.

---

## Output Structure

Phase A layout of this repo (data dirs at root migrate to a separate repo in Phase B):

```text
.claude-plugin/
  plugin.json
  marketplace.json
skills/
  init/SKILL.md
  week/SKILL.md
  confirm/SKILL.md
scripts/
  grocery_deals.py      # vendored verbatim
  meal_deals.py         # wrapper: config, gate, snapshot, board
tests/
  fixtures/             # excerpts copied from docs/reference/, source-cited
  test_meal_deals.py
  test_seeder.py
  test_board.py
  test_rotation.py
pyproject.toml          # dev deps: pytest, requests, pyyaml (uv)
.python-version
config.yml              # data home (Phase A)
meals/  menus/  boards/  deals/  docs/knowledge/  plans/
```

Scope declaration, not a constraint — units may adjust if implementation reveals a better shape.

---

## Implementation Units

### U1. Plugin scaffold and marketplace

- **Goal:** Installable empty plugin: manifest, marketplace file, README with install/quickstart.
- **Requirements:** R1, R2 (partial).
- **Dependencies:** none.
- **Files:** `.claude-plugin/plugin.json`, `.claude-plugin/marketplace.json`, `README.md`.
- **Approach:** `plugin.json` name `meal-planner`; `marketplace.json` lists the plugin with a relative source so `/plugin marketplace add <owner>/<repo>` + `/plugin install meal-planner@<marketplace>` work. README documents the two-repo model and the `/schedule` recipe placeholder (KTD8).
- **Test scenarios:** Test expectation: none — pure manifest/config; verification is the install smoke below.
- **Verification:** `claude plugin install` from the local marketplace succeeds; `/meal-planner:*` skills appear namespaced.

### U2. Vendored fetcher + wrapper (snapshot pipeline)

- **Goal:** Deterministic deal pipeline: config read → fetch both stores → validation gate → committed raw snapshot.
- **Requirements:** R2, R4 (config read), R6 (snapshot half), R7.
- **Dependencies:** U1.
- **Files:** `scripts/grocery_deals.py` (vendored copy), `scripts/meal_deals.py`, `tests/fixtures/deals/*.json`, `tests/test_meal_deals.py`.
- **Approach:** Wrapper exposes `snapshot(zip, stores) -> path` writing `deals/YYYY-MM-DD.json` (Wednesday-keyed date). Validation gate per KTD: non-empty `product_name`s, plausible prices, both merchants present; failure returns a structured `suspect` result, never raises past the CLI boundary. Fixture Deal dicts recorded from a real fetch plus synthetic drift cases mirroring `grocery_deals/CLAUDE.md` symptoms.
- **Execution note:** Test-first; the drift fixtures (empty names, None prices) are written before the gate.
- **Test scenarios:** happy path both stores → snapshot file with N deals; empty product_names → suspect; one merchant missing → suspect; cache reuse (two calls, one fetch) — assert via injected fetch stub; invalid ZIP in config → clear error.
- **Verification:** `uv run pytest tests/test_meal_deals.py` green; manual `uv run scripts/meal_deals.py snapshot` against ZIP 37188 writes a real snapshot.

### U3. Data scaffolder + meal-card seeder (`/meal-planner:init`)

- **Goal:** One-command onboarding: scaffold data layout + `config.yml`, seed meal cards from a corpus, an interview, or empty.
- **Requirements:** R3, R4, R5.
- **Dependencies:** U1.
- **Files:** `skills/init/SKILL.md`, seeder functions in `scripts/meal_deals.py` (KTD2 single-wrapper rule), `tests/fixtures/zeroclaw/*.md`, `tests/test_seeder.py`.
- **Approach:** Scaffolder is idempotent (re-run fills gaps, never overwrites). Seeder parses the zeroclaw corpus: dish list at `memory/2026-04-18.md:53` (33 dishes) plus later additions, brand list (18), preference rules from CONTEXT.md prose; reconciles against `menus/*.md` history — dirty data (the 2026-04-12 false "matched" note) must not crash or fabricate cards.
- **Execution note:** Test-first against the real reference files per CLAUDE.md — the seeder test asserts ≥33 distinct cards from the fixture.
- **Test scenarios:** Covers R5. seed from zeroclaw fixture → ≥33 cards with names/verdicts; preference rules extracted (ground-chicken max 1/week present); dirty menu 2026-04-12 fixture → parsed without card corruption, mismatch logged; empty corpus → scaffold only, no cards; re-run idempotent.
- **Verification:** `uv run pytest tests/test_seeder.py` green; running `/meal-planner:init` in a scratch dir produces the full layout + config.yml.

### U4. Ranked deal board builder

- **Goal:** Turn a raw snapshot + meal cards into `deals/YYYY-MM-DD-board.md` ranked by meals-unlocked × savings × valid_to scarcity × rotation freshness.
- **Requirements:** R6 (board half), R13 (watchlist inputs).
- **Dependencies:** U2, U3.
- **Files:** `scripts/meal_deals.py` (board builder), `deals/ingredients-map.yml` (schema), `tests/test_board.py`.
- **Approach:** Wrapper computes the deterministic parts (scoring arithmetic, board rendering, map lookup); the skill layer performs LLM matching of unmapped Flipp strings and appends confirmed matches to `ingredients-map.yml` (KTD5). Board lists each ranked deal with the meals it unlocks and links the raw JSON for cross-reference.
- **Test scenarios:** mapped-string deal → correct meal linkage and score ordering; unmapped string → surfaced in "needs matching" section, not dropped; deal expiring sooner outranks equal-savings later one; meal cooked last week → its deals' rotation factor drops; empty map file → all deals flow to needs-matching.
- **Verification:** `uv run pytest tests/test_board.py` green; board renders with real snapshot data.

### U5. `/meal-planner:week` — weekly driver and option board

- **Goal:** The state-detecting weekly skill: new week → snapshot + board + drafted options; open week → resume board with locks intact.
- **Requirements:** R6, R8, R9, R10 (slot presence).
- **Dependencies:** U2, U3, U4.
- **Files:** `skills/week/SKILL.md`, `tests/test_rotation.py` (rotation guard), golden scenarios in the skill's references.
- **Approach:** Skill encodes the hermes grammar (A/B/C options, stable addresses, 🔒 partial locks, explicit-confirm-only) but persists every draft revision to `boards/YYYY-MM-DD.md`. Drafting context: ranked board + rotation guard output (computed from cards) + preference rules + one variation slot ("liked meal × sale item"). Wednesday-keyed week detection from config anchor.
- **Execution note:** Rotation guard is code, test-first; the lock grammar is skill prose validated by golden scenarios ("keep A2, swap A1" → only A1 regenerates).
- **Test scenarios:** Covers AE2. lock persistence across simulated sessions (board file round-trip); rotation guard excludes meal cooked < N weeks from menus fixture series; Covers F1. new-week detection Wednesday boundary; variation slot present exactly once per draft.
- **Verification:** `uv run pytest tests/test_rotation.py` green; scripted golden-scenario walkthrough of the lock grammar reads correctly against a fixture board.

### U6. `/meal-planner:confirm` — menu, shopping list, forecast

- **Goal:** Graduate a fully-locked board into `menus/YYYY-MM-DD.md` + per-store grouped shopping list + receipt forecast.
- **Requirements:** R11, R14 (forecast half).
- **Dependencies:** U5.
- **Files:** `skills/confirm/SKILL.md`, wrapper list/forecast functions in `scripts/meal_deals.py`, `tests/test_meal_deals.py` (extend).
- **Approach:** Menu keeps the hermes file shape (canonical meal names matched to cards) plus a Shopping section grouped Publix/Kroger from the ranked board's store assignments, and a Forecast line (projected total/savings from Deal price fields). Explicit-confirm rule enforced by the skill.
- **Test scenarios:** locked board → menu file with 4 dinners + sides; list groups items under the cheaper store; forecast sums sale_price with savings delta; unlocked slots present → confirm refuses.
- **Verification:** pytest green; end-to-end fixture run produces a menu a human can shop from.

### U7. Actuals retro, card updates, variation promotion

- **Goal:** Close the loop: next week's kickoff captures actuals, updates cards, promotes/backs off variations, records the real receipt total.
- **Requirements:** R12, R13, R10 (promotion), R14 (actuals half).
- **Dependencies:** U5, U6.
- **Files:** `skills/week/SKILL.md` (retro step), wrapper card-update functions, `tests/test_seeder.py` (extend card mutation tests).
- **Approach:** Retro fires only when last week's menu lacks `## Actuals`: infer confirmed = cooked, ask exactly one override question, append Actuals, update each card (`last_cooked`, `times_cooked`, verdicts). Cooked+liked variation → new card via promotion; rejected twice → back-off flag. Receipt total prompt is skippable.
- **Test scenarios:** Covers AE3. override "skipped the skillet" → 3 cooked / 1 skipped recorded, card not advanced; default path → all four cards advanced; variation liked → new canonical card with provenance; variation rejected twice → back-off flag set; receipt total recorded → forecast delta stored.
- **Verification:** pytest green; two-week fixture cycle shows cards accumulating history.

### U8. kw routing layer

- **Goal:** Detect kw skills and route weekly stages through them; standalone path untouched.
- **Requirements:** R15, R16.
- **Dependencies:** U5, U6, U7.
- **Files:** `skills/week/SKILL.md`, `skills/confirm/SKILL.md` (routing sections), README (kw section).
- **Approach:** Detection = kw skills present in the session's available skills. Routing per KTD7: kw-brainstorm Pipeline Mode seeded with deal digest; kw-review data-accuracy pass given the raw Deal JSON before confirm; kw-compound saves retro learnings to `docs/knowledge/`. Standalone path already writes kw-native paths (R16), so this unit adds invocation glue only.
- **Test scenarios:** Covers AE4. kw absent → full flow completes standalone (golden scenario); kw present → each stage's context payload documented and passed (scenario walkthrough; no automated harness for cross-skill invocation in v1 — noted limitation).
- **Verification:** Manual walkthrough both modes; README documents the enhancement contract.

---

## Verification Contract

| Gate | Command / check | Applies to |
|---|---|---|
| Unit tests | `uv run pytest` (root) | U2-U7, every PR |
| Fixture integrity | tests only read `tests/fixtures/`; `docs/reference/` untouched (`git status` clean under `docs/reference/`) | all units |
| Install smoke | `/plugin marketplace add` + `/plugin install meal-planner@…` from a scratch session | U1, release |
| Live smoke | `/meal-planner:week` against ZIP 37188 produces snapshot + board with both merchants (or a suspect flag) | U5, release |
| Golden scenarios | lock-grammar and retro walkthroughs read correctly against fixture boards | U5, U7, U8 |

## Definition of Done

- All eight units landed in dependency order; `uv run pytest` green.
- A full fixture week runs end-to-end: init → week → locks → confirm → next-week retro, files accumulating as specified.
- One real week executed by the owner (live fetch, real menu, real shop) — the retention clock starts.
- README covers install, init, weekly flow, kw enhancement, and the `/schedule` recipe.
- `docs/reference/` untouched; no MCP anywhere; vendored `grocery_deals.py` byte-identical to upstream.
- Abandoned experiments and dead-end code removed before declaring done.
