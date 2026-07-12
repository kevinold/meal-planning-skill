# meal-planner

A Claude Code plugin that turns this week's Publix and Kroger deals plus a
markdown meal-memory repo into a converged weekly menu and shopping list —
so Sunday shopping stops being a scramble.

It fetches the current sales, ranks them against the meals you actually like,
drafts dinner options you lock in across the week, and writes a menu and a
per-store shopping list when you confirm. Meal history, preferences, and price
snapshots accumulate as plain markdown you own.

## Two repos

The plugin ships **behavior**; your **data** lives in a separate git repo you
control.

- **Plugin repo** (this one) — skills, the vendored deal-fetch script, no state.
  Install and update it from GitHub; it never holds your meals.
- **Data repo** — your `config.yml`, `meals/`, `menus/`, `boards/`, `deals/`,
  and any `docs/knowledge/` learnings. Run Claude Code sessions from this repo;
  everything the plugin reads and writes is relative to the working directory.

You point the plugin at your data repo simply by running sessions from it. During
early development the two can share one repo; the layout is designed so splitting
them later is a `git mv`, not a rewrite.

## Prerequisites

- **[uv](https://docs.astral.sh/uv/)** — every skill shells out through `uv run`
  to invoke the deal-fetch scripts. Install it once:

  ```bash
  curl -LsSf https://astral.sh/uv/install.sh | sh
  ```

## Install

```
/plugin marketplace add kevinold/meal-planning-skill
/plugin install meal-planner@meal-planner-marketplace
```

Then, from your data repo:

```
/meal-planner:init
```

`init` scaffolds the data layout, writes `config.yml` (your ZIP code and stores),
and seeds meal cards — from an existing corpus if you have one, a short interview
otherwise, or empty.

## Weekly flow

New deals drop Wednesday; you shop Sunday. The plugin is command-driven — run it
whenever suits you between the two:

1. `/meal-planner:week` — fetches both stores, ranks the deals against your meal
   cards, and drafts dinner options (A/B/C). Run it Wednesday-ish. Re-run any day
   to resume: lock the options you like ("keep A2, swap A1"), and the board
   persists across sessions and devices.
2. `/meal-planner:confirm` — once your options are locked, writes the week's
   menu and a per-store shopping list with a projected total.
3. Next week's `/meal-planner:week` opens with a quick retro — what you actually
   cooked feeds back into your meal cards, so the plan gets smarter every week.

## Memory (mnemosyne)

The committed markdown **is** the memory — almanac entries
(`docs/knowledge/almanac/`) are the episodic summaries, the live week's board
is working memory. [mnemosyne](https://github.com/mnemosyne-oss/mnemosyne)
provides the recall layer on top: `memory-reindex` derives a SQLite FTS index
at `.mnemosyne/` (gitignored) from that markdown, and `memory-recall "<query>"`
searches *all* history — old vetoes, how a meal actually went — beyond the
3-week almanac window the week skill reads by default.

Because the index is derived, it rebuilds identically anywhere you clone the
data repo — Claude Code desktop or a [cloud
sandbox](https://platform.claude.com/docs/en/managed-agents/cloud-sandboxes-reference).
No MCP server, no daemon: it's a library call inside `meal_deals.py`. One
caveat for sandboxes: the first `uv run` needs network enabled to fetch the
`mnemosyne-memory` dependency; recall degrades gracefully (skills continue
standalone) if it can't.

## Knowledge-work enhancement (optional)

If the compound-knowledge `kw` skills are installed, the weekly flow routes
three of its stages through them for a compounding knowledge layer. **Detection
is runtime:** the skills check whether the `kw` skills are available in the
session and route through them only if so. The plugin works fully without them —
kw is a detected enhancement, never a requirement, and the standalone path is
the default codepath.

kw runs with your **data repo as the working directory**, so everything it
writes (plans, knowledge) lands in kw-native paths your data repo already uses.

| Stage | kw skill | What it's given | What it adds |
|-------|----------|-----------------|--------------|
| Draft options (`week`) | `kw-brainstorm` (Pipeline Mode) | the committed deal digest for the week | wider, knowledge-grounded option ideas |
| Pressure-test (`week`) | `kw-confidence` | the drafted options | flags weak assumptions before you lock |
| Pre-confirm check (`confirm`) | `kw-review` (data-accuracy reviewer) | the raw `deals/<week>.json` | verifies BOGO/sale claims against cached data |
| Retro (`confirm`) | `kw-compound` | the week's actuals | saves learnings to `docs/knowledge/` |

Because the standalone path already writes kw-native paths, enabling kw adds
invocation glue only — nothing about your data layout changes.

> **v1 limitation:** cross-skill invocation isn't covered by an automated test
> harness. The routing contract above is validated by manual walkthrough in both
> modes; the standalone flow is fully tested.

## Scheduling (planned, v1.1)

Claude Code plugins can't ship scheduled tasks, so v1 is command-driven. To have
the Wednesday fetch run automatically, set up a recurring task yourself:

> _v1.1 will document a `/schedule` recipe here that pre-runs the Wednesday
> fetch so `/meal-planner:week` opens instantly._
