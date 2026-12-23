"""Container registry of Build intelligence (app/delivery/intel/devops_builds.py): the images a build produced, read only.

Tool of the integration "docker_registry":
* registry.tags (repository, limit ≤ 100): the tags of an image repository, newest first, each with its digest, the date it was built,
  its size and, when the image carries them, the OCI labels org.opencontainers.image.revision (the commit it was built from),
  org.opencontainers.image.source (the Git repository) and org.opencontainers.image.version.

Live when settings.docker_registry_url, docker_registry_username or docker_registry_password is set:
* with docker_registry_url (GHCR, Harbor, GitLab, ECR-compatible or a self-hosted registry): the Docker Registry HTTP API v2.
  GET /v2/<repository>/tags/list for the tags, GET /v2/<repository>/manifests/<tag> for the digest (an index or manifest list is
  followed to its linux/amd64 image, else its first image), GET /v2/<repository>/blobs/<config digest> for the date and labels.
  Authentication: when the registry answers 401 with "Bearer realm=…,service=…", a token is asked of the realm (GET, with the user name
  and password when given) for the scope repository:<repository>:pull, and the request is repeated once with it. With a password and no
  user name, the password is sent as a bearer token from the start (GitHub Container Registry, Harbor robot tokens);
* without docker_registry_url: Docker Hub. The tags come from hub.docker.com (GET /v2/repositories/<namespace>/<name>/tags, which already
  gives digest, date and size); the labels are read through registry-1.docker.io as above. A single name ("nginx") means library/nginx.

Bounded: at most 100 tags a call, and the manifest and labels for at most 30 of them (the newest by date when the registry gives dates,
otherwise the highest versions). Only GET requests are ever sent. Without credentials: fixed demonstration data, marked mock, whose
revisions are commits of the code demonstration (app/tools/eng_code.py) so the chain image → build → commit → story shows.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import urlparse

import httpx

from app.tools.base import HealthResult, Integration, Tool, ToolResult, ToolSpec
from app.tools.engineering import Engineering, add
from app.tools.http import HttpClient
from app.tools.jira import obj

NAME = "docker_registry"
REPOSITORY = {"type": "string", "pattern": "^[a-z0-9][a-z0-9._/-]{0,254}$"}
MAX_TAGS = 100
DETAILS = 30
HUB = "https://hub.docker.com"
HUB_REGISTRY = "https://registry-1.docker.io"
ACCEPT = ", ".join(("application/vnd.oci.image.index.v1+json", "application/vnd.docker.distribution.manifest.list.v2+json",
                    "application/vnd.oci.image.manifest.v1+json", "application/vnd.docker.distribution.manifest.v2+json", "application/json"))
LABELS = {"revision": "org.opencontainers.image.revision", "source": "org.opencontainers.image.source", "version": "org.opencontainers.image.version"}
LISTS = ("application/vnd.oci.image.index.v1+json", "application/vnd.docker.distribution.manifest.list.v2+json")


def _challenge(header: str) -> tuple[str, dict[str, str]]:
    """WWW-Authenticate: 'Bearer realm="https://auth.example/token",service="registry",scope="repository:a/b:pull"' → ("bearer", {...})."""
    scheme, _, rest = (header or "").strip().partition(" ")
    return scheme.lower(), dict(re.findall(r'(\w+)="([^"]*)"', rest))


def _version_key(tag: str) -> tuple:
    """Orders tags by version where they look like versions: 1.10.0 after 1.9.2; other tags after them, by name."""
    nums = re.findall(r"\d+", tag)
    return (1, tuple(int(n) for n in nums[:4]), tag) if nums else (0, (), tag)


class DockerRegistryIntegration(Integration):
    name = NAME

    def __init__(self, base_url: str = "", username: str = "", password: str = "", transport: httpx.AsyncBaseTransport | None = None):
        self.hub = not base_url
        self.base_url = (base_url or HUB_REGISTRY).rstrip("/")
        if not urlparse(self.base_url).scheme:
            self.base_url = "https://" + self.base_url
        self.username, self.password = username or "", password or ""
        self._transport = transport          # tests put a made-up server here
        self._tokens: dict[str, str] = {}    # scope → bearer token

    @property
    def host(self) -> str:
        return "docker.io" if self.hub else urlparse(self.base_url).netloc

    def _client(self, base: str, token: str = "") -> HttpClient:
        headers = {"Accept": ACCEPT}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        auth = (self.username, self.password) if self.username and self.password and not token else None
        return HttpClient(base, auth=auth, headers=headers, transport=self._transport)

    def _repo(self, repository: str) -> str:
        return f"library/{repository}" if self.hub and "/" not in repository else repository

    async def _token(self, challenge: dict[str, str], scope: str) -> str:
        """Asks the realm of a Bearer challenge for a pull token (GET), with the user name and password when given."""
        realm = challenge.get("realm") or ""
        if not realm.startswith(("https://", "http://")):
            raise ValueError("The registry asked for a token but named no realm to ask.")
        u = urlparse(realm)
        params = {k: v for k, v in (("service", challenge.get("service")), ("scope", challenge.get("scope") or scope)) if v}
        c = HttpClient(f"{u.scheme}://{u.netloc}", auth=(self.username, self.password) if self.username and self.password else None,
                       transport=self._transport)
        d = (await c.get(u.path or "/", params=params)).json()
        tok = d.get("token") or d.get("access_token") or ""
        if not tok:
            raise ValueError("The registry's token service gave no token.")
        return tok

    async def _get(self, path: str, scope: str, params: dict | None = None) -> httpx.Response:
        """GET on the registry, answering a 401 challenge once: a bearer token for the scope, or the user name and password (Basic)."""
        token = self._tokens.get(scope) or ("" if self.username else self.password)
        try:
            return await self._client(self.base_url, token).get(path, params=params)
        except httpx.HTTPStatusError as e:
            if e.response.status_code != 401 or scope in self._tokens:
                raise
            scheme, ch = _challenge(e.response.headers.get("www-authenticate", ""))
            if scheme == "bearer":
                self._tokens[scope] = await self._token(ch, scope)
            elif scheme == "basic" and self.username and self.password:
                self._tokens[scope] = ""
                return await self._client(self.base_url).get(path, params=params)
            else:
                raise
            return await self._client(self.base_url, self._tokens[scope]).get(path, params=params)

    async def health(self) -> HealthResult:
        if self.hub:
            await self._client(HUB).get("/v2/repositories/library/hello-world/tags", params={"page_size": 1})
            return HealthResult(integration=self.name, ok=True, mode="live", detail="Docker Hub answers")
        await self._get("/v2/", "registry:catalog:*")
        return HealthResult(integration=self.name, ok=True, mode="live", detail=f"Container registry {self.host} answers")

    async def _hub_tags(self, repo: str, limit: int) -> list[dict] | None:
        """Docker Hub's own API: tags with digest, date and size. None when it does not answer (a private repository)."""
        try:
            d = (await self._client(HUB).get(f"/v2/repositories/{repo}/tags", params={"page_size": limit, "ordering": "last_updated"})).json()
        except httpx.HTTPStatusError as e:
            if e.response.status_code in (401, 403, 404):
                return None
            raise
        out = []
        for t in (d.get("results") or [])[:limit]:
            imgs = t.get("images") or []
            amd = next((i for i in imgs if i.get("architecture") == "amd64"), imgs[0] if imgs else {})
            out.append({"tag": t.get("name") or "", "digest": t.get("digest") or amd.get("digest") or "", "created": t.get("last_updated"),
                        "size_bytes": t.get("full_size") or amd.get("size")})
        return out

    async def _manifest(self, repo: str, ref: str, scope: str) -> tuple[dict, str]:
        r = await self._get(f"/v2/{repo}/manifests/{ref}", scope)
        return r.json(), r.headers.get("docker-content-digest", "")

    async def _detail(self, repo: str, tag: str, scope: str) -> dict:
        """Digest, date, size and OCI labels of one tag: manifest (an index is followed to linux/amd64), then its config blob."""
        m, digest = await self._manifest(repo, tag, scope)
        if m.get("mediaType") in LISTS or "manifests" in m:
            subs = m.get("manifests") or []
            pick = next((x for x in subs if (x.get("platform") or {}).get("os") == "linux" and (x.get("platform") or {}).get("architecture") == "amd64"),
                        subs[0] if subs else None)
            if pick is None:
                return {"digest": digest}
            m, _ = await self._manifest(repo, pick["digest"], scope)
        cfg_ref = (m.get("config") or {}).get("digest")
        size = sum(int(x.get("size") or 0) for x in m.get("layers") or []) + int((m.get("config") or {}).get("size") or 0) or None
        labels = dict(m.get("annotations") or {})
        created = labels.get("org.opencontainers.image.created")
        if cfg_ref:
            cfg = (await self._get(f"/v2/{repo}/blobs/{cfg_ref}", scope)).json()
            labels.update((cfg.get("config") or {}).get("Labels") or {})
            created = cfg.get("created") or created
        return {"digest": digest, "created": created, "size_bytes": size, **{k: labels.get(v) or "" for k, v in LABELS.items()}}

    async def tags(self, repository: str, limit: int = MAX_TAGS) -> ToolResult:
        limit = max(1, min(int(limit or MAX_TAGS), MAX_TAGS))
        repo = self._repo(repository)
        scope = f"repository:{repo}:pull"
        rows = await self._hub_tags(repo, limit) if self.hub else None
        if rows is None:
            d = (await self._get(f"/v2/{repo}/tags/list", scope, params={"n": MAX_TAGS})).json()
            names = sorted((d.get("tags") or []), key=_version_key, reverse=True)[:limit]
            rows = [{"tag": t, "digest": "", "created": None, "size_bytes": None} for t in names]
        else:
            rows.sort(key=lambda r: r.get("created") or "", reverse=True)
        for r in rows[:DETAILS]:            # manifest and labels for the newest 30 only
            got = await self._detail(repo, r["tag"], scope)
            r.update({k: v for k, v in got.items() if v not in (None, "") and r.get(k) in (None, "")})   # what the registry listed first wins
        for r in rows:
            for k in LABELS:
                r.setdefault(k, "")
        rows.sort(key=lambda r: (r.get("created") or "", _version_key(r["tag"])), reverse=True)
        return ToolResult(ok=True, source_ref=f"REGISTRY:{self.host}/{repo}",
                          data={"registry": self.host, "repository": repo, "tags": rows, "details_for": min(len(rows), DETAILS)})

    def tools(self) -> list[Tool]:
        return [Tool(ToolSpec(name="registry.tags", integration=self.name,
                              description="Tags of a container image repository with digest, build date, size and the OCI labels revision (commit), "
                                          "source and version. Read only; at most 100 tags, details for 30.",
                              input_schema=obj(["repository"], repository=REPOSITORY, limit={"type": "integer", "minimum": 1, "maximum": MAX_TAGS})),
                     self.tags, cache_ttl=120)]


