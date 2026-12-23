"""Unit tests for API error handling (no external dependencies)."""

import pytest

import app as app_module

PROVIDER_ERROR = '429 Your prepayment credits are depleted. See https://aistudio.google.com/billing'


def raise_provider_error(*args, **kwargs):
    raise RuntimeError(PROVIDER_ERROR)


@pytest.fixture(autouse=True)
def no_rate_limit(monkeypatch):
    """Keep these requests from using up the integration tests' rate limits."""
    monkeypatch.setattr(app_module.limiter, 'enabled', False)


@pytest.mark.parametrize('function_name, url, payload', [
    ('generate_subcategories', '/api/subcategories', {'category': 'Music'}),
    ('generate_item_list', '/api/generate-list', {'category': 'rock bands', 'count': 5}),
    ('generate_item_details', '/api/get-item-details', {'item': 'Queen', 'category': 'rock bands'}),
])
def test_ai_failure_is_logged_but_not_exposed(
        client, monkeypatch, capsys, function_name, url, payload):
    """Users get a friendly message; the provider's error only goes to the server log."""
    monkeypatch.setattr(app_module, function_name, raise_provider_error)

    response = client.post(url, json=payload)

    assert response.status_code == 500
    assert response.get_json() == {'error': app_module.AI_ERROR_MESSAGE}
    assert PROVIDER_ERROR in capsys.readouterr().out


def test_suggestions_failure_is_logged_and_uses_fallback(client, monkeypatch, capsys):
    """The fallback list hides AI failures from users, so they must show up in the log."""
    monkeypatch.setattr(app_module, 'suggestions_cache', [])
    monkeypatch.setattr(app_module, 'generate_suggestions', raise_provider_error)

    response = client.get('/api/suggestions')

    assert response.status_code == 200
    assert len(response.get_json()['suggestions']) == 20
    assert PROVIDER_ERROR in capsys.readouterr().out
