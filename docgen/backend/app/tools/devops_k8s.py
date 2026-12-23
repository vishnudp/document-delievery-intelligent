"""What runs where: Kubernetes workloads and Argo CD applications, for environment intelligence (app/delivery/intel/devops_env.py). Read only.

Integrations and their tools:
* "kubernetes": k8s.workloads (namespace or namespaces, label_selector): the Deployments (and StatefulSets) of one or more namespaces:
  per workload the service name (label app.kubernetes.io/name, else app, else the workload's name), the images of its containers, the
  version (label app.kubernetes.io/version, else the tag of the first image), replicas ready and desired, and a health word worked out
  from the replicas and the conditions. Kubernetes REST (apps/v1) with settings.kubernetes_api_url, a bearer token
  (settings.kubernetes_token) and the cluster's CA certificate (settings.kubernetes_ca_file; empty: the system's certificates).
* "argocd": argocd.applications (project, selector): the Argo CD applications: destination namespace and cluster, sync status, health,
  the Git revision, the images (status.summary.images) and the last history entries (deployedAt, revision). Argo CD REST with
  settings.argocd_base_url and a bearer token (settings.argocd_token).

Rules:
* Only GET requests are made: nothing is applied, synced, scaled, restarted or rolled back.
* TLS certificates are always verified (with the CA file when one is set); verification cannot be turned off.
* Calls are bounded: at most 10 namespaces and 200 workloads a call; at most 100 applications with 5 history entries each.
* Without credentials each integration answers with fixed demonstration data, marked mock.

Health of a workload (Kubernetes):
    desired = 0                                                   → missing (nothing is meant to run)
    condition Available = False, or ReplicaFailure = True,
    or ready < desired and the rollout is not in progress         → degraded
    updated < desired, or Progressing with reason ReplicaSetUpdated → progressing
    ready = desired                                               → healthy
"""
from __future__ import annotations

import re
import ssl
from typing import Any

from app.tools.base import HealthResult, Integration, Tool, ToolResult, ToolSpec
from app.tools.engineering import Engineering, add
from app.tools.http import HttpClient
from app.tools.jira import obj

NAMESPACE = {"type": "string", "pattern": "^[a-z0-9]([-a-z0-9]{0,61}[a-z0-9])?$"}
SELECTOR = {"type": "string", "maxLength": 300, "pattern": "^[A-Za-z0-9_.\\-/=!,() ]*$"}
ARGO_PROJECT = {"type": "string", "pattern": "^[A-Za-z0-9_.\\-]{1,100}$"}
MAX_NAMESPACES = 10
MAX_WORKLOADS = 200
MAX_APPS = 100
MAX_HISTORY = 5


def verification(ca_file: str | None) -> ssl.SSLContext:
    """The TLS context of the cluster: the system's certificates, plus the cluster's CA when a file is given. Always verifies."""
    ctx = ssl.create_default_context(cafile=ca_file or None)
    ctx.check_hostname = True
    ctx.verify_mode = ssl.CERT_REQUIRED
    return ctx


class VerifiedClient(HttpClient):
    """HttpClient that always verifies certificates with the given TLS context (the cluster's CA file when set)."""

    def __init__(self, base_url: str, verify: ssl.SSLContext, **kw):
        super().__init__(base_url, **kw)
        self.verify = verify

    def _client(self, **more):
        more.pop("verify", None)            # nobody can switch verification off
        return super()._client(verify=self.verify, **more)


def image_tag(image: str) -> str:
    """registry/learning/api:1.5.0 → 1.5.0; registry:5000/api@sha256:… → ""; an image without a tag → "" (latest is not a version)."""
    name = (image or "").split("@", 1)[0]
    last = name.rsplit("/", 1)[-1]
    if ":" not in last:
        return ""
    tag = last.rsplit(":", 1)[1]
    return "" if tag == "latest" else tag


def service_of(labels: dict | None, name: str) -> str:
    labels = labels or {}
    return str(labels.get("app.kubernetes.io/name") or labels.get("app") or name or "")


