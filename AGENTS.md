# AI Agent Guidelines

This document helps AI coding agents (Claude, Codex, Gemini, etc.) understand the project structure, coding conventions, and how to work effectively with this codebase.

## Project Overview

**Top of the Pops** is a Flask-based visual learning app that generates quizzes using Google's Gemini AI and fetches images from Wikipedia. It's a monolithic single-page application. The server keeps no visitor state.

## Architecture

```
popquiz/
├── app.py              # Flask routes and app setup (~190 lines)
├── services/           # Backend service modules
│   ├── __init__.py
│   ├── cache.py        # Shared cache for AI answers (~30 lines)
│   ├── gemini.py       # Gemini AI integration (~250 lines)
│   ├── wikipedia.py    # Wikipedia image fetching (~150 lines)
│   └── content.py      # Markdown rendering, language support (~70 lines)
├── requirements.txt    # Python dependencies
├── templates/
│   ├── index.html      # Single-page frontend (Alpine.js + Tailwind CSS)
│   └── _ui.html        # Jinja macros for repeated parts (pop-up, buttons, icons)
├── static/
│   ├── app.js          # Alpine.js component logic
│   ├── favicon.svg     # App icon
│   └── og-image.svg    # Social sharing image
├── Dockerfile          # Cloud Run deployment
└── .env                # Environment variables (not committed)
```

### Service Modules

- **services/cache.py**: In-memory cache for AI answers, shared by all visitors
- **services/gemini.py**: AI model configuration, prompt generation, JSON parsing, choosing images
- **services/wikipedia.py**: Finding the article, listing its images, resized image URLs
- **services/content.py**: Markdown→HTML conversion, language instructions

## Coding Style

### Python (app.py)

- **Framework**: Flask 3.x with function-based views
- **Formatting**: 4-space indentation, ~100 char line length
- **Imports**: Standard library first, then third-party, then local
- **Error handling**: Try/except with specific exception types, return JSON errors with appropriate HTTP codes
- **Comments**: Minimal, code should be self-documenting; use comments for "why" not "what"

```python
# Good: Explains why
# Fix unquoted values that contain letters (e.g., "9e eeuw", "circa 1500")
fixed = re.sub(pattern, replacement, text)

# Bad: Explains what (obvious from code)
# Apply regex substitution
fixed = re.sub(pattern, replacement, text)
```

### JavaScript (static/app.js)

- **Framework**: Alpine.js 3.x (reactive, declarative)
- **Pattern**: Single Alpine component returned by `popquiz()` function
- **State**: All state in the component object, no external stores
- **Async**: Use async/await for API calls
- **Error handling**: Try/catch with user-friendly error messages
- **Address**: A quiz has its own address (`?category=...`). `openAddress()` shows what belongs to
  it, `updateAddress()` changes it; change screens through these so Back keeps working

### HTML (templates/index.html)

- **Templating**: Jinja2 (minimal usage; macros in `_ui.html` for repeated parts)
- **Styling**: Tailwind CSS via CDN, inline classes
- **Reactivity**: Alpine.js directives (x-data, x-show, x-for, @click, etc.)
- **No build step**: All dependencies loaded via CDN

## Key Patterns

### API Response Format

All API endpoints return JSON:
```python
# Success
return jsonify({'key': 'value'}), 200

# Error
return jsonify({'error': 'message'}), 400  # or 429, 500
```

### Caching

AI answers are cached in memory and shared by all visitors. The key must contain everything a
visitor can put in the prompt; otherwise one visitor's answer shows up in another's quiz:
```python
key = ('details', item, category, language, tuple(properties))
if result := cache.get(key):
    return jsonify(result)
```

The browser also keeps the cards of the current quiz and loads the next one in advance
(`fetchCard` and `preloadNextCard` in `static/app.js`).

### Gemini AI Calls

All calls go through `ask_gemini()` in `services/gemini.py`, which uses the `google-genai` SDK
and always asks for JSON. Pass a schema unless the properties are dynamic:

```python
result = json.loads(ask_gemini(prompt, LIST_SCHEMA))
result = parse_json_response(ask_gemini(prompt))  # No schema, so it may need the json5 fallback
```

### Wikipedia API

Always include User-Agent header:
```python
headers = {
    'User-Agent': 'PopQuiz/1.0 (https://github.com/bavobbr/top-of-the-pops-agent)'
}
response = requests.get(url, params=params, headers=headers, timeout=10)
```

## Testing

### Running Tests

