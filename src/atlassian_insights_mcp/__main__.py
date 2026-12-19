"""Entry point: `python -m atlassian_insights_mcp` or the `atlassian-insights-mcp` script."""

from atlassian_insights_mcp.server import create_server


def main() -> None:
    create_server().run()  # stdio transport by default


if __name__ == "__main__":
    main()
