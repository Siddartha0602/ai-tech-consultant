import asyncio
import json
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any
from bs4 import BeautifulSoup
import httpx


def parse_sitemap_urls(xml_text: str) -> list[str]:
    root = ET.fromstring(xml_text)
    urls: list[str] = []
    for loc in root.iter():
        if loc.tag.endswith("loc") and loc.text:
            url = loc.text.strip()
            if url:
                urls.append(url)
    return list(dict.fromkeys(urls))


def extract_article_payload(url: str, html: str) -> dict[str, Any]:
    soup = BeautifulSoup(html, "html.parser")
    title_el = soup.find(["h1", "title"])
    title = title_el.get_text(" ", strip=True) if title_el else url

    # Extract category -> folder -> article hierarchy from breadcrumb links when available
    crumbs = [a.get_text(" ", strip=True) for a in soup.select("nav a, .breadcrumb a, ol li a") if a.get_text(strip=True)]
    category = crumbs[1] if len(crumbs) > 1 else None
    folder = crumbs[2] if len(crumbs) > 2 else None

    main_el = soup.find("article") or soup.find("main") or soup.body or soup
    paragraphs = [p.get_text(" ", strip=True) for p in main_el.find_all(["h2", "h3", "p", "li"]) if p.get_text(" ", strip=True)]
    content = "\n".join(paragraphs)[:8000]

    images: list[dict[str, str]] = []
    for img in main_el.find_all("img"):
        src = (img.get("src") or "").strip()
        alt = (img.get("alt") or "").strip()
        if src:
            images.append({"src": src, "alt": alt or "Help center screenshot"})

    image_descriptions = " | ".join(f"[Screenshot: {im['src']} — {im['alt']}]" for im in images[:10])
    combined_text = f"{content}\n{image_descriptions}".strip()

    return {
        "url": url,
        "title": title,
        "category": category,
        "folder": folder,
        "content": combined_text,
        "images": images,
        "image_refs": [im["src"] for im in images],
        "active": True,
    }


def load_checkpoint(path: Path) -> set[str]:
    if not path.exists():
        return set()
    data = json.loads(path.read_text(encoding="utf-8"))
    return set(data.get("completed_urls", []))


def save_checkpoint(path: Path, completed_urls: set[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"completed_urls": sorted(completed_urls)}, indent=2), encoding="utf-8")


async def polite_sync_sitemap(
    sitemap_url: str,
    existing_articles: dict[str, dict[str, Any]],
    max_concurrency: int = 3,
    delay_seconds: float = 0.6,
    checkpoint_path: Path = Path(".sync_checkpoint.json"),
) -> dict[str, Any]:
    completed = load_checkpoint(checkpoint_path)
    semaphore = asyncio.Semaphore(max_concurrency)

    async with httpx.AsyncClient(timeout=20.0, headers={"User-Agent": "AITechConsultantBot/1.0"}) as client:
        sm_resp = await client.get(sitemap_url)
        sm_resp.raise_for_status()
        sitemap_urls = set(parse_sitemap_urls(sm_resp.text))

        # Deactivate articles removed from sitemap so they stop appearing in answers
        removed_count = 0
        for old_url in list(existing_articles.keys()):
            if not old_url.startswith("https://internal.knowledge-brain/") and old_url not in sitemap_urls:
                if existing_articles[old_url].get("active", True):
                    existing_articles[old_url]["active"] = False
                    removed_count += 1

        pending_urls = [u for u in sitemap_urls if u not in completed]
        updated_count = 0

        async def fetch_one(target_url: str) -> None:
            nonlocal updated_count
            async with semaphore:
                await asyncio.sleep(delay_seconds)
                try:
                    resp = await client.get(target_url)
                    if resp.status_code == 200:
                        existing_articles[target_url] = extract_article_payload(target_url, resp.text)
                        completed.add(target_url)
                        updated_count += 1
                except httpx.HTTPError:
                    # Leave uncompleted so next run resumes safely
                    pass

        for i in range(0, len(pending_urls), 25):
            batch = pending_urls[i : i + 25]
            await asyncio.gather(*(fetch_one(u) for u in batch))
            save_checkpoint(checkpoint_path, completed)

    active_count = sum(1 for a in existing_articles.values() if a.get("active", True))
    return {
        "sitemap_url": sitemap_url,
        "sitemap_urls_found": len(sitemap_urls),
        "processed_this_run": updated_count,
        "deactivated_removed_articles": removed_count,
        "active_articles_total": active_count,
        "checkpoint_file": str(checkpoint_path),
    }