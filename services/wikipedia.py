"""Wikipedia API integration for fetching images."""

import time
from urllib.parse import quote, unquote

import requests

# Wikimedia policy requires contact info here; a project URL is enough
USER_AGENT = 'PopQuiz/1.0 (https://github.com/bavobbr/top-of-the-pops-agent)'
API_URL = "https://en.wikipedia.org/w/api.php"
MEDIA_URL = "https://en.wikipedia.org/api/rest_v1/page/media-list/"

IMAGE_WIDTH = 960  # A standard Wikimedia size; originals can be over 10 MB
IMAGE_EXTENSIONS = ('.jpg', '.jpeg', '.png', '.gif', '.webp', '.svg')
MAX_CANDIDATES = 60

# What find_article needs to know. Set index articles are lists of related articles, such
# as "Rolls-Royce", that Wikipedia doesn't mark as disambiguation pages.
ARTICLE_PROPS = {
    'prop': 'pageprops|categories|pageimages',
    'clcategories': 'Category:All set index articles',
    'piprop': 'name',
    'pilicense': 'any',
}

# Keeps connections open, which saves about 100 ms per request
http = requests.Session()
http.headers['User-Agent'] = USER_AGENT

MAX_ATTEMPTS = 3
RETRY_DELAY = 0.5  # Seconds, doubled after each attempt


def get_json(url, params=None):
    """GET a JSON response, retrying failures that are likely to be temporary."""
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            response = http.get(url, params=params, timeout=5)
            response.raise_for_status()
            return response.json()
        except requests.RequestException as e:
            status = e.response.status_code if e.response is not None else None
            is_permanent = status is not None and 400 <= status < 500 and status != 429
            if is_permanent or attempt == MAX_ATTEMPTS:
                raise
            time.sleep(RETRY_DELAY * 2 ** (attempt - 1))


def query_pages(**params):
    """Run a MediaWiki query and return its pages."""
    data = get_json(API_URL, {'action': 'query', 'format': 'json', 'formatversion': 2, **params})
    return data.get('query', {}).get('pages', [])


def is_article(page):
    """Whether a page exists and is about one subject."""
    return not (page.get('missing') or page.get('invalid')
                or 'disambiguation' in page.get('pageprops', {})
                or page.get('categories')
                or page['title'].startswith('List of '))


def find_article(item_name, category=None, title=None):
    """Return the title of the article about an item, or None.

    The AI suggests a title because names like "Jaguar" or "Mercury" are ambiguous.
    Search is only a fallback for when that title can't be used.
    """
    def look_up(name):
        pages = query_pages(titles=name, redirects=1, **ARTICLE_PROPS)
        return next((page['title'] for page in pages if is_article(page)), None)

    if title and (found := look_up(title)):
        return found

    if category:
        results = query_pages(generator='search', gsrsearch=f'{item_name} {category}',
                              gsrlimit=5, **ARTICLE_PROPS)
        for page in sorted(results, key=lambda page: page['index']):
            # Unrelated articles are worse than no image
            is_related = item_name.lower() in page['title'].lower()
            if is_article(page) and is_related and page.get('pageimage'):
                return page['title']

    return look_up(item_name)


def list_images(title):
    """List an article's images as (filename, caption), in article order."""
    data = get_json(MEDIA_URL + quote(title.replace(' ', '_'), safe=''))
    images = {}
    for item in data.get('items', []):
        filename = unquote(item.get('title', '')).split(':', 1)[-1].replace('_', ' ')
        if item.get('type') == 'image' and filename.lower().endswith(IMAGE_EXTENSIONS):
            images.setdefault(filename, item.get('caption', {}).get('text', ''))
    return list(images.items())[:MAX_CANDIDATES]


def pick_images(candidates, max_images, choose=None):
    """Return the filenames to show, best first."""
    if choose and candidates:
        try:
            chosen = choose(candidates, max_images)
            if chosen:
                return [candidates[i][0] for i in chosen]
        except Exception as e:
            print(f"Error choosing images, using the first ones instead: {e}")

    # Photos before SVGs, which are mostly logos and icons
    filenames = [filename for filename, _ in candidates]
    return sorted(filenames, key=lambda name: name.lower().endswith('.svg'))[:max_images]


def get_image_urls(filenames):
    """Get resized image URLs, in the same order as the filenames."""
    pages = query_pages(titles='|'.join(f'File:{name}' for name in filenames),
                        prop='imageinfo', iiprop='url', iiurlwidth=IMAGE_WIDTH)
    urls = {}
    for page in pages:
        for info in page.get('imageinfo', []):
            urls[page['title']] = info.get('thumburl') or info['url']
    return [urls[f'File:{name}'] for name in filenames if f'File:{name}' in urls]


def fetch_wikipedia_images(item_name, category=None, max_images=3, title=None, choose=None):
    """
    Fetch images from Wikipedia for the given item.

    Args:
        - title: suggested article title, used when it exists
        - choose: function that takes (candidates, count), with candidates as
          (filename, caption) pairs, and returns the positions of the best ones

    Returns a dict with:
        - images: list of image URLs
        - source_page: Wikipedia page title used
        - status: 'success' | 'no_page_found' | 'no_images' | 'error'
        - error: error message if status is 'error'
    """
    result = {'images': [], 'source_page': None, 'status': 'no_page_found'}

    try:
        article = find_article(item_name, category, title)
        if not article:
            return result
        result['source_page'] = article

        filenames = pick_images(list_images(article), max_images, choose)
        if filenames:
            result['images'] = get_image_urls(filenames)
        result['status'] = 'success' if result['images'] else 'no_images'

    except Exception as e:
        print(f"Error fetching Wikipedia images for '{item_name}': {e}")
        result['status'] = 'error'
        result['error'] = str(e)

    return result
