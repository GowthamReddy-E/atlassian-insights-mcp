"""Configuration loaded from environment variables (or a .env file).

Shared settings use the `ATLASSIAN_` prefix, product settings `CONFLUENCE_` / `JIRA_`. Either
product may be left unconfigured; its tools are then not registered.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

import httpx
from pydantic import SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

Product = Literal["confluence", "jira"]


class BearerAuth(httpx.Auth):
    """Personal Access Token auth (Confluence / Jira Data Center)."""

    def __init__(self, token: str) -> None:
        self._token = token

    def auth_flow(self, request: httpx.Request):
        request.headers["Authorization"] = f"Bearer {self._token}"
        yield request


def space_key(key: str) -> str:
    """Normalize a Confluence space key: global keys are upper case (ENG); personal space keys
    (`~` + account id or username, e.g. `~5f1a2b3c...`) are case-sensitive and kept as is."""
    key = (key or "").strip()
    return key if key.startswith("~") else key.upper()


def _csv(value: str) -> list[str]:
    return [x.strip() for x in value.split(",") if x.strip()]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # "cloud" (*.atlassian.net) or "datacenter" (self-hosted Server / Data Center).
    atlassian_deployment: Literal["cloud", "datacenter"] = "cloud"
    # Cloud: account email + API token (Basic auth), shared by Confluence and Jira.
    # Data Center: username + password also works here, but prefer the *_TOKEN PATs below.
    atlassian_email: str | None = None
    atlassian_api_token: SecretStr | None = None

    confluence_url: str | None = None  # e.g. https://acme.atlassian.net/wiki
    confluence_token: SecretStr | None = None  # Data Center Personal Access Token (Bearer)
    jira_url: str | None = None  # e.g. https://acme.atlassian.net
    jira_token: SecretStr | None = None  # Data Center Personal Access Token (Bearer)

    # When true, tools that change Confluence or Jira are not registered at all.
    atlassian_read_only: bool = False
    # Comma-separated tool groups and/or presets, e.g. "writer" or "jira_issues,jira_search".
    atlassian_toolsets: str = ""
    # Write allow-lists (comma-separated keys). Empty = any space / project the account can edit.
    confluence_allowed_spaces: str = ""
    jira_allowed_projects: str = ""
    confluence_default_space: str | None = None
    jira_default_project: str | None = None

    atlassian_timeout: float = 30.0
    atlassian_verify_ssl: bool = True
    atlassian_ca_bundle: Path | None = None
    # Audit log (JSON lines) of every tool call that writes. "off" disables the file.
    atlassian_audit_log: str = "~/.atlassian-insights-mcp/audit.jsonl"

    @model_validator(mode="after")
    def _check(self) -> Settings:
        if not self.products:
            raise ValueError("Set CONFLUENCE_URL and/or JIRA_URL.")
        if bool(self.atlassian_email) != bool(self._secret(self.atlassian_api_token)):
            raise ValueError("Set both ATLASSIAN_EMAIL and ATLASSIAN_API_TOKEN, or neither.")
        for product in self.products:
            if self.auth_for(product) is None:
                raise ValueError(
                    f"No credentials for {product}: set ATLASSIAN_EMAIL + ATLASSIAN_API_TOKEN "
                    f"(Cloud) or {product.upper()}_TOKEN (Data Center PAT)."
                )
        from atlassian_insights_mcp.tools import PRESETS, TOOLSETS  # avoid import cycle

        unknown = set(self.toolset_list) - set(TOOLSETS)
        if unknown:
            raise ValueError(
                f"Unknown ATLASSIAN_TOOLSETS {sorted(unknown)}; groups: {', '.join(TOOLSETS)}; "
                f"presets: {', '.join(PRESETS)}"
            )
        if self.atlassian_ca_bundle is not None and not self.atlassian_ca_bundle.is_file():
            raise ValueError(f"ATLASSIAN_CA_BUNDLE file not found: {self.atlassian_ca_bundle}")
        return self

    @staticmethod
    def _secret(value: SecretStr | None) -> str:
        return value.get_secret_value() if value else ""

    @property
    def is_cloud(self) -> bool:
        return self.atlassian_deployment == "cloud"

    @property
    def products(self) -> list[Product]:
        out: list[Product] = []
        if self.confluence_url:
            out.append("confluence")
        if self.jira_url:
            out.append("jira")
        return out

    def url_for(self, product: Product) -> str:
        url = self.confluence_url if product == "confluence" else self.jira_url
        return (url or "").rstrip("/")

    def auth_for(self, product: Product) -> httpx.Auth | None:
        token = self._secret(self.confluence_token if product == "confluence" else self.jira_token)
        if token:
            return BearerAuth(token)
        if self.atlassian_email and self._secret(self.atlassian_api_token):
            return httpx.BasicAuth(self.atlassian_email, self._secret(self.atlassian_api_token))
        return None

    @property
    def allowed_spaces(self) -> set[str]:
        return {space_key(s) for s in _csv(self.confluence_allowed_spaces)}

    @property
    def allowed_projects(self) -> set[str]:
        return {p.upper() for p in _csv(self.jira_allowed_projects)}

    @property
    def toolset_list(self) -> list[str]:
        """Selected tool groups with presets expanded (empty list = all groups)."""
        from atlassian_insights_mcp.tools import expand_toolsets  # avoid import cycle

        return expand_toolsets([x.lower() for x in _csv(self.atlassian_toolsets)])


@lru_cache
def get_settings() -> Settings:
    return Settings()
