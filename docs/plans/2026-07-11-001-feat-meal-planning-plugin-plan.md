---
title: Meal Planning Plugin - Plan
type: feat
date: 2026-07-11
topic: meal-planning-plugin
artifact_contract: ce-unified-plan/v1
artifact_readiness: requirements-only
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

A plugin anyone can install from GitHub and point at their own data repo: vendored deal-fetch scripts, a command-driven weekly flow (`/meals:week` → iterate/lock → confirm → menu + per-store shopping list), meal cards and persistent option boards as markdown memory, weekly deal snapshots kept from week 1, and a variation slot that grows the meal database. kw skills upgrade the flow when installed; the plugin works fully without them.

### Problem Frame

Deals refresh Wednesday; shopping happens Sunday. Today the planning happens in a Sunday-morning scramble against the Publix flyer, and two prior skill attempts (hermes, openclaw) failed at the memory layer: drafts lived only in chat so multi-day convergence was impossible, outcome logging stalled in production (`reference/meal-planning/DINNER_LOG.md` holds one entry: `[Pending User Input]`), and the meal list drifted from reality (`reference/meal-planning/menus/2026-04-12.md` claims all meals matched MEALS.md; none do). Meanwhile no existing tool couples live sale data to generative meal planning — the external research found that gap open across the market.

### Key Decisions

- **Plugin + per-user data repo, distributed via GitHub.** The plugin ships behavior and holds no state; each user points it at their own data repo. The two-repo split is the multi-user distribution model, not friction to design away. Kevin iterates Phase A in a single repo (data scaffolding inside the plugin repo, migration-ready layout), then extracts the data repo in Phase B.
- **Command-driven v1, no schedules.** The user runs `/meals:week` Wednesday-ish; scheduling is v1.1 once the flow is proven. Fewer moving parts for adopters.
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
- R5. Onboarding seeds meal cards: from an existing corpus when present (Kevin: the ~35 meals, 18 tracked brands, and preference rules in `reference/zeroclaw-memory/`), otherwise from a short intake interview; empty start is allowed.

**Weekly flow**

- R6. `/meals:week` fetches both stores, runs a validation gate (non-empty names, plausible prices, both merchants present), and commits two artifacts: the raw deal snapshot (`deals/YYYY-MM-DD.json`, kept for cross-reference) and a ranked deal board diffing deals against the meal-card ingredient watchlist.
- R7. When the validation gate fails, the week proceeds from rotation + mood with a visible "flyer data suspect" flag — never invented sale claims.
- R8. Option drafting uses the hermes interaction grammar: Options A/B/C with stable slot addresses, partial locks, and explicit-confirmation-only.
- R9. The option board persists as a file and any session on any device resumes it exactly (locks intact).
- R10. Each weekly draft reserves one variation slot: a riff on a liked meal keyed to an actual sale item; a variation cooked and liked is promoted to a canonical meal card, and repeated rejection backs the slot off.
- R11. Confirmation writes the week's menu file and a basic per-store grouped shopping list.
- R12. The next `/meals:week` opens with an actuals retro: it infers confirmed = cooked, asks one override question, and appends actuals (cooked/skipped/substituted, verdicts) to last week's menu.

**Memory and data**

- R13. Meal history lives as per-meal cards (last-cooked dates, prices paid, variations, verdicts, ingredients); rotation constraints are computed from cards, not re-read from prose.
- R14. Weekly deal snapshots accumulate from week 1; confirmed menus carry a projected total/savings, and the planner can record the real receipt total to close the loop.

**kw integration**

- R15. When kw skills are detected, the weekly flow routes its stages through them — kw-brainstorm (Pipeline Mode) seeded with the deal digest, kw-confidence for open slots, kw-plan + kw-review before confirmation (the data-accuracy reviewer receives the cached Deal JSON to verify sale claims), kw-work for the shop, kw-compound for retro learnings — invoked with the data repo as working directory.
- R16. Artifacts are written to kw-native paths (`docs/knowledge/`, `plans/`) with keyword-rich names whether or not kw is installed, so kw auto-search works the day it appears.

### Key Flows

- F1. **Weekly happy path**
  - **Trigger:** Planner runs `/meals:week` on/after Wednesday.
  - **Steps:** Fetch both stores → validation gate → commit raw JSON + ranked board → open board seeded with candidates (including the variation slot) → planner iterates/locks across sessions and devices Thu–Sat → explicit confirm → menu + per-store list written → Sunday shop.
  - **Covers:** R6, R8, R9, R10, R11.
- F2. **Next-week retro**
  - **Trigger:** The following `/meals:week`.
  - **Steps:** Infer confirmed = cooked → one override question → append actuals to last week's menu → update meal cards and rotation state → proceed to F1.
  - **Covers:** R12, R13.
- F3. **Adopter onboarding**
  - **Trigger:** Fresh install, first `/meals:week` with no data layout.
  - **Steps:** Scaffold layout → capture ZIP/stores → seed cards (corpus, interview, or empty) → proceed to F1.
  - **Covers:** R3, R4, R5.

```mermaid
flowchart TB
  W["/meals:week (Wed+)"] --> V{flyer data valid?}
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

- AE1. **Covers R7.** Given the Wednesday fetch returns deals with empty product names for one merchant, when `/meals:week` runs, then the board is built from rotation + mood, carries a visible "flyer data suspect" flag, and no sale price appears anywhere in the draft.
- AE2. **Covers R8, R9.** Given a board drafted Wednesday on iOS with A2 locked, when the planner opens Saturday in Claude Code and says "keep A2, swap A1", then A2 remains locked and addressed as A2, and only A1 regenerates.
- AE3. **Covers R12.** Given last week's menu was confirmed with four dinners, when the next `/meals:week` runs and the planner answers "we skipped the skillet", then last week's menu gains an actuals section marking three cooked and one skipped, and the skillet's card records the skip.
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
- kw skills, when present, are installed via Claude Desktop and available across the owner's surfaces, including iOS.
- The planner is the data-repo owner; household verdicts arrive through the planner, not directly.
- `reference/` in this repo is a read-only fixture corpus (real meals, menus, session logs, prior skill attempts) that drives test-first development of every parser, seeder, and board builder — see CLAUDE.md.

### Outstanding Questions

**Deferred to planning**

- Watchlist matching mechanics: LLM-judged per week vs a persisted raw-string→ingredient mapping that accretes corrections.
- Board/menu/card file schemas and command naming (`/meals:week`, `/meals:lock`, `/meals:confirm` vs a single state-detecting command).
- Remaining `config.yml` fields beyond ZIP/stores, and where the plugin's pointer to the data repo lives for Phase B.
