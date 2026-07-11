# grocery_deals MCP Server Setup

## Location
`~/projects/grocery_deals/grocery_deals_mcp.py`

## Hermes config.yaml

Add under `mcp_servers:` section:

```yaml
mcp_servers:
  grocery_deals:
    transport: stdio
    command: /Users/kevinold/projects/grocery_deals/grocery_deals_mcp.py
    args: []
    env: {}
```

**Alternative** (if uv not on PATH in launchd):
```yaml
mcp_servers:
  grocery_deals:
    transport: stdio
    command: /opt/homebrew/bin/uv
    args:
      - run
      - --script
      - /Users/kevinold/projects/grocery_deals/grocery_deals_mcp.py
    env: {}
```

## Tools exposed

- `grocery_deals_publix_deals(zip_code, query=None, only_on_sale=False, hydrate=False)`
- `grocery_deals_kroger_deals(zip_code, query=None, only_on_sale=False, hydrate=False)`
- `grocery_deals_search_deals(query, zip_code, only_on_sale=True)`

## How it works

- **Backend**: Flipp API (backflipp.wishabi.com) — no credentials needed
- **Cache**: 6-hour TTL at `~/.cache/grocery_deals/`
- **Dependencies**: PEP 723 inline, uv auto-provisions (requests, mcp)
- **ZIP code**: 37188 (Kevin's location)

## Restart after config change

```bash
hermes restart  # or restart the gateway however it's managed
```

## Test

```
hermes chat
> What chicken deals are at ZIP 37188 this week?
```

Should invoke `grocery_deals_search_deals` or both retailer-specific tools.
