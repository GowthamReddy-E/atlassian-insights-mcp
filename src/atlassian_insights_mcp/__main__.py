"""Entry point: `python -m atlassian_insights_mcp` or the `atlassian-insights-mcp` script."""

from __future__ import annotations

import sys

from pydantic import ValidationError

DOCS = "https://github.com/GowthamReddy-E/atlassian-insights-mcp/blob/atlassian-mcp-main/docs/auth.md"


def config_error_message(err: ValidationError) -> str:
    """One readable line per problem instead of a pydantic traceback (MCP clients show stderr)."""
    lines = []
    for e in err.errors():
        msg = str(e.get("msg", "")).removeprefix("Value error, ")
        field = ".".join(str(x) for x in e.get("loc", ()) if x)
        lines.append(f"  - {field.upper() + ': ' if field else ''}{msg}")
    return ("atlassian-insights-mcp: configuration error\n" + "\n".join(lines) +
            f"\nSee {DOCS}")


def main() -> None:
    from atlassian_insights_mcp.config import get_settings
    from atlassian_insights_mcp.server import create_server

    try:
        settings = get_settings()
    except ValidationError as e:
        print(config_error_message(e), file=sys.stderr)
        sys.exit(2)
    create_server(settings).run()  # stdio transport by default


if __name__ == "__main__":
    main()
