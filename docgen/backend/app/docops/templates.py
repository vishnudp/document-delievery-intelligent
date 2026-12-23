"""Engineering document types: test, security, release, operational and technical debt documentation.

Each is a ready-made document type (title, sections with guidance). Adding one creates an ordinary added document type of the
project (CustomDocumentType), so it goes through the same steps as every document: written by the project's local model from cited
evidence (requirements, code, APIs and the other documents of the feature), checked, reviewed and approved at step 15, published at
step 17. Facts that come straight from data (the traceability matrix, release notes, the operations pack) are also offered as
Markdown built without a model (app/docops/packs.py).
"""
from __future__ import annotations

from app.domain import catalog
from app.domain.docsite import slug
from app.models import CustomDocumentType

_S = lambda title, guidance: {"title": title, "guidance": guidance}  # noqa: E731

TEMPLATES: dict[str, dict] = {
    # ---- test documentation
    "test-strategy": {"group": "test", "title": "Test strategy", "needs_code": True, "audience": "testers, developers and the QA lead",
                      "description": "How the feature is tested: scope, levels, environments, data, entry and exit criteria.", "sections": [
        _S("Scope and objectives", "What of the feature is tested and what is not, and why. Name the requirements and APIs in scope by their ids."),
        _S("Test levels and types", "Unit, API, integration, end-to-end, performance, security and accessibility testing: what each covers for this feature and who does it."),
        _S("Environments and test data", "Which environments the tests run in, the data each needs, and how personal data is avoided or masked."),
        _S("Entry and exit criteria", "When testing of the feature starts and when it is complete: coverage of requirements, open defects by severity, pass rate."),
        _S("Risks and mitigations", "What could make the feature fail in use and how testing reduces that risk. Only risks the sources support.")]},
    "test-scenarios": {"group": "test", "title": "Test scenarios and traceability", "needs_code": True, "audience": "testers and the QA lead",
                       "description": "Scenarios per requirement with expected results, and a traceability matrix from requirement to test.", "sections": [
        _S("Test scenarios", "One scenario per requirement and per API: preconditions, steps, expected result, and the requirement id it verifies. Include negative cases for validation and permissions the code shows."),
        _S("API test cases", "For each endpoint: valid request, invalid input, missing permission and not found, with the expected status codes from the code or the API documentation."),
        _S("Traceability matrix", "A table: requirement id, statement, the scenarios and API tests that verify it, and requirements that no scenario covers yet.")]},
    # ---- security documentation
    "security-architecture": {"group": "security", "title": "Security architecture", "needs_code": True, "audience": "architects, security reviewers and developers",
                              "description": "Authentication, authorisation, data protection and trust boundaries of the feature.", "sections": [
        _S("Trust boundaries", "The components of the feature, where data crosses from one to another, and which side is trusted."),
        _S("Authentication and authorisation", "How users and services prove who they are, and the roles and checks that protect each endpoint, as the code shows them."),
        _S("Data protection", "Which personal or sensitive data the feature stores or sends, where, and how it is protected in transit and at rest."),
        _S("Logging and monitoring", "What security-relevant events are logged and where. Say plainly when the sources do not show it.")]},
    "threat-model": {"group": "security", "title": "Threat model", "needs_code": True, "audience": "security reviewers and architects",
                     "description": "STRIDE threats per component and endpoint, with the controls in place and the gaps.", "sections": [
        _S("Assets and entry points", "What an attacker could want from the feature, and every endpoint or screen through which it can be reached."),
        _S("Threats (STRIDE)", "A table: component or endpoint, threat category (spoofing, tampering, repudiation, information disclosure, denial of service, elevation of privilege), how it could happen, the control the code shows, and the remaining risk."),
        _S("Gaps and recommended controls", "Threats without a control in the sources, each with a recommendation and its priority.")]},
    "compliance-evidence": {"group": "security", "title": "Compliance evidence", "needs_code": False, "audience": "auditors, security and the delivery manager",
                            "description": "What the sources show for each control: requirement, design, code and test evidence.", "sections": [
        _S("Controls and evidence", "For each security or privacy requirement: the requirement id, the design or code that implements it, and the test that verifies it, each with its citation."),
        _S("Open items", "Controls without evidence and what is needed to close them.")]},
    # ---- release documentation
    "release-notes": {"group": "release", "title": "Release notes", "needs_code": True, "audience": "users, support and product owners",
                      "description": "What changed for users and integrators in this version of the feature.", "sections": [
        _S("What is new", "New capabilities, each in one or two sentences a user understands, with the requirement or issue it delivers."),
        _S("Changes and fixes", "Changed behaviour and fixed problems."),
        _S("API changes", "Endpoints added, changed, deprecated or removed, and what integrators must do."),
        _S("Known issues", "Limitations and open defects the sources name.")]},
    "deployment-guide": {"group": "release", "title": "Deployment guide", "needs_code": True, "audience": "release managers and operations",
                         "description": "How to deploy the feature: prerequisites, configuration, order of steps, checks after deployment.", "sections": [
        _S("Prerequisites", "Services, data stores, configuration values and permissions needed before deploying, as the code and documents show them."),
        _S("Deployment steps", "The services to deploy and their order, database changes, and configuration to set."),
        _S("Verification", "Checks after deployment: endpoints to call and the expected answers, screens to open, logs to look at.")]},
    "rollback-procedure": {"group": "release", "title": "Rollback procedure", "needs_code": True, "audience": "release managers and operations",
                           "description": "When and how to roll the feature back, and how to check the rollback worked.", "sections": [
        _S("When to roll back", "Signals that a release of this feature must be rolled back."),
        _S("Rollback steps", "Per service: how to return to the previous version, what to do with data changed since, and the order of steps."),
        _S("After the rollback", "Checks that the previous version works and who to inform.")]},
    # ---- operational documentation
    "runbook": {"group": "operations", "title": "Runbook", "needs_code": True, "audience": "operations and on-call engineers",
                "description": "Running the feature day to day: components, dependencies, health checks, routine tasks.", "sections": [
        _S("Components and dependencies", "The services, data stores and external systems of the feature, and what depends on what."),
        _S("Health checks", "How to tell the feature works: endpoints, expected answers, and what to watch."),
        _S("Routine tasks", "Tasks operations does regularly for the feature, and how.")]},
    "troubleshooting-guide": {"group": "operations", "title": "Troubleshooting guide", "needs_code": True, "audience": "support and on-call engineers",
                              "description": "Symptoms, likely causes and fixes, from the code's error handling and known incidents.", "sections": [
        _S("Symptoms and causes", "A table: what a user or monitor sees, the likely cause in the code (error responses, validations, dependencies), and how to confirm it."),
        _S("Fixes and workarounds", "What to do for each cause, and when to escalate.")]},
    "incident-playbook": {"group": "operations", "title": "Incident playbook", "needs_code": True, "audience": "on-call engineers and incident managers",
                          "description": "What to do when the feature fails: triage, communication, recovery, follow-up.", "sections": [
        _S("Severity and triage", "How to judge the severity of an incident of this feature and the first checks to make."),
        _S("Recovery steps", "Steps to restore service per failing component, including rollback."),
        _S("Communication and follow-up", "Who to inform, and what the post-incident review records.")]},
    # ---- technical debt
    "tech-debt-register": {"group": "debt", "title": "Technical debt register", "needs_code": True, "audience": "architects, developers and the delivery manager",
                           "description": "Deprecated APIs, outdated libraries and architectural weaknesses, with impact and a suggested action.", "sections": [
        _S("Deprecated APIs", "Endpoints marked deprecated or superseded, who still calls them, and the replacement."),
        _S("Libraries", "Libraries that are deprecated, unmaintained or pinned loosely, from the manifests of the code."),
        _S("Architectural weaknesses", "Calls without an implementing endpoint, undocumented endpoints, shared data stores and very large files, each with its risk."),
        _S("Recommended actions", "A prioritised list of actions with the effort and the risk of leaving them.")]},
}
GROUPS = {"test": "Test documentation", "security": "Security documentation", "release": "Release documentation",
          "operations": "Operational documentation", "debt": "Technical debt"}


