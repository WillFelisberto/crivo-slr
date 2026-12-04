"""OpenAlex backward & forward Snowballing engine feeding PRISMA 2020 'Identification via other methods'."""

from __future__ import annotations

from typing import Any
from urllib.parse import quote as url_quote

import httpx

from crivo.dedup import normalize_arxiv_id, normalize_doi, normalize_pmid
from crivo.models import ArticleInput, SnowballDirection


def reconstruct_openalex_abstract(inverted_index: dict[str, list[int]] | None) -> str:
    """Reconstruct plain abstract text from OpenAlex's `abstract_inverted_index`."""
    if not inverted_index or not isinstance(inverted_index, dict):
        return ""
    positions: list[tuple[int, str]] = []
    for token, idxs in inverted_index.items():
        if not isinstance(idxs, list):
            continue
        for pos in idxs:
            if isinstance(pos, int):
                positions.append((pos, str(token)))
    if not positions:
        return ""
    positions.sort(key=lambda item: item[0])
    return " ".join(tok for _, tok in positions).strip()


def _openalex_short_id(raw_id: str | None) -> str | None:
    if not raw_id:
        return None
    text = str(raw_id).strip()
    if "/" in text:
        text = text.rstrip("/").rsplit("/", 1)[-1]
    return text if text.upper().startswith("W") else None


def openalex_work_to_article_input(work: dict[str, Any]) -> ArticleInput | None:
    """Convert an OpenAlex Work JSON object into a normalized `ArticleInput`."""
    title = str(work.get("display_name") or work.get("title") or "").strip()
    if not title:
        return None

    authors: list[str] = []
    for authorship in work.get("authorships") or []:
        author_obj = authorship.get("author") or {}
        name = str(author_obj.get("display_name") or "").strip()
        if name:
            authors.append(name)

    ids = work.get("ids") or {}
    doi = normalize_doi(work.get("doi") or ids.get("doi"))
    pmid = normalize_pmid(ids.get("pmid"))
    arxiv_id = normalize_arxiv_id(ids.get("arxiv"))

    primary_loc = work.get("primary_location") or {}
    source_obj = primary_loc.get("source") or {}
    journal = str(source_obj.get("display_name") or "").strip()
    landing_url = str(primary_loc.get("landing_page_url") or work.get("id") or "").strip()

    biblio = work.get("biblio") or {}
    first_page = str(biblio.get("first_page") or "").strip()
    last_page = str(biblio.get("last_page") or "").strip()
    pages = f"{first_page}-{last_page}".strip("-") if (first_page or last_page) else ""

    concepts = [
        str(c.get("display_name") or "").strip()
        for c in (work.get("concepts") or [])[:6]
        if c.get("display_name")
    ]
    keywords = [
        str(k.get("display_name") or "").strip()
        for k in (work.get("keywords") or [])[:8]
        if k.get("display_name")
    ] or concepts

    return ArticleInput(
        title=title,
        abstract=reconstruct_openalex_abstract(work.get("abstract_inverted_index")),
        authors=authors,
        year=work.get("publication_year"),
        journal=journal,
        volume=str(biblio.get("volume") or "").strip(),
        issue=str(biblio.get("issue") or "").strip(),
        pages=pages,
        doi=doi,
        pmid=pmid,
        arxiv_id=arxiv_id,
        url=landing_url,
        language=str(work.get("language") or "").strip(),
        publication_type=str(work.get("type") or "").replace("-", " ").title(),
        keywords=keywords,
        raw_payload={"openalex_id": work.get("id")},
    )


def _resolve_seed_work(
    client: httpx.Client,
    seed: dict[str, Any],
) -> dict[str, Any] | None:
    """Resolve a seed article (by DOI, PMID, or Title) to an OpenAlex Work object."""
    doi = seed.get("doi")
    pmid = seed.get("pmid")
    title = str(seed.get("title") or "").strip()

    if doi:
        encoded = url_quote(str(doi), safe="/")
        try:
            r = client.get(f"https://api.openalex.org/works/https://doi.org/{encoded}")
            if r.status_code == 200:
                return r.json()
        except (httpx.HTTPError, ValueError):
            pass

    if pmid:
        try:
            r = client.get(
                "https://api.openalex.org/works",
                params={"filter": f"pmid:{pmid}", "per-page": "1"},
            )
            if r.status_code == 200:
                results = r.json().get("results") or []
                if results:
                    return results[0]
        except (httpx.HTTPError, ValueError):
            pass

    if title:
        try:
            r = client.get(
                "https://api.openalex.org/works",
                params={"search": title, "per-page": "1"},
            )
            if r.status_code == 200:
                results = r.json().get("results") or []
                if results:
                    return results[0]
        except (httpx.HTTPError, ValueError):
            pass

    return None


def collect_snowball_candidates(
    seeds: list[dict[str, Any]],
    *,
    direction: SnowballDirection = SnowballDirection.BOTH,
    max_per_direction: int = 50,
    http_client: httpx.Client | None = None,
) -> tuple[int, list[ArticleInput]]:
    """
    Query OpenAlex for backward (`referenced_works`) and forward (`cites:{work_id}`) works
    for each seed article. Returns `(seeds_resolved_count, deduplicated_article_inputs)`.
    """
    owns_client = http_client is None
    client = http_client or httpx.Client(
        timeout=20.0,
        headers={"User-Agent": "CrivoSLR/0.1 (Open-Source SLR; mailto:crivo@open-slr.org)"},
    )
    resolved_seeds = 0
    collected_works: dict[str, dict[str, Any]] = {}

    try:
        for seed in seeds:
            work = _resolve_seed_work(client, seed)
            if work is None:
                continue
            resolved_seeds += 1
            seed_wid = _openalex_short_id(work.get("id"))

            if direction in (SnowballDirection.BACKWARD, SnowballDirection.BOTH):
                ref_ids = [
                    wid
                    for wid in (_openalex_short_id(r) for r in (work.get("referenced_works") or []))
                    if wid
                ][:max_per_direction]
                # Fetch referenced works in batches of 25 using OpenAlex OR filter `openalex_id:W1|W2`
                for start in range(0, len(ref_ids), 25):
                    chunk = ref_ids[start : start + 25]
                    try:
                        r = client.get(
                            "https://api.openalex.org/works",
                            params={
                                "filter": "openalex_id:" + "|".join(chunk),
                                "per-page": str(len(chunk)),
                            },
                        )
                        if r.status_code == 200:
                            for w in r.json().get("results") or []:
                                wid = _openalex_short_id(w.get("id")) or str(w.get("id") or "")
                                if wid and wid != seed_wid:
                                    collected_works.setdefault(wid, w)
                    except (httpx.HTTPError, ValueError):
                        pass

            if direction in (SnowballDirection.FORWARD, SnowballDirection.BOTH) and seed_wid:
                try:
                    r = client.get(
                        "https://api.openalex.org/works",
                        params={
                            "filter": f"cites:{seed_wid}",
                            "per-page": str(min(max_per_direction, 200)),
                        },
                    )
                    if r.status_code == 200:
                        for w in r.json().get("results") or []:
                            wid = _openalex_short_id(w.get("id")) or str(w.get("id") or "")
                            if wid and wid != seed_wid:
                                collected_works.setdefault(wid, w)
                except (httpx.HTTPError, ValueError):
                    pass
    finally:
        if owns_client:
            client.close()

    articles: list[ArticleInput] = []
    for work in collected_works.values():
        parsed = openalex_work_to_article_input(work)
        if parsed is not None:
            articles.append(parsed)

    return resolved_seeds, articles
