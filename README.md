# Reddit Comment Analyser

Reddit Comment Analyser is a small FastAPI service, backed by a static single-page UI, that pulls the latest Reddit discussions for a topic and summarises what people are saying with Google’s Gemini models. It is handy for quickly spotting sentiment, pain points, feature requests, and other emerging themes without reading through hundreds of comments manually.


## Features

- Search Reddit’s `r/all` for the most relevant posts on any topic and download their full comment threads.
- Clean, de-duplicate, and structure comments (including threaded replies) before analysis.
- Summarise discussions with Gemini to surface sentiment, pain points, feature requests, community solutions, and more.
- Extract top recurring themes and specific topics with representative user quotes.
- Serve results through a lightweight web UI (`static/index.html`) or run from the command line.
- Persist fetched Reddit data to `outputs/<topic>_comments.json` for further inspection.


## Project Layout

- `api.py` – FastAPI application exposing `/health` and `/analyze` endpoints and serving the static UI.
- `static/index.html` – Front-end dashboard that hits the API and renders summaries, themes, and topics.
- `test2.py` – Core logic for talking to Reddit, cleaning comments, and prompting Gemini; includes a CLI entry point.
- `outputs/` – Stores fetched Reddit comment dumps (created automatically).
- `env.example` – Template for the environment variables the app expects.


## Requirements

- Python 3.10+ (tested with 3.11).
- Reddit API credentials (client ID, client secret, user agent).
- Google Gemini API key (`GEMINI_API_KEY` or `GOOGLE_API_KEY`).

Install dependencies after creating and activating a virtual environment:

```bash
pip install fastapi uvicorn praw python-dotenv google-generativeai
```


## Configuration

1. Copy `env.example` to `.env`.
2. Fill in the Reddit credentials from <https://www.reddit.com/prefs/apps>.
3. Generate a Gemini API key from <https://makersuite.google.com/app/apikey>.
4. The app loads `.env` automatically via `python-dotenv`; environment variables also work if you prefer another secrets manager.


## Running the API + Web UI

1. Ensure environment variables are set (see Configuration above).
2. Start the FastAPI server from the project root:

   ```bash
   uvicorn api:app --reload
   ```

3. Visit <http://127.0.0.1:8000/> to open the UI.
4. Enter a topic, choose how many posts to analyse (1–25), and submit. The UI polls `/health`, POSTs to `/analyze`, and renders summaries, themes, and topics.

API endpoints:

- `GET /health` – Simple readiness probe.
- `POST /analyze` – Body: `{"topic": "apple music vs spotify", "max_posts": 5}`. Returns a JSON payload with `summary`, `themes`, and `topics`.


## Command-Line Usage

To run the pipeline without the web UI:

```bash
python test2.py
```

You will be prompted for a topic. On completion:

- Raw Reddit data is saved under `outputs/<topic>_comments.json`.
- Gemini summaries, themes, and topics print to the terminal.


## Notes & Troubleshooting

- Reddit rate limits are respected with a short delay between posts; large `max_posts` values may take several minutes.
- If the API returns `503` or `500` errors, verify your environment variables are set and that the Gemini/Gemini API is reachable.
- The Gemini prompt expects well-formed JSON responses. The front-end attempts to recover from occasional formatting issues, but if responses look off, try re-running the analysis.
- Reddit comment cleaning skips very short or spam-like comments to improve signal quality. Adjust `clean_comment` in `test2.py` if you want different behaviour.


## Next Steps

- Containerise with Docker for easier deployment.
- Add persistent caching for Reddit responses to minimise API calls.
- Write automated tests around `fetch_reddit_data` and analysis helpers.


