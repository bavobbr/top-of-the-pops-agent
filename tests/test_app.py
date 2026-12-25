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


@pytest.fixture
def details_calls(monkeypatch):
    """Stub the AI details call and count how often it runs."""
    calls = []

    def fake_details(item, *args):
        calls.append(item)
        return {'name': item, 'description': 'A car brand', 'properties': {},
                'wikipedia_title': 'Jaguar Cars'}

    monkeypatch.setattr(app_module, 'generate_item_details', fake_details)
    return calls


def stub_images(monkeypatch, status, images=()):
    calls = []

    def fake_fetch(item, category=None, **kwargs):
        calls.append({'item': item, 'category': category, **kwargs})
        return {'images': list(images), 'status': status, 'source_page': 'Jaguar Cars'}

    monkeypatch.setattr(app_module, 'fetch_wikipedia_images', fake_fetch)
    return calls


def test_details_use_the_article_named_by_the_ai(client, monkeypatch, details_calls):
    image_calls = stub_images(monkeypatch, 'success', ['https://img.test/a.jpg'])

    response = client.post('/api/get-item-details', json={'item': 'Jaguar', 'category': 'car brands'})

    assert image_calls[0]['title'] == 'Jaguar Cars'
    assert response.get_json()['images'] == ['https://img.test/a.jpg']
    assert 'wikipedia_title' not in response.get_json()


@pytest.mark.parametrize('status, expected_calls', [('success', 1), ('error', 2)])
def test_details_are_remembered_unless_images_failed(
        client, monkeypatch, details_calls, status, expected_calls):
    stub_images(monkeypatch, status)

    for _ in range(2):
        client.post('/api/get-item-details', json={'item': 'Jaguar', 'category': 'car brands'})

    assert len(details_calls) == expected_calls


@pytest.mark.parametrize('url', [
    '/api/subcategories', '/api/generate-list', '/api/get-item-details'])
def test_oversized_request_is_refused(client, url):
    """Parsing a huge request can use up all of the server's memory."""
    response = client.post(url, json={'category': 'x' * 100_000, 'item': 'x'})

    assert response.status_code == 413
    assert response.get_json() == {'error': 'Request is too large'}
