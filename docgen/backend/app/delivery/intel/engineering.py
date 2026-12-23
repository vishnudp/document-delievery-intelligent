"""Engineering Intelligence: what the actual engineering work shows, next to what Delivery Intelligence plans and the Documentation
Pipeline describes. Five areas (insights.GROUPS); the insights written earlier are placed in them by insights.GROUP_OF.

    A. repository    eng_repo.py          story-to-code evidence (branch → commits → PR → review → merge) from GitHub, GitLab, Bitbucket,
                                          repository activity, files changed per feature, cross-repository dependencies
    B. review        eng_repo.py          (with code_review, tech_debt, security_intelligence) SonarQube analysis of pull requests,
                                          quality and security findings in the services a pull request touches
    C. assist        eng_assist.py        development assistance: a brief for an assigned story, drafts by a local model only
    D. tests         eng_tests.py         test automation intelligence: reports of Playwright, Cypress, Selenium, Newman, JMeter, BrowserStack
    E. productivity  eng_productivity.py  cycle times, review delays, rework, build failures, defect introduction: the process, never a person

Each module registers its insights and routes when imported; a module not written yet does not stop the others.
"""
from __future__ import annotations

import importlib
import logging

log = logging.getLogger("docgen.delivery.intel.engineering")

for _name in ("eng_repo", "eng_assist", "eng_tests", "eng_productivity"):
    try:
        importlib.import_module(f"app.delivery.intel.{_name}")
    except ModuleNotFoundError as e:
        if e.name != f"app.delivery.intel.{_name}":
            raise
        log.info("engineering area %s is not installed", _name)
