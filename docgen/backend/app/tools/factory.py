"""Builds the tool registry from settings: live adapters when credentials exist and mocks are off, otherwise labelled mocks."""
from __future__ import annotations

import logging

from app.cache import CacheBackend
from app.config import Settings
from app.tools.base import ToolRegistry
from app.tools.confluence import ConfluenceIntegration
from app.tools import delivery_connectors as dc
from app.tools.github import GitHubIntegration
from app.tools.http import HttpClient
from app.tools.jira import JiraIntegration
from app.tools.mock import MockIntegration
from app.tools.postman import PostmanIntegration
from app.tools.ticket_tool import TicketToolIntegration

SUPPORTED_INTEGRATIONS = ["jira", "confluence", "github", "postman"]


def _live(name: str, s: Settings):
    if name == "jira" and s.jira_base_url and s.jira_email and s.jira_api_token:
        return JiraIntegration(s.jira_base_url, s.jira_email, s.jira_api_token)
    if name == "confluence" and s.confluence_base_url and s.confluence_email and s.confluence_api_token:
        return ConfluenceIntegration(s.confluence_base_url, s.confluence_email, s.confluence_api_token)
    if name == "github" and s.github_token:
        return GitHubIntegration(s.github_token)
    if name == "postman" and s.postman_api_key:
        return PostmanIntegration(s.postman_api_key)
    return None


# Specs are shared so mock and live adapters expose an identical tool surface.
_SPEC_SOURCES = {
    "jira": lambda: JiraIntegration("https://example.invalid", "x", "x").tools(),
    "confluence": lambda: ConfluenceIntegration("https://example.invalid", "x", "x").tools(),
    "github": lambda: GitHubIntegration("x").tools(),
    "postman": lambda: PostmanIntegration("x").tools(),
}


async def _public(url: str) -> None:
    from app.domain.swagger import check_address
    if not url.startswith("https://"):
        raise ValueError("The address must start with https://.")
    await check_address(url, instead=" Use an address that is reachable from the internet.", setting=None)


def _guarded(integration, s: Settings):
    """An address that an organisation entered itself must not lead into the network of the server."""
    if s.public_hosts_only:
        for client in vars(integration).values():
            if isinstance(client, HttpClient):
                client.check = _public
    return integration


def build_tool_registry(s: Settings, cache: CacheBackend) -> ToolRegistry:
    reg = ToolRegistry(cache)
    for name in SUPPORTED_INTEGRATIONS:
        live = None if s.use_mock_integrations else _live(name, s)
        if live is not None:
            reg.register(_guarded(live, s))
        else:
            reason = "USE_MOCK_INTEGRATIONS=true" if s.use_mock_integrations else "credentials not configured"
            reg.register(MockIntegration(name, reason, [t.spec for t in _SPEC_SOURCES[name]()]))
    for name in dc.DELIVERY_CONNECTORS:      # read-only sources of delivery intelligence, not sources of a documentation run
        live = None if s.use_mock_integrations else dc.live(name, s)
        if live is not None:
            reg.register(_guarded(live, s))
        else:
            reason = "USE_MOCK_INTEGRATIONS=true" if s.use_mock_integrations else "credentials not configured"
            reg.register(MockIntegration(name, reason, [t.spec for t in dc.SPECS[name]()]))
    from app.tools import engineering
    for name, e in engineering.load().items():      # phase 7: code hosts, scanners, monitoring, CI systems that start test suites
        live = None if s.use_mock_integrations else e.live(s)
        if live is not None:
            reg.register(_guarded(live, s))
        else:
            reason = "USE_MOCK_INTEGRATIONS=true" if s.use_mock_integrations else "credentials not configured"
            reg.register(MockIntegration(name, reason, [t.spec for t in e.specs()]))
    if s.ticket_tool_url:       # optional, and no source of a run, so it is not among the supported integrations
        try:
            other = TicketToolIntegration(s.ticket_tool_name, s.ticket_tool_url, s.ticket_tool_header, s.ticket_tool_token, s.ticket_tool_body, s.ticket_tool_key, s.ticket_tool_link)
        except ValueError as e:         # the rest of the app works without it
            logging.getLogger("docgen").error("The other ticketing tool is left out: TICKET_TOOL_BODY cannot be used (%s)", e)
            return reg
        reg.register(MockIntegration(other.name, "USE_MOCK_INTEGRATIONS=true", [t.spec for t in other.tools()]) if s.use_mock_integrations else _guarded(other, s))
    return reg
