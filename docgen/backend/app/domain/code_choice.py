"""Which of the analysed repositories a document is written from.

A feature's code is read once, in step 11, from the repositories of step 6. A document can then use only some of them, for example only
the frontend. Nothing is read again: what the analysis found is cut down to these repositories, and the OpenAPI file and the
diagrams are built from what is left. Without a choice a document uses all of them. Topics such as System Architecture have
their own choice of repositories when they are created, so they are left as they are.
"""
from __future__ import annotations

from dataclasses import replace

from app.domain import diagrams, evidence, openapi
from app.models import Analysis

POOLS = {"CODE", "API", "MODEL", "REPO"}
FROM_CODE = {"A", "D", "E", "F", "G"}       # these have parts that are built from code without a model


def uses_code(code: str, spec: list[dict]) -> bool:
    return code in FROM_CODE or any(POOLS & {*s["pools"], *(s.get("needs") or [])} for s in spec if s["llm"])


def readable(a: Analysis | None) -> list[dict]:
    return [r for r in (a.repos if a else []) or [] if not r.get("error")]


def settle(a: Analysis | None, names: list[str] | None) -> list[str] | None:
    """The choice as it is kept with a document. None: every repository, also when nothing that was chosen exists any more."""
    have = [r["repo"] for r in readable(a)]
    mine = sorted(n for n in have if n in (names or []))
    return mine if mine and len(mine) < len(have) else None


def cut(a: Analysis, names: list[str], operations: list[dict], feature: str) -> Analysis:
    """The analysis as if only these repositories had been read. `operations`: of the feature's Swagger and Postman files."""
    mine = lambda rows: [x for x in rows or [] if x["repo"] in names]  # noqa: E731
    repos, files, endpoints, models, calls = (mine(x) for x in (a.repos, a.files, a.endpoints, a.data_models, a.client_calls))
    spec, rec = openapi.build(feature, endpoints, operations, version="code at " + ", ".join(f"{r['repo'].split('/')[-1]}@{r['sha'][:7]}" for r in repos))
    return Analysis(run_id=a.run_id, feature_id=a.feature_id, baseline_id=a.baseline_id, status=a.status, repos=repos, files=files, endpoints=endpoints,
                    data_models=models, client_calls=calls, openapi=spec, openapi_valid=bool(a.openapi_valid and spec["paths"]), openapi_errors=a.openapi_errors,
                    reconciliation=rec, diagrams=[diagrams.component_diagram(repos, endpoints, calls, models), *diagrams.sequence_diagrams(endpoints, calls, models)] if files else [],
                    change_impact=a.change_impact, warnings=a.warnings, stats=a.stats)


def narrow(ev: evidence.Evidence, names: list[str] | None, operations: list[dict]) -> evidence.Evidence:
    """The evidence of a feature with the code of these repositories only."""
    a = ev.analysis
    if a is None or not (names := settle(a, names)):
        return ev
    b = cut(a, names, operations, ev.feature.get("name") or ev.feature.get("label") or "")
    left_out = tuple(f"{r['repo']} " for r in a.repos if r["repo"] not in names)
    items = {}
    for i in ev.items.values():
        if i.pool in ("API", "MODEL", "REPO"):
            continue
        # Code of the others is no evidence, but a GAP result may still point to it. The same for lists that another document
        # built from other code. What such a document says in words stays usable.
        other = i.pool == "CODE" and i.title.startswith(left_out) or i.pool == "DOC" and i.meta.get("document") in FROM_CODE \
            and not i.meta.get("llm") and i.meta.get("repos") != names
        items[i.id] = replace(i, pool="OTHER") if other else i
    evidence.add_analysis(items, b)
    return evidence.Evidence(feature=ev.feature, items=items, requirements=ev.requirements, analysis=b)
