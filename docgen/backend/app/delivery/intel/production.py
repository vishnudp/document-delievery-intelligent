"""Production and incident intelligence: the end of the loop, from a production problem back to the development work behind it.
It is the tab "operations" (shown as "Production and incidents"), in four areas (insights.GROUPS):

    monitor   production_monitoring (operations.py) and prod_observability.py   alerts and metrics of Datadog, Prometheus, Grafana,
                                                                                 Sentry; which alerts became incidents
    incident  prod_incidents.py                                                  incidents identified from alerts, PagerDuty, ServiceNow;
                                                                                 correlated with release, deployment, version, artifact,
                                                                                 commit, pull request, microservice and story; MTTA, MTTR;
                                                                                 ServiceNow change requests
    cause     root_cause (operations.py) and prod_defects.py                     root cause, then a defect proposal approved by a person
                                                                                 before it reaches Delivery, Jira or ServiceNow
    learn     prod_defects.py                                                    which release brought most production issues, recurring
                                                                                 incidents per service, effort on production defects,
                                                                                 defect leakage per feature, MTTR per project

The flow: production deployment → monitoring → error or performance problem → incident → correlation → root cause → defect proposal
→ approval (Decisions) → Jira / ServiceNow → Delivery Intelligence. Reading is automatic; every write to another system follows an approval.
"""
from __future__ import annotations

import importlib
import logging

log = logging.getLogger("docgen.delivery.intel.production")

for _name in ("prod_observability", "prod_incidents", "prod_defects"):
    try:
        importlib.import_module(f"app.delivery.intel.{_name}")
    except ModuleNotFoundError as e:
        if e.name != f"app.delivery.intel.{_name}":
            raise
        log.info("production area %s is not installed", _name)