# ------------------------------------------------------------------ demonstration data
# Revisions are commits of the code demonstration (eng_code.COMMITS: a1c9e02 is DDMD-2, c3d8a51 DDMD-3, …), so each image leads to
# its build, its commit, the pull request and the story. Two images carry no revision label, to show untraceable images.

IMAGES = {
    "learning/api": [("1.4.0", "a1c9e02", 20, 182_400_000), ("1.4.1", "b27f1d4", 13, 183_100_000), ("1.5.0", "d4e0b77", 5, 185_900_000)],
    "learning/web": [("2.3.0", "c3d8a51", 8, 96_200_000), ("2.3.1", "f61a2bc", 6, 96_700_000), ("2.3.2", "4e1f2a1", 4, 97_000_000),
                     ("2.3.3-hotfix", "", 2, 97_100_000)],
    "learning/notifications": [("0.9.0", "1b8c9de", 11, 61_300_000), ("0.9.1", "0a7b8cd", 10, 61_400_000), ("0.9.2-rc1", "", 1, 61_900_000)],
}


def full_sha(short: str) -> str:
    """A 40-character commit made from the 7 characters of the demonstration commit (the same prefix, so it matches)."""
    return (short + "0f1e2d3c4b5a69788796a5b4c3d2e1f00112233")[:40] if short else ""


