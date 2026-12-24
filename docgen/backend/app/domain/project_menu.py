"""What the menu of a project offers. An administrator of the organisation switches items off for each project (Workspace.menu_off).

This is about what people see, not about what they may do: that is app/roles.py. An item that is off is hidden for everybody, also for administrators."""
from __future__ import annotations

ITEMS: list[tuple[str, str, str]] = [
    ("pipeline", "Pipeline", "The 19 steps from Jira to published documents"),
    ("library", "Features and documents", "The list of features, and creating and editing their documents"),
    ("docs", "Docs site", "The documentation site inside the app. The public site is not affected"),
    ("gap", "GAP analysis", "The page at the end of the pipeline steps"),
    ("manual", "User Manual and Gap Analysis with Playwright", "The page at the end of the pipeline steps"),
    ("continuous", "Continuous documentation", "Change impact, update proposals, drift and contract checks, knowledge graph (end of the pipeline steps)"),
    ("requirements", "Requirement Intelligence", "Requirement runs (BRD, PRD, FRS) and meetings: notes become requirement lines and open questions"),
    ("delivery", "Delivery", "Delivery intelligence: work, decisions, workflows and data health (app/delivery)"),
    ("settings", "Settings", "The settings of the project"),
]
# The tabs of Delivery Intelligence that can be hidden one by one, in the order of the menu (frontend/src/delivery/DeliveryPage.tsx DELIVERY_TABS).
# Overview and Settings always stay: Overview is where the part opens, Settings is where its modules are switched on.
TABS: list[tuple[str, str]] = [
    ("requirements", "Requirements"), ("work", "Work"), ("plan", "Plan"), ("team", "Team"), ("engineering", "Engineering Intelligence"),
    ("quality", "Quality and testing"), ("devops", "DevOps and release"), ("operations", "Production and incidents"), ("agile", "Agile process"),
    ("reports", "Reports"), ("meetings", "Meetings"), ("decisions", "Decisions"), ("workflows", "Workflows"), ("finance", "Finance"), ("import", "Import"),
]
TAB_KEYS = [f"delivery.{k}" for k, _ in TABS]
KEYS = [k for k, _, _ in ITEMS]
ALL_KEYS = KEYS + TAB_KEYS
INSIDE = {"gap": "pipeline", "manual": "pipeline", "continuous": "pipeline"}       # they are opened from there


def whole(off) -> list[str]:
    return [k for k in ALL_KEYS if k in set(off or ())]
