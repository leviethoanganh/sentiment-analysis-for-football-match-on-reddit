from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
import httpx
import os
import json
from datetime import datetime
from typing import Optional

app = FastAPI()

SOLR_URL = os.getenv("SOLR_URL", "http://localhost:8983/solr/football_core/select")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class SearchRequest(BaseModel):
    query: Optional[str] = None
    source: Optional[str] = None
    start_date: Optional[str] = None
    end_date: Optional[str] = None
    aspect: Optional[str] = None
    aspect_sentiment: Optional[str] = None


def format_timestamp(dt_str: str) -> str:
    try:
        dt = datetime.fromisoformat(dt_str.replace("Z", "+00:00"))
        hour = dt.hour % 12 or 12
        ampm = "AM" if dt.hour < 12 else "PM"
        return f"{dt.month}/{dt.day}/{dt.year}, {hour}:{dt.minute:02d}:{dt.second:02d} {ampm}"
    except Exception:
        return dt_str


@app.post("/search")
async def search(body: SearchRequest):
    try:
        query = body.query
        source = body.source
        start_date = body.start_date
        end_date = body.end_date
        aspect = body.aspect
        aspect_sentiment = body.aspect_sentiment

        if query:
            q = f'(title:("{query}") OR content:("{query}") OR author:("{query}") OR subreddit:("{query}"))'
        else:
            q = "*:*"

        # Use list of tuples to support repeated fq params
        params: list[tuple[str, str]] = [
            ("q", q),
            ("wt", "json"),
            ("rows", "200"),
            ("sort", "num_comments desc"),
        ]

        if query:
            params += [
                ("spellcheck", "true"),
                ("spellcheck.q", query),
                ("spellcheck.collate", "true"),
            ]

        if source:
            params.append(("fq", f'subreddit:"{source}"'))
        if start_date or end_date:
            start = f"{start_date}T00:00:00Z" if start_date else "*"
            end = f"{end_date}T23:59:59Z" if end_date else "*"
            params.append(("fq", f"datetime:[{start} TO {end}]"))
        if aspect:
            params.append(("fq", f"(comments_raw:({aspect}) OR content:({aspect}) OR title:({aspect}))"))

        async with httpx.AsyncClient() as client:
            response = await client.get(SOLR_URL, params=params)
            response.raise_for_status()
            solr_data = response.json()

        docs = solr_data["response"]["docs"]

        posts = []
        for doc in docs:
            nested_comments: list = []

            if doc.get("comments_scored"):
                try:
                    raw = doc["comments_scored"]
                    nested_comments = json.loads(raw) if isinstance(raw, str) else raw
                except Exception:
                    print(f"Failed to parse pre-scored comments for doc {doc.get('id')}")

            aspect_stats = {
                "positive": 0,
                "negative": 0,
                "neutral": 0,
                "total": 0,
                "targetAspect": aspect,
            }

            if aspect and nested_comments:
                filtered: list = []
                for comment in nested_comments:
                    absa = comment.get("absa_results")
                    if not absa:
                        continue

                    aspect_key = next(
                        (k for k in absa if k.lower() == aspect.lower()), None
                    )
                    if not aspect_key:
                        continue

                    sent: str = absa[aspect_key]["sentiment"].lower()
                    if sent in aspect_stats:
                        aspect_stats[sent] += 1
                    aspect_stats["total"] += 1

                    if aspect_sentiment:
                        if sent == aspect_sentiment.lower():
                            filtered.append(comment)
                    else:
                        filtered.append(comment)

                nested_comments = filtered

            post = {
                "id": doc.get("id"),
                "author": doc.get("author"),
                "title": doc.get("title"),
                "content": doc.get("content", ""),
                "timestamp": format_timestamp(doc["datetime"]) if doc.get("datetime") else "Unknown",
                "source": doc.get("subreddit"),
                "team": doc.get("author_flair") or "General",
                "nestedComments": nested_comments,
                "aspectSummary": aspect_stats if aspect and aspect_stats["total"] > 0 else None,
            }
            posts.append(post)

        if aspect:
            posts = [p for p in posts if p["nestedComments"]]

        return {
            "posts": posts[:50],
            "recordCount": len(posts),
            "spellcheck": solr_data.get("spellcheck"),
        }

    except HTTPException:
        raise
    except Exception as error:
        print(f"Backend Error: {error}")
        raise HTTPException(status_code=500, detail="Search failed")


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)
