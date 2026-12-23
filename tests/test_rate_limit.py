"""Unit tests for per-visitor rate limiting (no external dependencies)."""

import pytest

import app as app_module

LIMIT = 10  # /api/suggestions allows 10 requests per minute


@pytest.fixture(autouse=True)
def isolated_app(monkeypatch):
    """Start with fresh limits, no AI calls, and restore the WSGI app afterwards."""
    monkeypatch.setattr(app_module, 'suggestions_cache', ['rock bands'])
    monkeypatch.setattr(app_module.app, 'wsgi_app', app_module.app.wsgi_app)
    app_module.limiter.reset()
    yield
    app_module.limiter.reset()


@pytest.fixture
def cloud_run(monkeypatch):
    monkeypatch.setenv('K_SERVICE', 'top-of-the-pops')
    app_module.trust_cloud_run_proxy(app_module.app)


def status_for(client, forwarded_for):
    return client.get('/api/suggestions', headers={'X-Forwarded-For': forwarded_for}).status_code


def test_visitors_on_cloud_run_have_separate_limits(client, cloud_run):
    for _ in range(LIMIT):
        assert status_for(client, '203.0.113.1') == 200

    assert status_for(client, '203.0.113.1') == 429
    assert status_for(client, '203.0.113.2') == 200


def test_faked_address_does_not_bypass_limit_on_cloud_run(client, cloud_run):
    """The proxy appends the real address, so anything before it is visitor-supplied."""
    for i in range(LIMIT):
        assert status_for(client, f'198.51.100.{i}, 203.0.113.1') == 200

    assert status_for(client, '198.51.100.99, 203.0.113.1') == 429


def test_forwarded_header_is_ignored_outside_cloud_run(client, monkeypatch):
    """Without a trusted proxy the whole header is visitor-supplied."""
    monkeypatch.delenv('K_SERVICE', raising=False)
    app_module.trust_cloud_run_proxy(app_module.app)

    for i in range(LIMIT):
        assert status_for(client, f'198.51.100.{i}') == 200

    assert status_for(client, '198.51.100.99') == 429
