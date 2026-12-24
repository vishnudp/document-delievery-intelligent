"""The insights of engineering and operations (phase 7). Each module registers its insights with app/delivery/insights.register and
adds the routes that write its records to the delivery router; importing this package loads them all.

    planning    requirement readiness, dependency intelligence, resource skills, automated retrospective
    code        code intelligence, code review intelligence, developer workbench, technical debt
    pipeline    CI/CD intelligence, automated test orchestration, security intelligence
    operations  environment management, release intelligence, production monitoring, root cause intelligence
    devops      DevOps and release: build, deployment, release and environment intelligence
    engineering Engineering Intelligence: repository intelligence, development assistance, test automation, engineering productivity
    qa_management  QA Intelligence: test cases and results from Xray and Zephyr Scale
    design      design links: Figma frames and Miro board items linked to the stories and requirements they name
"""
import importlib
import logging

log = logging.getLogger("docgen.delivery.intel")

for _name in ("planning", "code", "pipeline", "operations", "engineering", "devops", "production", "qa_management", "design"):
    try:
        importlib.import_module(f"{__name__}.{_name}")
    except ModuleNotFoundError as e:       # a group not written yet must not stop the others
        if e.name != f"{__name__}.{_name}":
            raise
        log.info("insight group %s is not installed", _name)