def listing(db, workspace_id: str) -> list[dict]:
    cat = catalog.for_workspace(db, workspace_id)
    by_title = {t["title"].casefold(): t for t in cat.types}
    out = []
    for key, t in TEMPLATES.items():
        have = by_title.get(t["title"].casefold())
        out.append({"key": key, "title": t["title"], "group": t["group"], "group_title": GROUPS[t["group"]],
                    "description": t["description"], "sections": t["sections"], "needs_code": t["needs_code"],
                    "added": have is not None, "code": have["code"] if have else None})
    return out


def add(db, workspace_id: str, keys: list[str], actor: str) -> list[dict]:
    """Adds the chosen types to the project's document types (not yet selected for any feature). Does not commit."""
    cat = catalog.for_workspace(db, workspace_id)
    taken = {t["title"].casefold() for t in cat.types}
    used_codes = set(cat.by_code)
    names = set(cat.file_names.values())
    added = []
    for key in keys:
        t = TEMPLATES.get(key)
        if t is None or t["title"].casefold() in taken:
            continue
        code = next((c for c in catalog.CUSTOM_CODES if c not in used_codes), None)
        if code is None:
            break
        file_name = f"{slug(t['title'])}.md"
        if file_name in names:
            file_name = f"{slug(t['title'])}-{code.lower()}.md"
        db.add(CustomDocumentType(workspace_id=workspace_id, code=code, title=t["title"], file_name=file_name, audience=t["audience"],
                                  sections=t["sections"], needs_code=t["needs_code"], optional=False, created_by=actor))
        used_codes.add(code)
        names.add(file_name)
        taken.add(t["title"].casefold())
        added.append({"key": key, "code": code, "title": t["title"]})
    return added
