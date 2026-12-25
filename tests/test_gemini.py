"""Unit tests for services/gemini.py."""

import os
import subprocess
import sys
from types import SimpleNamespace

import pytest
from services import gemini
from services.gemini import parse_json_response


class TestParseJsonResponse:
    """Tests for parse_json_response function."""

    def test_valid_json(self):
        """Should parse valid JSON correctly."""
        text = '{"name": "Test", "value": 42}'
        result = parse_json_response(text)
        assert result == {"name": "Test", "value": 42}

    def test_valid_json_with_array(self):
        """Should parse JSON with arrays."""
        text = '{"items": ["a", "b", "c"]}'
        result = parse_json_response(text)
        assert result == {"items": ["a", "b", "c"]}

    def test_unquoted_string_value(self):
        """Should fix unquoted string values like '9e eeuw'."""
        text = '{"founded_year": 9e eeuw, "name": "Test"}'
        result = parse_json_response(text)
        assert result["founded_year"] == "9e eeuw"
        assert result["name"] == "Test"

    def test_unquoted_value_with_numbers(self):
        """Should fix unquoted values that contain numbers and text."""
        text = '{"population": 3.2 million}'
        result = parse_json_response(text)
        assert result["population"] == "3.2 million"

    def test_unquoted_value_at_end(self):
        """Should fix unquoted values at end of object."""
        text = '''{
            "name": "Madrid",
            "founded": 9th century
        }'''
        result = parse_json_response(text)
        assert result["founded"] == "9th century"

    def test_mixed_quoted_and_unquoted(self):
        """Should handle mix of quoted and unquoted values."""
        text = '''{
            "name": "Paris",
            "founded": circa 250 BC,
            "country": "France"
        }'''
        result = parse_json_response(text)
        assert result["name"] == "Paris"
        assert result["founded"] == "circa 250 BC"
        assert result["country"] == "France"

    def test_nested_objects(self):
        """Should handle nested objects."""
        text = '{"outer": {"inner": "value"}}'
        result = parse_json_response(text)
        assert result == {"outer": {"inner": "value"}}

    def test_boolean_values(self):
        """Should preserve boolean values."""
        text = '{"active": true, "deleted": false}'
        result = parse_json_response(text)
        assert result["active"] is True
        assert result["deleted"] is False

    def test_null_values(self):
        """Should preserve null values."""
        text = '{"value": null}'
        result = parse_json_response(text)
        assert result["value"] is None

    def test_numeric_values(self):
        """Should preserve numeric values."""
        text = '{"integer": 42, "float": 3.14}'
        result = parse_json_response(text)
        assert result["integer"] == 42
        assert result["float"] == 3.14

    def test_array_response(self):
        """Should parse array responses."""
        text = '["item1", "item2", "item3"]'
        result = parse_json_response(text)
        assert result == ["item1", "item2", "item3"]

    def test_unicode_content(self):
        """Should handle unicode characters."""
        text = '{"city": "東京", "country": "日本"}'
        result = parse_json_response(text)
        assert result["city"] == "東京"
        assert result["country"] == "日本"

    def test_special_characters_in_strings(self):
        """Should handle special characters in quoted strings."""
        text = '{"text": "Hello, \\"world\\"!"}'
        result = parse_json_response(text)
        assert result["text"] == 'Hello, "world"!'

    def test_empty_object(self):
        """Should parse empty object."""
        text = '{}'
        result = parse_json_response(text)
        assert result == {}

    def test_empty_array(self):
        """Should parse empty array."""
        text = '[]'
        result = parse_json_response(text)
        assert result == []

    def test_whitespace_handling(self):
        """Should handle various whitespace."""
        text = '''
        {
            "name"  :  "Test"  ,
            "value" :  42
        }
        '''
        result = parse_json_response(text)
        assert result["name"] == "Test"
        assert result["value"] == 42

    def test_invalid_json_raises(self):
        """Should raise error for completely invalid JSON."""
        text = 'not json at all'
        with pytest.raises((ValueError, Exception)):
            parse_json_response(text)


class FakeGemini:
    """Stands in for the Gemini client and remembers the request."""

    def __init__(self, text, finish_reason='STOP'):
        self.models = self
        self.response = SimpleNamespace(
            text=text, candidates=[SimpleNamespace(finish_reason=finish_reason)])

    def generate_content(self, *, model, contents, config):
        self.model = model
        self.prompt = contents
        self.config = config
        return self.response


@pytest.fixture
def fake_gemini(monkeypatch):
    """Make Gemini answer with the given text."""
    def answer_with(text, **kwargs):
        fake = FakeGemini(text, **kwargs)
        monkeypatch.setattr(gemini, 'client', fake)
        return fake
    return answer_with


class TestChooseImages:
    """Tests for choose_images function."""

    CANDIDATES = [('Factory.jpg', 'The factory'), ('E-Type.jpg', 'Jaguar E-Type'), ('XK120.jpg', '')]

    def test_returns_chosen_positions(self, fake_gemini):
        fake = fake_gemini('{"images": [2, 1]}')

        assert gemini.choose_images('Jaguar', 'car brands', self.CANDIDATES, 3) == [2, 1]
        assert '1. E-Type.jpg | Jaguar E-Type' in fake.prompt
        assert 'car brands' in fake.prompt

    def test_drops_invalid_and_repeated_positions(self, fake_gemini):
        fake_gemini('{"images": [99, -1, 1, 1, 0, 2]}')

        assert gemini.choose_images('Jaguar', 'car brands', self.CANDIDATES, 2) == [1, 0]


def test_details_prompt_asks_for_the_wikipedia_article(fake_gemini):
    fake = fake_gemini('{"name": "Jaguar"}')

    gemini.generate_item_details('Jaguar', 'car brands', [], 'en', '')

    assert '"wikipedia_title"' in fake.prompt


class TestGeminiRequests:
    """Tests for the settings sent to Gemini."""

    @pytest.mark.parametrize('call, schema, temperature', [
        (lambda: gemini.generate_suggestions(), gemini.SUGGESTIONS_SCHEMA, None),
        (lambda: gemini.generate_subcategories('Music'), gemini.SUGGESTIONS_SCHEMA, 1.5),
        (lambda: gemini.generate_item_list('bands', 5, ''), gemini.LIST_SCHEMA, None),
        (lambda: gemini.generate_item_details('Queen', 'bands', [], 'en', ''), None, None),
        (lambda: gemini.choose_images('Queen', 'bands', [('a.jpg', '')], 1),
         gemini.IMAGES_SCHEMA, None),
    ], ids=['suggestions', 'subcategories', 'list', 'details', 'images'])
    def test_asks_for_json(self, fake_gemini, call, schema, temperature):
        fake = fake_gemini('{"images": []}')

        call()

        assert fake.model == gemini.GEMINI_MODEL
        assert fake.config.response_mime_type == 'application/json'
        assert fake.config.response_schema == schema
        assert fake.config.temperature == temperature

    def test_blocked_answer_raises_with_the_reason(self, fake_gemini):
        fake_gemini(None, finish_reason='SAFETY')

        with pytest.raises(ValueError, match='SAFETY'):
            gemini.generate_suggestions()


def test_app_starts_without_an_api_key():
    env = {**os.environ, 'GOOGLE_AI_STUDIO_KEY': '', 'GOOGLE_API_KEY': '', 'GEMINI_API_KEY': ''}

    result = subprocess.run([sys.executable, '-c', 'import services.gemini'],
                            env=env, capture_output=True, text=True)

    assert result.returncode == 0, result.stderr
