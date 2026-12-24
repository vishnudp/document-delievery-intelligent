"""Integrations of the engineering and operations insights (phase 7): code hosts, scanners, monitoring and incident tools, and the
CI systems that start test suites. Each group writes its own file (app/tools/eng_<group>.py) and adds its integrations here with `add`;
the tool registry (app/tools/factory.py) then registers each one live when its credentials exist, otherwise as a labelled mock that
answers with the group's fixed demonstration data, exactly like the other connectors.
"""
from __future__ import annotations

import importlib
import logging
from dataclasses import dataclass
from typing import Any, Callable

log = logging.getLogger("docgen.tools.engineering")


@dataclass(frozen=True)
class Engineering:
    name: str                                     # integration name
    live: Callable[[Any], Any]                    # (settings) -> Integration, or None without credentials
    specs: Callable[[], list]                     # () -> the tools (for the spec of the mock)
    fixtures: dict[str, Callable[[dict], Any]]    # tool name -> (arguments) -> demonstration data


INTEGRATIONS: dict[str, Engineering] = {}


def add(e: Engineering) -> Engineering:
    from app.tools import mock
    INTEGRATIONS[e.name] = e
    mock.FIXTURES.update(e.fixtures)
    return e


def load() -> dict[str, Engineering]:
    for g in ("eng_code", "eng_pipeline", "eng_operations", "eng_repos", "eng_tests", "devops_registry", "devops_k8s", "devops_flags", "prod_observability", "prod_incidents", "prod_defects", "qa_management", "design"):
        try:
            importlib.import_module(f"app.tools.{g}")
        except ModuleNotFoundError as err:
            if err.name != f"app.tools.{g}":
                raise
    return INTEGRATIONS
