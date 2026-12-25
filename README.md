# Top of the Pops

An AI-powered visual learning application that helps users study ranked lists across various categories using generative AI and Wikipedia imagery.

## Features

- **Dynamic Quiz Generation**: Select any category (movie stars, car brands, Nobel Prize winners, etc.) and specify how many items to study (5-50)
- **AI-Generated Content**: Uses Google's Gemini 3.5 Flash-Lite model to create ranked lists with contextually relevant properties
- **Multi-Language Support**: Content available in 20 languages (English, Spanish, French, German, Dutch, Japanese, Chinese, and more)
- **Visual Flashcards**: Displays items with up to 3 images fetched from Wikipedia, descriptions, and structured facts
- **Interactive Navigation**: Browse items with buttons, arrow keys or swiping, randomly, or via an item list modal
- **Shareable Quizzes**: Each quiz has its own link, and the browser's Back and Forward buttons work
- **Smart Image Selection**: AI finds the right Wikipedia article and picks its most recognisable images
- **URL Sharing**: Share quizzes via URL parameters (category, count, language)
- **Fast Navigation**: Loads the next flashcard in advance, and shares generated content between visitors
- **AI Category Suggestions**: Provides 20 diverse category ideas on the home screen
- **Markdown Rendering**: AI-generated content rendered with proper formatting (bold, italics, lists)
- **Wikipedia Attribution**: Shows source page and links to Wikipedia for further reading

## Tech Stack

### Backend
- **Framework**: Flask 3.1.3
- **AI**: Google Gen AI SDK (Gemini 3.5 Flash-Lite) with JSON schema enforcement
- **External APIs**: Wikipedia API (English)
- **Content Processing**: Markdown + Bleach (server-side rendering with HTML sanitization)
- **JSON Parsing**: json5 fallback for lenient parsing of AI responses
- **Runtime**: Python 3.11

### Frontend
- **Styling**: Tailwind CSS (CDN)
- **Reactivity**: Alpine.js 3.x
- **Fonts**: Righteous (display), Space Mono (monospace)
- **Design**: Retro 80s/90s aesthetic

### Deployment
- **Containerization**: Docker (python:3.11-slim)
- **Server**: Gunicorn
- **Platform**: Google Cloud Run

## Architecture

```
popquiz/
├── app.py                  # Flask routes and app setup
├── services/               # Backend service modules
│   ├── cache.py            # Shared cache for AI answers
│   ├── gemini.py           # Gemini AI integration
│   ├── wikipedia.py        # Wikipedia image fetching
│   └── content.py          # Markdown rendering, language support
├── requirements.txt        # Python dependencies
├── .env                    # Environment config (GOOGLE_AI_STUDIO_KEY)
├── Dockerfile              # Cloud Run deployment config
├── templates/
│   ├── index.html          # Single-page application
│   └── _ui.html            # Repeated page parts (pop-up, icons)
└── static/
    └── app.js              # Alpine.js frontend logic
```

**Pattern**: Modular Flask app with a single-page frontend. Backend split into focused service modules. The server keeps no visitor state: the browser sends the category, language and properties with each request, and AI answers are cached in memory for all visitors.

### Quiz Flow

```mermaid
flowchart TD
    A[User opens app] --> B[Load suggestions]
    B --> C{Cached?}
    C -->|No| D[Gemini AI: Generate 20 categories]
    C -->|Yes| E[Return cached suggestions]
    D --> E
    E --> F[User selects/enters category]
    F --> G[User sets item count 5-50]
    G --> H[Click 'Start Learning']
    H --> I[Gemini AI: Generate ranked list + properties, or use cached list]
    I --> K[Load first item details]
    K --> L[Display flashcard, load the next one in advance]
    L --> M{User action}
    M -->|Next / Previous| N[Load next or previous item]
    M -->|Random| O[Load random item]
    M -->|Select from list| P[Load selected item]
    M -->|New topic| F
    N --> L
    O --> L
    P --> L
```

### Item Detail Query Flow

```mermaid
sequenceDiagram
    participant U as User
    participant F as Frontend
    participant B as Backend
    participant G as Gemini AI
    participant W as Wikipedia API

    U->>F: Click item / Next / Random
    F->>B: POST /api/get-item-details

    Note over B: Check shared cache

    alt Cached
        B-->>F: Return cached result
    else Not cached
        B->>G: Generate item details
        alt Non-English language
            G-->>B: {name, description, properties, wikipedia_title, english_name, english_category}
            Note over B: Extract English fields for image search
        else English
            G-->>B: {name, description, properties, wikipedia_title}
        end

        Note over B: Render markdown to HTML
        Note over B: Sanitize with Bleach

        Note over B: Image selection
        B->>W: Look up article (search if the title is unusable)
        W-->>B: Page title
        B->>W: List the article's images and captions
        W-->>B: Image list
        B->>G: Choose the best 3
        G-->>B: Image numbers
        B->>W: Get resized image URLs (imageinfo API)
        W-->>B: Final image URLs

        Note over B: Cache result (unless images failed)
        B-->>F: {name, description, properties, images, image_source}
    end

    F->>U: Render flashcard with images
```

