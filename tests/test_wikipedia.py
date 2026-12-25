"""Unit tests for services/wikipedia.py (Wikipedia is mocked)."""

import json
import re
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import unquote

import pytest
import requests
import responses

from services import wikipedia
from services.wikipedia import API_URL, MEDIA_URL, USER_AGENT, fetch_wikipedia_images

SET_INDEX_CATEGORY = 'Category:All set index articles'


@pytest.fixture(autouse=True)
def no_retry_delay(monkeypatch):
    monkeypatch.setattr(wikipedia, 'RETRY_DELAY', 0)


class FakeWikipedia:
    """Answers the three request types the app makes, from a dict of articles."""

    def __init__(self, articles, disambiguation=(), set_index=(), redirects=None, search=()):
        self.articles = articles
        self.disambiguation = disambiguation
        self.set_index = set_index
        self.redirects = redirects or {}
        self.search = search
        responses.add_callback(responses.GET, API_URL, self._api)
        responses.add_callback(responses.GET, re.compile(re.escape(MEDIA_URL)), self._media)

    def _page(self, title, params):
        page = {'title': title}
        if title in self.set_index and params.get('clcategories') == SET_INDEX_CATEGORY:
            page['categories'] = [{'title': SET_INDEX_CATEGORY}]
        if title in self.disambiguation:
            page['pageprops'] = {'disambiguation': ''}
        elif title not in self.articles:
            page['missing'] = True
        elif self.articles[title] and 'pageimages' in params['prop']:
            page['pageimage'] = self.articles[title][0][0]
        return page

    def _api(self, request):
        params = request.params
        if params.get('prop') == 'imageinfo':
            pages = [{'title': t, 'imageinfo': [{
                'url': f'https://img.test/full/{t[5:]}',
                'thumburl': f'https://img.test/{params["iiurlwidth"]}/{t[5:]}',
            }]} for t in reversed(params['titles'].split('|'))]
        elif 'gsrsearch' in params:
            pages = [dict(self._page(t, params), index=i) for i, t in enumerate(self.search, 1)]
        else:
            title = params['titles']
            pages = [self._page(self.redirects.get(title, title), params)]
        return 200, {}, json.dumps({'query': {'pages': pages}})

    def _media(self, request):
        title = unquote(request.url.split('/media-list/')[1]).replace('_', ' ')
        items = [{'title': f'File:{name.replace(" ", "_")}', 'type': 'image',
                  'caption': {'text': caption}} for name, caption in self.articles[title]]
        return 200, {}, json.dumps({'items': items})


def names(result):
    return [url.split('/')[-1] for url in result['images']]


CARS = [('Coventry factory.jpg', 'The factory'), ('E-Type.jpg', 'Jaguar E-Type'),
        ('Logo.svg', ''), ('XK120.jpg', 'Jaguar XK120'), ('XJ.jpg', 'Jaguar XJ')]


class TestFindingTheArticle:

    @responses.activate
    def test_uses_the_suggested_article(self):
        FakeWikipedia({'Jaguar': [('Animal.jpg', '')], 'Jaguar Cars': CARS})

        result = fetch_wikipedia_images('Jaguar', 'car brands', title='Jaguar Cars')

        assert result['source_page'] == 'Jaguar Cars'
        assert result['status'] == 'success'

    @responses.activate
    def test_follows_redirects(self):
        FakeWikipedia({'Lincoln Motor Company': CARS},
                      redirects={'Lincoln (automobile)': 'Lincoln Motor Company'})

        result = fetch_wikipedia_images('Lincoln', 'car brands', title='Lincoln (automobile)')

        assert result['source_page'] == 'Lincoln Motor Company'

    @responses.activate
    @pytest.mark.parametrize('suggested', [None, 'Does not exist', 'Cord'])
    def test_searches_when_the_suggestion_is_unusable(self, suggested):
        """Covers a missing suggestion, a made-up title and a disambiguation page."""
        FakeWikipedia({'Luxury car': [], 'Cord (automobile)': CARS}, disambiguation=['Cord'],
                      search=['Luxury car', 'Cord', 'Cord (automobile)'])

        result = fetch_wikipedia_images('Cord', 'car brands', title=suggested)

        assert result['source_page'] == 'Cord (automobile)'

    @responses.activate
    def test_skips_pages_that_only_list_related_articles(self):
        """Wikipedia's "Rolls-Royce" page is such a list, but not a disambiguation page."""
        FakeWikipedia({'Rolls-Royce': [], 'Rolls-Royce Motor Cars': CARS},
                      set_index=['Rolls-Royce'], search=['Rolls-Royce', 'Rolls-Royce Motor Cars'])

        result = fetch_wikipedia_images('Rolls-Royce', 'car brands', title='Rolls-Royce')

        assert result['source_page'] == 'Rolls-Royce Motor Cars'

    @responses.activate
    def test_search_skips_articles_without_images(self):
        FakeWikipedia({'Rolls-Royce Droptail': [], 'Rolls-Royce Ghost': CARS},
                      search=['Rolls-Royce Droptail', 'Rolls-Royce Ghost'])

        result = fetch_wikipedia_images('Rolls-Royce', 'car brands')

        assert result['source_page'] == 'Rolls-Royce Ghost'

    @responses.activate
    def test_no_article_rather_than_an_unrelated_one(self):
        FakeWikipedia({'Luxury car': CARS}, search=['Luxury car'])

        result = fetch_wikipedia_images('Xyzzy', 'car brands')

        assert result['status'] == 'no_page_found'
        assert result['images'] == []


