"""Gemini-powered study helpers for Educatio AI."""

from __future__ import annotations

import os
import re
import time
from typing import Any
from urllib.parse import urlparse

from dotenv import load_dotenv
from duckduckgo_search import DDGS
from duckduckgo_search.exceptions import DuckDuckGoSearchException
from google import genai
from google.genai import types


FALLBACK_MODELS = [
    "gemini-3.5-flash-lite",
    "gemini-3.8-flash",
    "gemini-2.5-flash-lite",
    "gemini-2.5-flash",
]
load_dotenv()


def _beginner_tone(language: str) -> str:
    return (
        f"Respond in {language}. Explain everything in simple, clear, "
        "easy-to-understand language. Avoid dense jargon, use short bullet "
        "points where helpful, and include relatable real-world examples."
    )


def _response_text(response: Any) -> str:
    text = getattr(response, "text", None)
    if not text:
        raise RuntimeError("Gemini returned an empty response.")
    return text.strip()


def generate_with_fallback(
    api_key: str, contents: Any, config: Any = None
) -> Any:
    """Generate content with a fresh client and retry/fallback across models."""
    if not api_key.strip():
        raise ValueError("A Gemini API key is required to use AI features.")
    client = genai.Client(api_key=api_key)
    last_error: Exception | None = None
    try:
        for model in FALLBACK_MODELS:
            for attempt in range(2):
                try:
                    request: dict[str, Any] = {
                        "model": model,
                        "contents": contents,
                    }
                    if config is not None:
                        request["config"] = config
                    return client.models.generate_content(**request)
                except Exception as error:
                    last_error = error
                    retryable = any(
                        marker in str(error).upper()
                        for marker in ("503", "UNAVAILABLE", "429")
                    )
                    if retryable:
                        time.sleep(1.5)
                    else:
                        break
        if last_error is None:
            raise RuntimeError("No Gemini models were configured.")
        raise last_error
    finally:
        client.close()


def chat_with_tutor(
    user_message: str,
    chat_history: list[dict[str, str]],
    selected_docs_text: str,
    language: str,
    api_key: str | None = None,
) -> str:
    """Answer in context, cite selected study materials, or request teacher help."""
    history = "\n".join(
        f"{message.get('role', 'student').title()}: {message.get('content', '')}"
        for message in chat_history
    )
    documents = selected_docs_text.strip() or "No study documents are selected."
    prompt = f"""
You are Educatio AI, a warm and engaging personal study tutor.
{_beginner_tone(language)}

Keep the conversation connected to the previous messages and end with one
helpful follow-up question when it makes sense. When using the supplied
documents, cite each fact with its filename and page number as shown in the
document text. Never invent a citation. If a question explicitly requires a
strict answer from the syllabus and the supplied documents do not support it,
respond with the exact marker ESCALATE_TO_TEACHER and briefly state what is
missing. For general learning questions, you may explain from your knowledge,
but clearly distinguish that from syllabus-supported information.

RECENT CHAT:
{history or "(This is the start of the conversation.)"}

SELECTED STUDY DOCUMENTS:
{documents[:30000]}

STUDENT QUESTION:
{user_message}
"""
    key = (api_key or os.getenv("GEMINI_API_KEY", "")).strip()
    return _response_text(generate_with_fallback(key, prompt))


def _is_vague_query(topic: str) -> bool:
    normalized = re.sub(r"[^\w\s]", "", topic.lower()).strip()
    vague_phrases = {
        "explain it",
        "explain this",
        "explain that",
        "this topic",
        "that topic",
        "what is this",
        "what is it",
        "tell me about it",
        "help me understand this",
        "help me understand it",
    }
    if normalized in vague_phrases:
        return True
    words = normalized.split()
    return len(words) <= 4 and bool(
        {"it", "this", "that", "these", "those"} & set(words)
    )


def _resolve_topic(
    topic: str, active_doc_context: str, api_key: str, language: str
) -> str:
    if not active_doc_context.strip() or not _is_vague_query(topic):
        return topic.strip()
    prompt = f"""
Identify the specific study subject the student means from their selected
study material. Return only a concise topic name, not a sentence.
{_beginner_tone(language)}

STUDENT'S VAGUE QUERY: {topic}

SELECTED STUDY MATERIAL:
{active_doc_context[:15000]}
"""
    resolved = _response_text(generate_with_fallback(api_key, prompt))
    resolved = resolved.splitlines()[0].strip().strip("\"'` ")
    if not resolved:
        raise RuntimeError("Could not infer a study topic from the selected PDF.")
    return resolved


def _normalize_search_results(
    results: list[dict[str, Any]], *, videos: bool
) -> list[dict[str, str]]:
    normalized: list[dict[str, str]] = []
    seen: set[str] = set()
    for result in results:
        url = result.get("url") or result.get("href") or result.get("content")
        if not isinstance(url, str):
            continue
        parsed = urlparse(url)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            continue
        host = parsed.netloc.lower().split(":", maxsplit=1)[0]
        is_youtube = host == "youtu.be" or host.endswith("youtube.com")
        if url in seen or is_youtube != videos:
            continue
        seen.add(url)
        title = result.get("title") or parsed.netloc
        snippet = result.get("body") or result.get("description") or ""
        normalized.append(
            {"title": str(title), "url": url, "snippet": str(snippet)}
        )
    return normalized