### Wikipedia Image Algorithm

The app uses a multi-stage algorithm to fetch relevant images from English Wikipedia:

**0. Language Handling**

For non-English content, item names are translated (e.g., "Paris" → "Parijs" in Dutch). Since we use English Wikipedia for the best image coverage, the AI provides English equivalents (`english_name`, `english_category`) which are used for image search while keeping displayed content in the user's language.

**1. Finding the Article**

Names are often ambiguous: "Jaguar" is an animal and a car brand, "Mercury" a planet and a god. The AI knows the quiz category, so it names the exact article (`wikipedia_title`, e.g. "Jaguar Cars") together with the item details.

If that article doesn't exist, or only points to other articles (a disambiguation or set index page), the app searches for the item name plus category and takes the first article that has an image and the item name in its title. If that fails too, it tries the bare item name. It shows no image rather than one from an unrelated article.

**2. Choosing the Images**

The article's images (up to 60) are listed with their captions, and the AI picks the best 3 for the quiz category, most recognisable first. If that call fails, the first photos in the article are used.

**3. Resizing**

Images are requested at 960px wide, because originals can be over 10 MB.

**4. Failures**

Temporary failures are retried twice. If Wikipedia still can't be reached, the details are shown without images and not cached, so the next visit tries again.

**5. Result**

Returns up to 3 images along with metadata:
- `images`: List of image URLs
- `source_page`: Wikipedia page title used
- `image_status`: `success` | `no_page_found` | `no_images` | `error`

## API Endpoints

| Method | Endpoint | Purpose | Rate Limit |
|--------|----------|---------|------------|
| GET | `/` | Serve main HTML | - |
| GET | `/api/suggestions` | Get 20 category suggestions | 10/min |
| POST | `/api/generate-list` | Generate ranked item list for category | 5/min, 20/hr |
| POST | `/api/get-item-details` | Get details + images for specific item | 30/min |

## Security

- **Rate Limiting**: Flask-Limiter protects against API abuse with per-endpoint limits
- **CORS Protection**: API endpoints reject cross-origin requests
- **Input Validation**: Category and item inputs are length-limited and sanitized
- **HTML Sanitization**: Markdown output sanitized with Bleach (whitelist: `strong`, `em`, `p`, `ul`, `ol`, `li`, `br`)
- **No Visitor Data**: No sessions or session cookies; the cache only holds generated content
- **Security Headers**: X-Frame-Options and X-Content-Type-Options set on all responses

## Setup

### Prerequisites
- Python 3.11+
- Google AI Studio API key

### Installation

1. Clone the repository:
   ```bash
   git clone <repository-url>
   cd popquiz
   ```

2. Create a virtual environment:
   ```bash
   python -m venv venv
   source venv/bin/activate  # On Windows: venv\Scripts\activate
   ```

3. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```

4. Create `.env` file with your API key:
   ```
   GOOGLE_AI_STUDIO_KEY=your_api_key_here
   ```

5. Run the application:
   ```bash
   python app.py
   ```

   The app will be available at `http://localhost:5000`

## Docker Deployment

Build and run locally:
```bash
docker build -t popquiz .
docker run -p 8080:8080 -e GOOGLE_AI_STUDIO_KEY=your_key popquiz
```

Deploy to Google Cloud Run:
```bash
gcloud run deploy popquiz --source . --allow-unauthenticated
```

## Usage

1. Enter a category (e.g., "greatest rock bands of all time") or select from AI suggestions
2. Choose your preferred language from the dropdown (20 languages available)
3. Adjust the slider to choose how many items (5-50)
4. Click "Generate Quiz" to create the study set
5. Browse through items using Next/Random buttons or the item list
6. View images, descriptions, and properties for each item
7. Share your quiz using the URL (automatically updated with category, count, and language)
8. Start a new quiz anytime with the "New Quiz" button

### URL Sharing

Quizzes can be shared via URL parameters:
```
https://yourapp.com/?category=European%20capitals&count=10&lang=nl
```

Parameters:
- `category`: The quiz category
- `count`: Number of items (5-50)
- `lang`: Language code (optional, defaults to `en`)

## License

MIT
