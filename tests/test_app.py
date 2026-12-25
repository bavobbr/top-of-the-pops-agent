"""Unit tests for API error handling (no external dependencies)."""

import json
import re

import pytest

import app as app_module
from services.cache import Cache

PROVIDER_ERROR = '429 Your prepayment credits are depleted. See https://aistudio.google.com/billing'


def raise_provider_error(*args, **kwargs):
    raise RuntimeError(PROVIDER_ERROR)


@pytest.fixture(autouse=True)
def no_rate_limit(monkeypatch):
    """Keep these requests from using up the integration tests' rate limits."""
    monkeypatch.setattr(app_module.limiter, 'enabled', False)


@pytest.fixture(autouse=True)
def empty_cache(monkeypatch):
    monkeypatch.setattr(app_module, 'cache', Cache(max_entries=100))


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


CARD = {'item': 'Mercury', 'category': 'planets', 'properties': ['size'], 'language': 'en'}


def test_details_are_shared_between_visitors(app, monkeypatch, details_calls):
    stub_images(monkeypatch, 'success')

    answers = [app.test_client().post('/api/get-item-details', json=CARD).get_json()
               for _ in range(2)]

    assert answers[0] == answers[1]
    assert len(details_calls) == 1


@pytest.mark.parametrize('difference', [
    {'category': 'elements'}, {'properties': ['colour']}, {'language': 'nl'}])
def test_details_for_another_quiz_are_kept_apart(client, monkeypatch, details_calls, difference):
    """Mercury is a planet in one quiz and an element in another."""
    stub_images(monkeypatch, 'success')

    client.post('/api/get-item-details', json=CARD)
    client.post('/api/get-item-details', json={**CARD, **difference})

    assert len(details_calls) == 2


@pytest.mark.parametrize('function_name, url, payload, answer', [
    ('generate_item_list', '/api/generate-list', {'category': 'bands', 'count': 5},
     {'items': ['Queen'], 'properties': ['genre']}),
    ('generate_subcategories', '/api/subcategories', {'category': 'Music'},
     {'suggestions': ['80s bands']}),
])
@pytest.mark.parametrize('is_empty, expected_calls', [(False, 1), (True, 2)])
def test_answers_are_shared_unless_empty(
        app, monkeypatch, function_name, url, payload, answer, is_empty, expected_calls):
    calls = []

    def fake_generate(*args):
        calls.append(args)
        return {key: [] for key in answer} if is_empty else answer

    monkeypatch.setattr(app_module, function_name, fake_generate)

    answers = [app.test_client().post(url, json=payload).get_json() for _ in range(2)]

    assert answers[0] == answers[1]
    assert len(calls) == expected_calls


def test_page_shows_the_broad_categories(client):
    page = client.get('/').get_data(as_text=True)

    listed = re.search(r"x-for='category in (.*?)'", page)[1]
    assert json.loads(listed) == app_module.BROAD_CATEGORIES


def test_no_cookies_are_set(client):
    response = client.post('/api/generate-list', json={'category': ''})

    assert 'Set-Cookie' not in response.headers
