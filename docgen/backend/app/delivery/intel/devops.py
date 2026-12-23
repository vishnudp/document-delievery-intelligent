"""DevOps and release intelligence: its own tab ("devops"), with its own integrations and records, apart from QA.

    build        cicd_intelligence (pipeline_cicd.py) and devops_builds.py       build history, success, duration, artifacts,
                                                                                 build → commit → pull request → story
    deploy       devops_deploy.py                                                deployments per environment and service, approvals,
                                                                                 success rate, failed deployment analysis, rollbacks
    release      release_intelligence (operations.py) and devops_release.py      scope, stories, PRs and commits, tests, UAT, security,
                                                                                 readiness, feature flags, release notes
    environment  environment_management (operations.py) and devops_env.py        the environment registry and the version of each
                                                                                 microservice in each environment (deployments, Kubernetes,
                                                                                 Argo CD), and where they disagree

Integrations (all read only): Jenkins, GitHub Actions and GitLab CI/CD (app/delivery/connectors.py, already there), SonarQube (already
there), Docker registries, Kubernetes, Argo CD and LaunchDarkly (app/tools/devops_*.py). The platform never builds, deploys, rolls back
or switches a flag: it records, compares, asks people to approve, and lets the pipeline ask whether it may deploy.
"""
from __future__ import annotations

import importlib
import logging

log = logging.getLogger("docgen.delivery.intel.devops")

for _name in ("devops_builds", "devops_deploy", "devops_release", "devops_env"):
    try:
        importlib.import_module(f"app.delivery.intel.{_name}")
    except ModuleNotFoundError as e:
        if e.name != f"app.delivery.intel.{_name}":
            raise
        log.info("devops area %s is not installed", _name)
