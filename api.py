import os
import sys
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

# Ensure we can import sibling module regardless of where uvicorn is started
CURRENT_DIR = os.path.dirname(__file__)
if CURRENT_DIR not in sys.path:
    sys.path.append(CURRENT_DIR)

from test2 import (
    fetch_reddit_data,
    analyze_comments,
    extract_themes,
    extract_topics,
    model as GEMINI_MODEL,
    reddit as REDDIT_CLIENT,
)


class AnalyzeRequest(BaseModel):
    topic: str = Field(..., min_length=1)
    max_posts: int = Field(5, ge=1, le=25)


app = FastAPI(title="Reddit Comment Analyzer API", version="1.0.0")


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


@app.get("/")
def index():
    index_path = os.path.join(CURRENT_DIR, "static", "index.html")
    return FileResponse(index_path)


# Serve static assets (if any) under /static
app.mount("/static", StaticFiles(directory=os.path.join(CURRENT_DIR, "static")), name="static")


@app.post("/analyze")
def analyze(req: AnalyzeRequest) -> dict:
    topic = req.topic.strip()
    if not topic:
        raise HTTPException(status_code=400, detail="Topic must not be empty")

    # Readiness guards to fail fast with clear messages
    if REDDIT_CLIENT is None:
        raise HTTPException(status_code=500, detail="Reddit client is not configured. Set REDDIT_CLIENT_ID, REDDIT_CLIENT_SECRET, and REDDIT_USER_AGENT.")
    if GEMINI_MODEL is None:
        raise HTTPException(status_code=503, detail="Gemini model is not configured. Set GEMINI_API_KEY or GOOGLE_API_KEY.")

    try:
        structured_data = fetch_reddit_data(topic, max_posts=req.max_posts)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to fetch Reddit data: {e}")

    if not structured_data:
        raise HTTPException(status_code=404, detail="No data fetched for the given topic")

    try:
        summary = analyze_comments(structured_data, topic)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to analyze comments: {e}")

    try:
        themes = extract_themes(structured_data, topic)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to extract themes: {e}")

    try:
        topics = extract_topics(structured_data, topic)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to extract topics: {e}")

    return {
        "topic": topic,
        "summary": summary,
        "themes": themes,
        "topics": topics
    } 