def workload_health(desired: int, ready: int, updated: int | None, conditions: list[dict]) -> str:
    """healthy, progressing, degraded or missing (see the rules in the module's text)."""
    cond = {str(c.get("type")): c for c in conditions or [] if isinstance(c, dict)}
    if desired == 0:
        return "missing"
    if str((cond.get("Available") or {}).get("status")) == "False" or str((cond.get("ReplicaFailure") or {}).get("status")) == "True":
        return "degraded"
    rolling = (updated is not None and updated < desired) or (cond.get("Progressing") or {}).get("reason") == "ReplicaSetUpdated"
    if ready < desired:
        return "progressing" if rolling else "degraded"
    return "healthy"


def workload(item: dict, kind: str) -> dict:
    """One Deployment or StatefulSet in the shape the connector records."""
    meta, spec, status = item.get("metadata") or {}, item.get("spec") or {}, item.get("status") or {}
    labels = meta.get("labels") or {}
    pod_labels = ((spec.get("template") or {}).get("metadata") or {}).get("labels") or {}
    containers = ((spec.get("template") or {}).get("spec") or {}).get("containers") or []
    images = [str(c.get("image")) for c in containers if isinstance(c, dict) and c.get("image")][:10]
    name = str(meta.get("name") or "")
    service = service_of(labels, "") or service_of(pod_labels, name)
    version = str(labels.get("app.kubernetes.io/version") or pod_labels.get("app.kubernetes.io/version") or "")
    if not version:
        mine = next((i for i in images if i.split("@")[0].rsplit("/", 1)[-1].split(":")[0] == service), images[0] if images else "")
        version = image_tag(mine)
    desired = int(spec.get("replicas") if spec.get("replicas") is not None else 1)
    ready = int(status.get("readyReplicas") or 0)
    updated = status.get("updatedReplicas")
    conds = [c for c in status.get("conditions") or [] if isinstance(c, dict)]
    return {"namespace": str(meta.get("namespace") or ""), "name": name, "kind": kind, "service": service, "version": version, "images": images,
            "ready": ready, "desired": desired, "health": workload_health(desired, ready, int(updated) if updated is not None else None, conds),
            "conditions": [{"type": c.get("type"), "status": c.get("status"), "reason": c.get("reason") or ""} for c in conds][:6]}


# ------------------------------------------------------------------ Kubernetes

class KubernetesIntegration(Integration):
    name = "kubernetes"

    def __init__(self, api_url: str, token: str, ca_file: str | None = None):
        self.http = VerifiedClient(api_url.rstrip("/"), verification(ca_file), headers={"Authorization": f"Bearer {token}"})

    async def health(self) -> HealthResult:
        v = (await self.http.get("/version")).json()
        return HealthResult(integration=self.name, ok=True, mode="live", detail=f"Kubernetes {v.get('gitVersion', '')}".strip())

    async def workloads(self, namespace: str | None = None, namespaces: list[str] | None = None, label_selector: str | None = None,
                        statefulsets: bool = True) -> ToolResult:
        wanted = list(dict.fromkeys([*(namespaces or []), *([namespace] if namespace else [])]))[:MAX_NAMESPACES]
        if not wanted:
            return ToolResult(ok=False, error="Name at least one namespace.")
        out: list[dict] = []
        params = {"limit": MAX_WORKLOADS, **({"labelSelector": label_selector} if label_selector else {})}
        for ns in wanted:
            for kind, path in (("Deployment", "deployments"), ("StatefulSet", "statefulsets")):
                if kind == "StatefulSet" and not statefulsets:
                    continue
                if len(out) >= MAX_WORKLOADS:
                    break
                items = (await self.http.get(f"/apis/apps/v1/namespaces/{ns}/{path}", params=params)).json().get("items") or []
                for it in items[:MAX_WORKLOADS - len(out)]:
                    w = workload(it, kind)
                    w["namespace"] = w["namespace"] or ns
                    out.append(w)
        return ToolResult(ok=True, source_ref=f"K8S:{','.join(wanted)}", data={"namespaces": wanted, "workloads": out})

    def tools(self) -> list[Tool]:
        return [Tool(ToolSpec(name="k8s.workloads", integration=self.name,
                              description="Deployments and StatefulSets of Kubernetes namespaces: service, images, version, replicas ready/desired, health. Read only.",
                              input_schema=obj([], namespace=NAMESPACE, namespaces={"type": "array", "items": NAMESPACE, "maxItems": MAX_NAMESPACES},
                                               label_selector=SELECTOR, statefulsets={"type": "boolean"})),
                     self.workloads, cache_ttl=60)]