def _value(source: Any, key: str) -> Any:
    if isinstance(source, dict):
        return source.get(key)
    return getattr(source, key, None)


def _grounded_search_results(
    response: Any,
) -> tuple[list[dict[str, str]], list[dict[str, str]]]:
    candidates = _value(response, "candidates") or []
    if not candidates:
        return [], []
    metadata = _value(candidates[0], "grounding_metadata")
    chunks = _value(metadata, "grounding_chunks") or []
    articles: list[dict[str, str]] = []
    videos: list[dict[str, str]] = []
    for chunk in chunks:
        web = _value(chunk, "web")
        url = _value(web, "uri")
        if not isinstance(url, str):
            continue
        parsed = urlparse(url)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            continue
        host = parsed.netloc.lower().split(":", maxsplit=1)[0]
        is_youtube = host == "youtu.be" or host.endswith("youtube.com")
        target = videos if is_youtube else articles
        if any(result["url"] == url for result in target):
            continue
        target.append(
            {
                "title": str(_value(web, "title") or parsed.netloc),
                "url": url,
                "snippet": "",
            }
        )
    return articles, videos


def _merge_search_results(
    direct_results: list[dict[str, str]],
    grounded_results: list[dict[str, str]],
) -> list[dict[str, str]]:
    merged = list(direct_results)
    seen = {result["url"] for result in merged}
    merged.extend(result for result in grounded_results if result["url"] not in seen)
    return merged


def search_topic_web_and_youtube(
    topic: str,
    language: str,
    active_doc_context: str = "",
    api_key: str | None = None,
) -> dict[str, Any]:
    """Fetch direct web/video results and explain the topic with Gemini."""
    key = (api_key or os.getenv("GEMINI_API_KEY", "")).strip()
    resolved_topic = _resolve_topic(topic, active_doc_context, key, language)
    article_results: list[dict[str, Any]] = []
    video_results: list[dict[str, Any]] = []
    search_limited = False
    try:
        search = DDGS()
        article_results = search.text(
            f"{resolved_topic} study guide explanation", max_results=5
        )
        video_results = search.videos(
            f"{resolved_topic} tutorial", max_results=4
        )
    except DuckDuckGoSearchException:
        search_limited = True

    articles = _normalize_search_results(article_results, videos=False)
    videos = _normalize_search_results(video_results, videos=True)
    needs_grounding = search_limited or not articles or not videos
    source_text = "\n".join(
        [
            "WEB ARTICLES:",
            *[
                f"- {item['title']} — {item['snippet']} ({item['url']})"
                for item in articles
            ],
            "YOUTUBE VIDEOS:",
            *[
                f"- {item['title']} — {item['snippet']} ({item['url']})"
                for item in videos
            ],
        ]
    )
    document_context = active_doc_context.strip() or "No PDF context was supplied."
    prompt = f"""
Explain the topic for a student using the live search results and selected study
material when available. Start with a clear explanation, then use short bullet
points and at least one relatable real-world example. Do not invent or alter
source details or links.
{_beginner_tone(language)}

TOPIC: {resolved_topic}

SELECTED STUDY MATERIAL:
{document_context[:12000]}

LIVE SEARCH RESULTS:
{source_text}

When direct search results are missing, use Google Search to find reliable
articles and direct YouTube watch links for this specific topic.
"""
    config = None
    if needs_grounding:
        config = types.GenerateContentConfig(
            tools=[types.Tool(google_search=types.GoogleSearch())]
        )
    response = generate_with_fallback(key, prompt, config=config)
    if needs_grounding:
        grounded_articles, grounded_videos = _grounded_search_results(response)
        articles = _merge_search_results(articles, grounded_articles)
        videos = _merge_search_results(videos, grounded_videos)
    result = {
        "topic": resolved_topic,
        "summary": _response_text(response),
        "articles": articles,
        "videos": videos,
    }
    if needs_grounding:
        result["search_notice"] = (
            "Direct DuckDuckGo results were limited; Google-grounded "
            "sources are shown where available."
        )
    return result


def generate_practice_quiz(
    topic: str,
    context_text: str,
    language: str,
    api_key: str | None = None,
) -> str:
    """Generate three explained multiple-choice questions for the active topic."""
    context = context_text.strip() or (
        "No uploaded notes were provided; use reliable general knowledge."
    )
    prompt = f"""
Create exactly 3 multiple-choice practice questions about the topic below.
Each question must have four choices labeled A-D, identify the correct answer,
and include a short explanation. Keep the questions appropriate for a student.
{_beginner_tone(language)}

TOPIC: {topic}

STUDY CONTEXT:
{context[:30000]}
"""
    key = (api_key or os.getenv("GEMINI_API_KEY", "")).strip()
    return _response_text(generate_with_fallback(key, prompt))