```bash
# Install test dependencies
pip install -r requirements-test.txt

# Run all tests
pytest

# Run with coverage
pytest --cov=services --cov=app --cov-report=term-missing

# Run only unit tests (no API key needed)
pytest tests/test_app.py tests/test_cache.py tests/test_rate_limit.py tests/test_content.py tests/test_gemini.py tests/test_wikipedia.py

# Run frontend tests (requires Node.js, no packages)
node --test tests/app.test.js

# Run integration tests (requires GOOGLE_AI_STUDIO_KEY)
pytest tests/test_integration.py
```

### Test Structure

```
tests/
├── conftest.py           # Pytest fixtures (Flask test client)
├── app.test.js           # Unit tests for cards, navigation and sharing in static/app.js (24 tests)
├── test_app.py           # Unit tests for API error handling, details and caching (20 tests)
├── test_cache.py         # Unit tests for the shared cache (2 tests)
├── test_rate_limit.py    # Unit tests for per-visitor rate limits (6 tests)
├── test_content.py       # Unit tests for markdown/language (33 tests)
├── test_gemini.py        # Unit tests for JSON parsing, prompts and requests (27 tests)
├── test_wikipedia.py     # Unit tests for Wikipedia images (20 tests)
└── test_integration.py   # Integration tests for API endpoints (17 tests)
```

### Test Categories

1. **Unit tests** (no external dependencies):
   - `test_app.py`: AI failures are logged, not shown to users
   - `test_rate_limit.py`: Limits apply per visitor IP, faked addresses are ignored
   - `test_content.py`: Markdown rendering, HTML sanitization, language instructions
   - `test_gemini.py`: JSON parsing, unquoted value fixing, edge cases
   - `test_wikipedia.py`: Finding articles, choosing images, retries (Wikipedia is mocked)

2. **Integration tests** (require API key):
   - `test_integration.py`: Full API endpoint tests with real Gemini and Wikipedia calls
   - Skipped automatically if `GOOGLE_AI_STUDIO_KEY` not set

### Adding New Tests

When adding features, add corresponding tests:
- Unit tests for pure functions in `services/`
- Integration tests for API endpoint behavior
- Use `responses` library to mock HTTP calls in unit tests

## Common Tasks

### Adding a New API Endpoint

1. Add route in `app.py`:
```python
@app.route('/api/new-endpoint', methods=['POST'])
@limiter.limit("10 per minute")
def new_endpoint():
    data = request.json
    # Validate input
    # Process
    return jsonify(result)
```

2. Add frontend call in `static/app.js`:
```javascript
async newMethod() {
    const response = await fetch('/api/new-endpoint', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ key: value })
    });
    const data = await response.json();
    // Handle response
}
```

### Modifying Gemini Prompts

Prompts are inline strings in `app.py`. Key considerations:
- Request JSON output explicitly
- Item details include `wikipedia_title`, the article used for images
- For non-English: request `english_name` and `english_category` for image search
- Include JSON formatting rules to avoid parse errors

### Adding Dependencies

1. Add to `requirements.txt` with pinned version
2. Update Dockerfile if needed (usually not)
3. Import in `app.py`

## Environment Variables

Required in `.env`:
```
GOOGLE_AI_STUDIO_KEY=your_api_key
```

## Deployment

**Important for AI Agents**: Do NOT deploy automatically. Deployments interrupt the live service and should be triggered by the user. Instead:
1. Commit and push your changes
2. Inform the user that changes are ready to deploy
3. Let the user run the deployment command themselves

```bash
# Local development
python app.py

# Local Docker
docker build -t popquiz .
docker run -p 8080:8080 -e GOOGLE_AI_STUDIO_KEY=key popquiz

# Google Cloud Run (run by user, not by AI agents)
gcloud config set project popquiz-484514
gcloud run deploy top-of-the-pops --source . --region us-central1 --allow-unauthenticated --set-env-vars=GOOGLE_AI_STUDIO_KEY=XXX
```

**Live URL**: https://top-of-the-pops-655271433629.us-central1.run.app

## Known Limitations

1. **No database**: The cache is kept in memory and lost on restart
2. **No auth**: Public API, protected only by rate limiting

## Security Considerations

- Rate limiting per visitor IP (per /64 network for IPv6) on all API endpoints. On Cloud Run
  the IP is the last `X-Forwarded-For` entry; adding a load balancer or CDN in front means
  updating `trust_cloud_run_proxy` in `app.py`
- CORS protection (same-origin only)
- HTML sanitization for AI-generated markdown
- Input length limits on all user inputs, and a 64 KB limit on requests
- AI output is untrusted: shared links (`?category=...`) can steer the prompt. Anything shown
  with `x-html` must go through `render_markdown_in_result` first
- No visitor data is stored on the server
