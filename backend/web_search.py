from __future__ import annotations

from datetime import datetime
from typing import Any


def _search_tavily(query: str, max_results: int, api_key: str, proxy: str | None) -> list[dict[str, str]]:
    import httpx

    kwargs: dict[str, Any] = {"timeout": 15.0}
    if proxy:
        kwargs["proxy"] = proxy
        kwargs["trust_env"] = False
    else:
        kwargs["trust_env"] = False

    with httpx.Client(**kwargs) as client:
        resp = client.post(
            "https://api.tavily.com/search",
            json={
                "api_key": api_key,
                "query": query,
                "max_results": max_results,
                "search_depth": "basic",
            },
        )
        resp.raise_for_status()
        data = resp.json()

    results: list[dict[str, str]] = []
    for item in data.get("results", [])[:max_results]:
        results.append(
            {
                "title": str(item.get("title") or "").strip(),
                "url": str(item.get("url") or "").strip(),
                "snippet": str(item.get("content") or "").strip(),
            }
        )
    return results


def _search_ddg(query: str, max_results: int, proxy: str | None) -> list[dict[str, str]]:
    try:
        from ddgs import DDGS
    except ImportError:
        try:
            from duckduckgo_search import DDGS
        except ImportError as exc:
            raise RuntimeError(
                "Для поиска в интернете установите пакет ddgs: pip install ddgs"
            ) from exc

    ddgs_kwargs: dict[str, Any] = {"timeout": 12}
    if proxy:
        ddgs_kwargs["proxy"] = proxy

    results: list[dict[str, str]] = []
    with DDGS(**ddgs_kwargs) as ddgs:
        for item in ddgs.text(query, max_results=max_results):
            title = str(item.get("title") or "").strip()
            url = str(item.get("href") or item.get("url") or "").strip()
            snippet = str(item.get("body") or item.get("snippet") or "").strip()
            if title or snippet:
                results.append({"title": title, "url": url, "snippet": snippet})
    return results


def search_web(
    query: str,
    *,
    max_results: int = 5,
    proxy: str = "",
    tavily_api_key: str = "",
) -> list[dict[str, str]]:
    """Выполняет веб-поиск через Tavily (если задан ключ) или бесплатно через DuckDuckGo (ddgs)."""
    clean_query = query.strip()
    if not clean_query:
        return []
    use_proxy = proxy.strip() or None
    if tavily_api_key.strip():
        return _search_tavily(clean_query, max_results, tavily_api_key.strip(), use_proxy)
    return _search_ddg(clean_query, max_results, use_proxy)


def format_search_context(query: str, results: list[dict[str, str]]) -> str:
    today = datetime.now().strftime("%Y-%m-%d")
    if not results:
        return (
            f"[Веб-поиск по запросу «{query}» на дату {today} не вернул результатов. "
            "Ответь, честно предупредив, что свежих данных найти не удалось.]"
        )
    lines = [
        f"[Результаты веб-поиска на дату {today} по запросу «{query}»]",
        "Используй эти актуальные данные для ответа и при необходимости указывай ссылки в формате [Название](URL):",
        "",
    ]
    for i, item in enumerate(results, start=1):
        lines.append(f"{i}. {item['title']}")
        if item["url"]:
            lines.append(f"   URL: {item['url']}")
        if item["snippet"]:
            lines.append(f"   Фрагмент: {item['snippet']}")
    return "\n".join(lines)