# ------------------------------------------------------------------ Argo CD

ARGO_HEALTH = {"healthy": "healthy", "progressing": "progressing", "degraded": "degraded", "missing": "missing", "suspended": "unknown", "unknown": "unknown"}
ARGO_SYNC = {"synced": "synced", "outofsync": "out_of_sync"}


def application(app: dict) -> dict:
    """One Argo CD application in the shape the connector records."""
    meta, spec, status = app.get("metadata") or {}, app.get("spec") or {}, app.get("status") or {}
    dest = spec.get("destination") or {}
    hist = [h for h in status.get("history") or [] if isinstance(h, dict)]
    hist = sorted(hist, key=lambda h: str(h.get("deployedAt") or ""), reverse=True)[:MAX_HISTORY]
    labels = meta.get("labels") or {}
    return {"name": str(meta.get("name") or ""), "project": str(spec.get("project") or ""), "labels": {k: str(v) for k, v in list(labels.items())[:20]},
            "namespace": str(dest.get("namespace") or ""), "cluster": str(dest.get("server") or dest.get("name") or ""),
            "sync": ARGO_SYNC.get(str((status.get("sync") or {}).get("status") or "").lower(), "unknown"),
            "health": ARGO_HEALTH.get(str((status.get("health") or {}).get("status") or "").lower(), "unknown"),
            "revision": str((status.get("sync") or {}).get("revision") or ""),
            "images": [str(i) for i in (status.get("summary") or {}).get("images") or []][:10],
            "history": [{"id": h.get("id"), "revision": str(h.get("revision") or ""), "deployed_at": h.get("deployedAt")} for h in hist]}


class ArgoCdIntegration(Integration):
    name = "argocd"

    def __init__(self, base_url: str, token: str):
        self.http = VerifiedClient(base_url.rstrip("/"), verification(None), headers={"Authorization": f"Bearer {token}"})

    async def health(self) -> HealthResult:
        v = (await self.http.get("/api/version")).json()
        return HealthResult(integration=self.name, ok=True, mode="live", detail=f"Argo CD {v.get('Version', '')}".strip())

    async def applications(self, project: str | None = None, selector: str | None = None) -> ToolResult:
        params: dict[str, Any] = {}
        if project:
            params["projects"] = project
        if selector:
            params["selector"] = selector
        items = (await self.http.get("/api/v1/applications", params=params)).json().get("items") or []
        out = [application(a) for a in items[:MAX_APPS] if isinstance(a, dict)]
        return ToolResult(ok=True, source_ref=f"ARGOCD:{project or 'all'}", data={"project": project or "", "applications": out})

    def tools(self) -> list[Tool]:
        return [Tool(ToolSpec(name="argocd.applications", integration=self.name,
                              description="Argo CD applications: destination, sync status, health, revision, images and recent history. Read only.",
                              input_schema=obj([], project=ARGO_PROJECT, selector=SELECTOR)), self.applications, cache_ttl=60)]


# ------------------------------------------------------------------ demonstration data
# Four services in five environments with deliberate cases: QA runs api 1.5.0 ahead of UAT 1.4.2 and production 1.4.1 (fine); UAT runs
# web 2.1.0 which QA never had (QA runs 2.0.3); payments 3.10.0 against 3.9.2 (semantic ordering); payments in staging has 1 of 3
# replicas ready; the Argo CD application web-uat is OutOfSync; notifications is not deployed in production.