class TestChoosingImages:

    @responses.activate
    def test_uses_chosen_images_best_first(self):
        FakeWikipedia({'Jaguar Cars': CARS})
        seen = []

        def choose(candidates, count):
            seen.extend(candidates)
            return [3, 1]

        result = fetch_wikipedia_images('Jaguar', title='Jaguar Cars', choose=choose)

        assert names(result) == ['XK120.jpg', 'E-Type.jpg']
        assert ('E-Type.jpg', 'Jaguar E-Type') in seen

    @responses.activate
    @pytest.mark.parametrize('choose', [None, lambda candidates, count: [], lambda candidates, count: 1 / 0])
    def test_falls_back_to_first_photos_in_the_article(self, choose):
        """Covers no chooser, an empty answer and a failing AI call."""
        FakeWikipedia({'Jaguar Cars': CARS})

        result = fetch_wikipedia_images('Jaguar', title='Jaguar Cars', choose=choose)

        assert names(result) == ['Coventry factory.jpg', 'E-Type.jpg', 'XK120.jpg']

    @responses.activate
    def test_returns_resized_images(self):
        FakeWikipedia({'Jaguar Cars': CARS})

        result = fetch_wikipedia_images('Jaguar', title='Jaguar Cars', max_images=1)

        assert result['images'] == ['https://img.test/960/Coventry factory.jpg']

    @responses.activate
    def test_article_without_images(self):
        FakeWikipedia({'Jaguar Cars': []})

        result = fetch_wikipedia_images('Jaguar', title='Jaguar Cars')

        assert result['status'] == 'no_images'
        assert result['source_page'] == 'Jaguar Cars'


class TestFailures:

    @responses.activate
    def test_retries_a_temporary_failure(self):
        responses.add(responses.GET, API_URL, status=429)
        FakeWikipedia({'Jaguar Cars': CARS})

        result = fetch_wikipedia_images('Jaguar', title='Jaguar Cars')

        assert result['status'] == 'success'

    @responses.activate
    @pytest.mark.parametrize('failure', [
        {'status': 429}, {'status': 503}, {'body': requests.ConnectionError('down')}])
    def test_lasting_failure_is_an_error_not_a_missing_page(self, failure):
        responses.add(responses.GET, API_URL, **failure)

        result = fetch_wikipedia_images('Jaguar', title='Jaguar Cars')

        assert result['status'] == 'error'
        assert result['images'] == []
        assert len(responses.calls) == wikipedia.MAX_ATTEMPTS


class TestUserAgent:

    @responses.activate
    def test_user_agent_format(self):
        """User agent should give a project URL as contact info, not a personal email."""
        FakeWikipedia({'Jaguar Cars': CARS})
        fetch_wikipedia_images('Jaguar', title='Jaguar Cars')

        assert "PopQuiz" in USER_AGENT
        assert "https://github.com/" in USER_AGENT
        assert "@" not in USER_AGENT
        assert all(c.request.headers['User-Agent'] == USER_AGENT for c in responses.calls)


def test_connection_is_reused():
    """Opening a new secure connection for each request costs about 100 ms."""
    connections = set()

    class Handler(BaseHTTPRequestHandler):
        protocol_version = 'HTTP/1.1'  # Keeps connections open

        def do_GET(self):
            connections.add(self.client_address)
            self.send_response(200)
            self.send_header('Content-Length', '2')
            self.end_headers()
            self.wfile.write(b'{}')

        def log_message(self, *args):
            pass

    with HTTPServer(('127.0.0.1', 0), Handler) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        for _ in range(3):
            wikipedia.get_json(f'http://127.0.0.1:{server.server_port}/')
        wikipedia.http.close()
        server.shutdown()

    assert len(connections) == 1
