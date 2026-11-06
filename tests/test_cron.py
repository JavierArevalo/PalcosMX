"""The HTTP entry point Vercel Cron uses to run the background job."""


def test_cron_requires_a_configured_secret(client, monkeypatch):
    monkeypatch.delenv("CRON_SECRET", raising=False)
    assert client.get("/api/cron/run").status_code == 503


def test_cron_rejects_a_wrong_or_missing_bearer(client, monkeypatch):
    monkeypatch.setenv("CRON_SECRET", "s3cret")
    assert client.get("/api/cron/run").status_code == 401
    assert client.get("/api/cron/run", headers={"Authorization": "Bearer nope"}).status_code == 401


def test_cron_runs_one_pass(client, monkeypatch):
    monkeypatch.setenv("CRON_SECRET", "s3cret")
    r = client.get("/api/cron/run", headers={"Authorization": "Bearer s3cret"})
    assert r.status_code == 200
    body = r.get_json()
    for key in ("notified", "balances_charged", "deposits_held", "deposits_released", "acceptances_expired"):
        assert key in body