MOCK_VERSIONS: dict[str, dict[str, str]] = {        # environment kind → service → version
    "dev": {"api": "1.5.1", "web": "2.1.0", "notifications": "0.9.0", "payments": "3.10.0"},
    "qa": {"api": "1.5.0", "web": "2.0.3", "notifications": "0.9.0", "payments": "3.10.0"},
    "uat": {"api": "1.4.2", "web": "2.1.0", "notifications": "0.8.5", "payments": "3.9.2"},
    "staging": {"api": "1.4.2", "web": "2.0.3", "notifications": "0.8.5", "payments": "3.9.2"},
    "production": {"api": "1.4.1", "web": "2.0.3", "payments": "3.9.2"},
}
MOCK_NAMESPACE = {"dev": "learning-dev", "qa": "learning-qa", "uat": "learning-uat", "staging": "learning-staging", "production": "learning-prod"}
REVISION = {"api": "a1b2c3d4e5f6", "web": "b2c3d4e5f6a7", "notifications": "c3d4e5f6a7b8", "payments": "d4e5f6a7b8c9"}


def _kind_of(namespace: str) -> str:
    n = namespace.lower()
    for kind, pattern in (("staging", r"stag|pre-?prod"), ("production", r"prod|live"), ("uat", r"uat|accept"), ("qa", r"qa|test|sit"), ("dev", r"dev")):
        if re.search(pattern, n):
            return kind
    return ""


def _mock_workloads(a: dict) -> dict:
    wanted = list(dict.fromkeys([*(a.get("namespaces") or []), *([a["namespace"]] if a.get("namespace") else [])]))[:MAX_NAMESPACES]
    out = []
    for ns in wanted:
        kind = _kind_of(ns)
        for svc, ver in MOCK_VERSIONS.get(kind, {}).items():
            desired = 3 if kind in ("staging", "production") else 1
            ready = 1 if (kind, svc) == ("staging", "payments") else desired
            conds = [{"type": "Available", "status": "False" if ready < desired else "True", "reason": "MinimumReplicasUnavailable" if ready < desired else ""}]
            out.append({"namespace": ns, "name": f"{svc}", "kind": "Deployment", "service": svc, "version": ver,
                        "images": [f"registry.example.org/learning/{svc}:{ver}"], "ready": ready, "desired": desired,
                        "health": workload_health(desired, ready, desired, conds), "conditions": conds})
    return {"namespaces": wanted, "workloads": out, "mock": True}


def _mock_applications(a: dict) -> dict:
    apps = []
    for kind, svcs in MOCK_VERSIONS.items():
        for svc, ver in svcs.items():
            name = f"{svc}-{kind if kind != 'production' else 'prod'}"
            out_of_sync = name == "web-uat"
            rev = REVISION[svc] + str(len(kind))
            apps.append({"name": name, "project": a.get("project") or "learning", "labels": {"app.kubernetes.io/name": svc},
                         "namespace": MOCK_NAMESPACE[kind], "cluster": "https://kubernetes.default.svc",
                         "sync": "out_of_sync" if out_of_sync else "synced", "health": "degraded" if (kind, svc) == ("staging", "payments") else "healthy",
                         "revision": rev, "images": [f"registry.example.org/learning/{svc}:{ver}"],
                         "history": [{"id": 2, "revision": rev, "deployed_at": "2026-12-18T10:00:00Z"},
                                     {"id": 1, "revision": rev[::-1], "deployed_at": "2026-12-10T10:00:00Z"}]})
    return {"project": a.get("project") or "", "applications": apps, "mock": True}


add(Engineering("kubernetes", lambda s: KubernetesIntegration(s.kubernetes_api_url, s.kubernetes_token, getattr(s, "kubernetes_ca_file", None))
                if getattr(s, "kubernetes_api_url", None) and getattr(s, "kubernetes_token", None) else None,
                lambda: KubernetesIntegration("https://kubernetes.example.org", "x").tools(), {"k8s.workloads": _mock_workloads}))
add(Engineering("argocd", lambda s: ArgoCdIntegration(s.argocd_base_url, s.argocd_token)
                if getattr(s, "argocd_base_url", None) and getattr(s, "argocd_token", None) else None,
                lambda: ArgoCdIntegration("https://argocd.example.org", "x").tools(), {"argocd.applications": _mock_applications}))