def demo_digest(repository: str, tag: str) -> str:
    import hashlib
    return "sha256:" + hashlib.sha256(f"{repository}:{tag}".encode()).hexdigest()


def _tags(a: dict) -> dict:
    repo = a.get("repository") or "learning/api"
    rows = IMAGES.get(repo) or IMAGES["learning/api"]
    now = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
    out = [{"tag": tag, "digest": demo_digest(repo, tag), "created": (now - timedelta(days=days)).isoformat(), "size_bytes": size,
            "revision": full_sha(sha), "source": "https://github.com/example/learning-portal" if sha else "", "version": tag if sha else ""}
           for tag, sha, days, size in rows]
    out.sort(key=lambda r: r["created"], reverse=True)
    return {"registry": "registry.example.invalid", "repository": repo, "tags": out[: int(a.get("limit") or MAX_TAGS)], "mock": True}


def _live(s: Any) -> DockerRegistryIntegration | None:
    url, user, pw = getattr(s, "docker_registry_url", None), getattr(s, "docker_registry_username", None), getattr(s, "docker_registry_password", None)
    if not (url or user or pw):
        return None
    return DockerRegistryIntegration(url or "", user or "", pw or "")


add(Engineering(NAME, _live, lambda: DockerRegistryIntegration("https://registry.example.invalid").tools(), {"registry.tags": _tags}))
