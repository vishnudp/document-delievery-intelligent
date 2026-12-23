"""Advanced level of the platform (P3): readiness, Prometheus metrics, the background loops in one worker process."""
from __future__ import annotations

from fastapi.testclient import TestClient

from app.main import create_app


def test_readiness_and_metrics(make_container, settings):
    settings.metrics_token = None
    c = make_container()
    with TestClient(create_app(c)) as client:
        r = client.get("/api/health/ready")
        assert r.status_code == 200 and r.json()["ready"] and r.json()["database"] is True
        mig = r.json()["migrations"]
        assert mig["at_head"] and mig["database"] == mig["newest"]
        assert set(r.json()) >= {"model", "jobs_running", "embeddings", "loops", "uptime_s"}
        assert client.get("/metrics").status_code == 404                                     # off without METRICS_TOKEN
        c.settings.metrics_token = "s3cret-token"
        assert client.get("/metrics").status_code == 401
        assert client.get("/metrics", headers={"Authorization": "Bearer wrong"}).status_code == 401
        m = client.get("/metrics", headers={"Authorization": "Bearer s3cret-token"})
        assert m.status_code == 200 and m.headers["content-type"].startswith("text/plain")
        assert "docgen_up 1" in m.text and 'docgen_requests_total{method="GET",status="2xx"}' in m.text
        assert "docgen_request_seconds_count" in m.text and "docgen_model_breaker_open 0" in m.text


def test_the_schedules_run_in_one_process(make_container, settings, monkeypatch):
    import app.main as main
    started = []
    monkeypatch.setattr(main, "schedules", lambda c: started.append(c) or [])
    settings.run_loops = False
    with TestClient(create_app(make_container())):
        pass
    assert started == []                                    # a web process without the loops: a worker runs them
    settings.run_loops = True
    with TestClient(create_app(make_container())):
        pass
    assert len(started) == 1
    monkeypatch.undo()
    loops = main.schedules(make_container())
    assert len(loops) == 3
    for x in loops:
        x.close()


# ------------------------------------------------------------------ P1: test a connection before relying on it

from tests.test_delivery_foundation import DEV, PM, di, post  # noqa: E402,F401  (di is a fixture)
from tests.test_delivery_pending import put_config  # noqa: E402


def test_a_connector_can_be_tested_without_changing_anything(di):  # noqa: F811
    d = di
    for m in ("release", "cicd", "qa", "sonarqube"):
        put_config(d, f"module.{m}.enabled", True)
    j = post(d, "/connectors", {"name": "Jenkins", "kind": "jenkins", "settings": {"job": "app/deploy"}}, PM, 201).json()
    r = post(d, f"/connectors/{j['id']}/test", {}, PM, 200).json()
    assert r["mode"] == "mock" and r["read_ok"] and r["records"] >= 1 and "credentials" in r["detail"]
    assert d.client.get(f"{d.base}/deployments").json().get("deployments", []) == []          # a test records nothing
    s = post(d, "/connectors", {"name": "Sonar", "kind": "sonarqube", "settings": {"component": "app"}}, PM, 201).json()
    assert post(d, f"/connectors/{s['id']}/test", {}, PM, 200).json()["records"] >= 3
    assert post(d, f"/connectors/{j['id']}/test", {}, DEV, 403).status_code == 403              # needs delivery_import
