# Workspace Structure Migration (zeroclaw → Hermes)

## Source location
`~/.zeroclaw/workspace/projects/meal-planning/`

## Target location
`~/projects/meal-planning/`

## Files to copy

```bash
# Create structure
mkdir -p ~/projects/meal-planning/menus

# Copy core files
cp ~/.zeroclaw/workspace/projects/meal-planning/CONTEXT.md ~/projects/meal-planning/
cp ~/.zeroclaw/workspace/projects/meal-planning/MEALS.md ~/projects/meal-planning/
cp ~/.zeroclaw/workspace/projects/meal-planning/SIDES.md ~/projects/meal-planning/
cp ~/.zeroclaw/workspace/projects/meal-planning/TOOLS.md ~/projects/meal-planning/

# Copy past menus
cp ~/.zeroclaw/workspace/projects/meal-planning/menus/*.md ~/projects/meal-planning/menus/
```

## Key files

- **CONTEXT.md** — Preferences, goals, rotation logic (authoritative for user prefs)
- **MEALS.md** — Canonical meal names for rotation tracking
- **SIDES.md** — Canonical side names for pairing recommendations
- **TOOLS.md** — Tool reference (legacy, points to grocery_deals tools)
- **menus/YYYY-MM-DD.md** — Confirmed weekly menus (Sunday-start weeks)

## PARA structure

The zeroclaw workspace followed PARA (Projects/Areas/Resources/Archive):
- `projects/meal-planning/` — active meal planning project
- `areas/`, `people/`, `daily/`, `meetings/` — other PARA zones

Hermes uses the user's home directory directly. The meal-planning project lives at `~/projects/meal-planning/` (outside `~/.hermes/`).

## Migration status check

If `~/projects/meal-planning/CONTEXT.md` doesn't exist, the workspace hasn't been copied yet. Run the commands above before first meal planning session.
