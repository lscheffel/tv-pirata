"""Trifásico Deep Refresh Engine, 3-Layer IMDb Direct Page Scraper & Episode Hydrator (ADR-022)."""

from __future__ import annotations

import asyncio
import html
import json
import logging
import re
import unicodedata
from datetime import datetime, timezone
from typing import Any, Literal, Optional
from urllib.parse import quote

import httpx
from sqlmodel import Session, select

from src.backend.core.cache import catalog_cache, discovery_cache
from src.backend.core.canonical_taxonomy import (
    extract_tmdb_watch_providers,
    merge_canonical_genres,
    merge_canonical_providers,
)
from src.backend.core.domain_concurrency import create_shared_http_client, domain_semaphores
from src.backend.models.catalog_domain import IMDbCatalogShow, IMDbEpisodeCatalog, MediaWork
from src.backend.models.db import ShowRecord
from src.backend.models.eztv_db import EZTVShow
from src.backend.providers.sources.base import validate_safe_url
from src.backend.services.cascading_enricher import (
    DEFAULT_BOT_HEADERS,
    _strip_html,
    resolve_tmdb_credential,
)
from src.backend.services.entity_resolution import EntityResolutionService
from src.backend.services.sources_registry import SourcesRegistryService

logger = logging.getLogger(__name__)

STRICT_IMDB_RE = re.compile(r"^tt\d{6,10}$")
GENERIC_EP_TITLE_RE = re.compile(
    r"^(episode\s*#?\d+(\.\d+)?|epis[oó]dio\s*#?\d+|ep\.?\s*\d+|tba|untitled)$",
    re.IGNORECASE,
)
MAX_SCRAPE_BYTES = 2_500_000
SCRAPE_TIMEOUT_SEC = 6.0

BROWSER_LIKE_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
}

IMDbScrapeStatus = Literal[
    "ok_next_data",
    "ok_ld_json",
    "ok_cinemeta",
    "ok_suggestion_cdn",
    "waf_202_fallback",
    "skipped",
    "error",
]

_INFLIGHT_REFRESH_LOCKS: dict[str, asyncio.Lock] = {}
_INFLIGHT_PTBR_LOCKS: dict[str, asyncio.Lock] = {}


def _get_singleflight_lock(registry: dict[str, asyncio.Lock], key: str) -> asyncio.Lock:
    lock = registry.get(key)
    if lock is None:
        lock = asyncio.Lock()
        registry[key] = lock
    return lock


def _utc_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _norm_title_cmp(raw: Optional[str]) -> str:
    if not raw:
        return ""
    decomposed = unicodedata.normalize("NFKD", raw)
    stripped = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return re.sub(r"[^a-z0-9]+", "", stripped.lower())


def _is_generic_ep_title(title: Optional[str]) -> bool:
    if not title or not title.strip():
        return True
    return bool(GENERIC_EP_TITLE_RE.match(title.strip()))


def _parse_iso_duration_minutes(raw: Optional[str]) -> Optional[int]:
    if not raw or not isinstance(raw, str):
        return None
    m = re.match(r"^PT(?:(\d+)H)?(?:(\d+)M)?", raw.strip(), re.IGNORECASE)
    if not m:
        return None
    hours = int(m.group(1) or 0)
    mins = int(m.group(2) or 0)
    total = hours * 60 + mins
    return total if total > 0 else None


def _extract_person_names(raw: Any) -> list[str]:
    names: list[str] = []
    items = raw if isinstance(raw, list) else ([raw] if raw else [])
    for entry in items:
        if isinstance(entry, dict):
            nm = str(entry.get("name") or "").strip()
            if nm and nm not in names:
                names.append(nm)
        elif isinstance(entry, str) and entry.strip():
            nm = entry.strip()
            if nm not in names:
                names.append(nm)
    return names


async def _read_bounded_html(
    client: httpx.AsyncClient,
    url: str,
    headers: dict[str, str],
) -> tuple[int, str]:
    """Fetch HTML response bounded to MAX_SCRAPE_BYTES to prevent memory exhaustion."""
    async with client.stream("GET", url, headers=headers, follow_redirects=True) as resp:
        status = resp.status_code
        if status != 200:
            return status, ""
        chunks: list[bytes] = []
        total = 0
        async for chunk in resp.aiter_bytes():
            chunks.append(chunk)
            total += len(chunk)
            if total >= MAX_SCRAPE_BYTES:
                break
        text_body = b"".join(chunks).decode("utf-8", errors="replace")
        return status, text_body


def parse_imdb_html_payload(body: str, *, is_ptbr: bool = False) -> dict[str, Any]:
    """Deterministically extract structured metadata from IMDb __NEXT_DATA__ and JSON-LD."""
    if not body:
        return {}
    out: dict[str, Any] = {}
    used_next_data = False

    next_m = re.search(
        r'<script[^>]+id=["\']__NEXT_DATA__["\'][^>]*>(.*?)</script>',
        body,
        re.DOTALL | re.IGNORECASE,
    )
    if next_m:
        try:
            nd = json.loads(next_m.group(1).strip())
            page_props = (nd.get("props") or {}).get("pageProps") or {}
            atf = page_props.get("aboveTheFoldData") or {}
            main_col = page_props.get("mainColumnData") or {}
            if isinstance(atf, dict) and atf:
                used_next_data = True
                t_txt = ((atf.get("titleText") or {}).get("text") or "").strip()
                orig_txt = ((atf.get("originalTitleText") or {}).get("text") or "").strip()
                if is_ptbr and t_txt:
                    out["title_ptbr"] = t_txt
                elif t_txt:
                    out["primary_title"] = t_txt
                if orig_txt:
                    out["original_title"] = orig_txt

                plot_txt = _strip_html(
                    ((atf.get("plot") or {}).get("plotText") or {}).get("plainText")
                )
                if plot_txt:
                    out["synopsis_ptbr" if is_ptbr else "synopsis"] = plot_txt

                img_url = validate_safe_url(
                    (atf.get("primaryImage") or {}).get("url"), ("http", "https")
                )
                if img_url:
                    out["poster_url"] = img_url

                rel = atf.get("releaseDate") or {}
                if isinstance(rel, dict) and rel.get("year"):
                    yr = int(rel["year"])
                    mo = int(rel.get("month") or 0)
                    dy = int(rel.get("day") or 0)
                    if mo > 0 and dy > 0:
                        out["release_date"] = f"{yr:04d}-{mo:02d}-{dy:02d}"
                    elif mo > 0:
                        out["release_date"] = f"{yr:04d}-{mo:02d}"
                    else:
                        out["release_date"] = f"{yr:04d}"

                r_sum = atf.get("ratingsSummary") or {}
                if isinstance(r_sum, dict):
                    if r_sum.get("aggregateRating") is not None:
                        out["rating_score"] = float(r_sum["aggregateRating"])
                    if r_sum.get("voteCount") is not None:
                        out["rating_votes"] = int(r_sum["voteCount"])

                rt_sec = (atf.get("runtime") or {}).get("seconds")
                if isinstance(rt_sec, (int, float)) and rt_sec >= 60:
                    out["runtime_minutes"] = int(rt_sec // 60)

                cert = ((atf.get("certificate") or {}).get("rating") or "").strip()
                if cert:
                    out["content_rating"] = cert

                g_items = (atf.get("genres") or {}).get("genres") or []
                g_names = [
                    str(g.get("text")).strip()
                    for g in g_items
                    if isinstance(g, dict) and g.get("text")
                ]
                if g_names:
                    out["genres_ptbr" if is_ptbr else "genres"] = ", ".join(g_names)

                directors: list[str] = []
                creators: list[str] = []
                actors: list[str] = []
                for group in atf.get("principalCredits") or []:
                    if not isinstance(group, dict):
                        continue
                    cat_txt = str(
                        ((group.get("category") or {}).get("text") or group.get("category") or "")
                    ).lower()
                    names = [
                        str(
                            ((cr.get("name") or {}).get("nameText") or {}).get("text") or ""
                        ).strip()
                        for cr in (group.get("credits") or [])
                        if isinstance(cr, dict)
                    ]
                    names = [n for n in names if n]
                    if "director" in cat_txt or "dire" in cat_txt:
                        directors.extend(n for n in names if n not in directors)
                    elif any(k in cat_txt for k in ("creator", "writer", "criador", "roteir")):
                        creators.extend(n for n in names if n not in creators)
                    elif any(k in cat_txt for k in ("star", "actor", "cast", "elenco", "artista")):
                        actors.extend(n for n in names if n not in actors)

                cast_edges = (main_col.get("cast") or {}).get("edges") or []
                cast_details: list[dict[str, Optional[str]]] = []
                for edge in cast_edges[:15]:
                    node = (edge.get("node") if isinstance(edge, dict) else None) or {}
                    nm = str(
                        ((node.get("name") or {}).get("nameText") or {}).get("text") or ""
                    ).strip()
                    if not nm:
                        continue
                    if nm not in actors:
                        actors.append(nm)
                    chars = node.get("characters") or []
                    char_nm = (
                        str(chars[0].get("name")).strip()
                        if chars and isinstance(chars[0], dict) and chars[0].get("name")
                        else None
                    )
                    cast_details.append({"name": nm, "character_name": char_nm})

                if directors:
                    out["directors"] = ", ".join(directors[:6])
                if creators:
                    out["creators"] = ", ".join(creators[:6])
                if actors:
                    out["cast_members"] = ", ".join(actors[:15])
                if cast_details:
                    out["cast_details"] = cast_details

                vids = (atf.get("primaryVideos") or {}).get("edges") or []
                if vids and isinstance(vids[0], dict):
                    vid_id = str((vids[0].get("node") or {}).get("id") or "").strip()
                    if vid_id.startswith("vi"):
                        out["trailer_url"] = f"https://www.imdb.com/video/{vid_id}/"
        except Exception:
            pass

    ld_m = re.search(
        r'<script[^>]+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
        body,
        re.DOTALL | re.IGNORECASE,
    )
    if ld_m:
        try:
            ld = json.loads(ld_m.group(1).strip())
            if isinstance(ld, dict):
                img = validate_safe_url(ld.get("image"), ("http", "https"))
                if img and not out.get("poster_url"):
                    out["poster_url"] = img
                desc = _strip_html(ld.get("description"))
                syn_key = "synopsis_ptbr" if is_ptbr else "synopsis"
                if desc and not out.get(syn_key):
                    out[syn_key] = desc
                if is_ptbr:
                    alt_nm = str(ld.get("alternateName") or ld.get("name") or "").strip()
                    if alt_nm and not out.get("title_ptbr"):
                        out["title_ptbr"] = html.unescape(alt_nm)
                dp = str(ld.get("datePublished") or "").strip()
                if dp and not out.get("release_date"):
                    out["release_date"] = dp[:10]
                cr = str(ld.get("contentRating") or "").strip()
                if cr and not out.get("content_rating"):
                    out["content_rating"] = cr
                agg = ld.get("aggregateRating")
                if isinstance(agg, dict):
                    if agg.get("ratingValue") is not None and not out.get("rating_score"):
                        out["rating_score"] = float(agg["ratingValue"])
                    if agg.get("ratingCount") is not None and not out.get("rating_votes"):
                        out["rating_votes"] = int(agg["ratingCount"])
                dur = _parse_iso_duration_minutes(ld.get("duration"))
                if dur and not out.get("runtime_minutes"):
                    out["runtime_minutes"] = dur
                dirs = _extract_person_names(ld.get("director"))
                if dirs and not out.get("directors"):
                    out["directors"] = ", ".join(dirs[:6])
                crs = _extract_person_names(ld.get("creator"))
                if crs and not out.get("creators"):
                    out["creators"] = ", ".join(crs[:6])
                acts = _extract_person_names(ld.get("actor"))
                if acts and not out.get("cast_members"):
                    out["cast_members"] = ", ".join(acts[:15])
                g_raw = ld.get("genre")
                g_list = (
                    g_raw
                    if isinstance(g_raw, list)
                    else ([g_raw] if isinstance(g_raw, str) else [])
                )
                g_clean = [str(x).strip() for x in g_list if str(x).strip()]
                if g_clean and not out.get("genres_ptbr" if is_ptbr else "genres"):
                    out["genres_ptbr" if is_ptbr else "genres"] = ", ".join(g_clean)
                tr = ld.get("trailer")
                if isinstance(tr, dict) and not out.get("trailer_url"):
                    tr_u = validate_safe_url(tr.get("url") or tr.get("embedUrl"), ("http", "https"))
                    if tr_u:
                        out["trailer_url"] = tr_u
        except Exception:
            pass

    if not out.get("poster_url"):
        og_m = re.search(
            r'<meta[^>]+property=["\']og:image["\'][^>]+content=["\']([^"\']+)["\']',
            body,
            re.IGNORECASE,
        )
        if og_m:
            safe_og = validate_safe_url(og_m.group(1).strip(), ("http", "https"))
            if safe_og:
                out["poster_url"] = safe_og

    if out:
        out["_source_layer"] = "ok_next_data" if used_next_data else "ok_ld_json"
    return out


class IMDbDeepScraperService:
    """3-Layer IMDb Direct Scraper + Trifásico Deep Refresh & Episode Hydrator (ADR-022)."""

    @staticmethod
    async def fetch_imdb_suggestion_cdn(
        client: httpx.AsyncClient,
        imdb_id: str,
    ) -> dict[str, Any]:
        """Fast (<120ms) WAF-free IMDb suggestion CDN lookup by canonical ttXXXXXXX."""
        if not STRICT_IMDB_RE.match(imdb_id):
            return {}
        prefix = imdb_id[0].lower()
        url = f"https://v3.sg.media-imdb.com/suggestion/{prefix}/{imdb_id}.json"
        try:
            async with domain_semaphores.get("imdb"):
                resp = await client.get(url, headers=DEFAULT_BOT_HEADERS)
            if resp.status_code != 200:
                return {}
            items = resp.json().get("d") or []
            match = next(
                (it for it in items if isinstance(it, dict) and it.get("id") == imdb_id),
                items[0] if items and isinstance(items[0], dict) else None,
            )
            if not match:
                return {}
            out: dict[str, Any] = {}
            img = validate_safe_url((match.get("i") or {}).get("imageUrl"), ("http", "https"))
            if img:
                out["poster_url"] = img
            stars = str(match.get("s") or "").strip()
            if stars:
                out["cast_members"] = stars
            if match.get("y"):
                out["start_year"] = int(match["y"])
            return out
        except Exception:
            return {}

    @staticmethod
    async def fetch_cinemeta_imdb_mirror(
        client: httpx.AsyncClient,
        imdb_id: str,
        *,
        is_series: bool = False,
    ) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        """WAF-free open IMDb JSON mirror (v3-cinemeta.strem.io) indexed by ttXXXXXXX."""
        if not STRICT_IMDB_RE.match(imdb_id):
            return {}, []
        kind = "series" if is_series else "movie"
        url = f"https://v3-cinemeta.strem.io/meta/{kind}/{imdb_id}.json"
        try:
            async with domain_semaphores.get("imdb"):
                resp = await client.get(url, headers=DEFAULT_BOT_HEADERS, follow_redirects=True)
            if resp.status_code != 200:
                return {}, []
            meta = (resp.json() or {}).get("meta") or {}
            if not isinstance(meta, dict) or not meta:
                return {}, []

            out: dict[str, Any] = {}
            nm = str(meta.get("name") or "").strip()
            if nm:
                out["primary_title"] = nm
            desc = _strip_html(meta.get("description"))
            if desc and len(desc) >= 15:
                out["synopsis"] = desc
            poster = validate_safe_url(meta.get("poster"), ("http", "https"))
            if poster:
                out["poster_url"] = poster
            bg = validate_safe_url(meta.get("background"), ("http", "https"))
            if bg:
                out["backdrop_url"] = bg

            dirs = _extract_person_names(meta.get("director"))
            if dirs:
                out["directors"] = ", ".join(dirs[:6])
            writers = _extract_person_names(meta.get("writer"))
            if writers:
                out["creators"] = ", ".join(writers[:6])
            acts = _extract_person_names(meta.get("cast"))
            if acts:
                out["cast_members"] = ", ".join(acts[:15])

            country = str(meta.get("country") or "").strip()
            if country:
                out["countries"] = country
            lang = str(meta.get("language") or "").strip()
            if lang:
                out["languages"] = lang

            rel = str(meta.get("released") or "").strip()
            if rel and len(rel) >= 4:
                out["release_date"] = rel[:10]

            rt_raw = str(meta.get("runtime") or "").strip()
            rt_m = re.search(r"(\d+)", rt_raw)
            if rt_m and int(rt_m.group(1)) > 0:
                out["runtime_minutes"] = int(rt_m.group(1))

            try:
                if meta.get("imdbRating") and float(meta["imdbRating"]) > 0:
                    out["rating_score"] = float(meta["imdbRating"])
            except (TypeError, ValueError):
                pass

            trailers = meta.get("trailers") or []
            for tr in trailers:
                if isinstance(tr, dict) and tr.get("source"):
                    yt_key = str(tr["source"]).strip()
                    if re.match(r"^[A-Za-z0-9_-]{8,15}$", yt_key):
                        out["trailer_url"] = f"https://www.youtube.com/watch?v={yt_key}"
                        break

            episodes_out: list[dict[str, Any]] = []
            if is_series and isinstance(meta.get("videos"), list):
                for vid in meta["videos"]:
                    if not isinstance(vid, dict):
                        continue
                    s_num = int(vid.get("season") or 0)
                    e_num = int(vid.get("episode") or vid.get("number") or 0)
                    if s_num <= 0 or e_num <= 0:
                        continue
                    air_raw = str(vid.get("firstAired") or vid.get("released") or "").strip()
                    episodes_out.append(
                        {
                            "season": s_num,
                            "episode": e_num,
                            "title": str(vid.get("name") or "").strip() or None,
                            "air_date": air_raw[:10] if air_raw else None,
                            "overview": _strip_html(vid.get("overview") or vid.get("description")),
                        }
                    )
            return out, episodes_out
        except Exception:
            return {}, []

    @staticmethod
    async def translate_synopsis_en_to_ptbr(
        client: httpx.AsyncClient,
        text_en: Optional[str],
    ) -> Optional[str]:
        """Fallback EN -> PT-BR plot localization when only English synopsis exists."""
        cleaned = _strip_html(text_en)
        if not cleaned or len(cleaned) < 20:
            return None

        # 1. Google Translate GTX JSON endpoint (fast, full paragraph support)
        try:
            resp = await client.get(
                "https://translate.googleapis.com/translate_a/single",
                params={
                    "client": "gtx",
                    "sl": "en",
                    "tl": "pt",
                    "dt": "t",
                    "q": cleaned[:2000],
                },
                headers=DEFAULT_BOT_HEADERS,
            )
            if resp.status_code == 200:
                payload = resp.json()
                if isinstance(payload, list) and payload and isinstance(payload[0], list):
                    joined = "".join(
                        str(seg[0])
                        for seg in payload[0]
                        if isinstance(seg, list) and seg and seg[0]
                    ).strip()
                    if len(joined) >= 15 and joined.lower() != cleaned.lower():
                        return joined
        except Exception:
            pass

        # 2. MyMemory public translation API fallback
        try:
            mm_resp = await client.get(
                "https://api.mymemory.translated.net/get",
                params={"q": cleaned[:500], "langpair": "en|pt-BR"},
                headers=DEFAULT_BOT_HEADERS,
            )
            if mm_resp.status_code == 200:
                tr_txt = str(
                    ((mm_resp.json() or {}).get("responseData") or {}).get("translatedText") or ""
                ).strip()
                upper = tr_txt.upper()
                if (
                    len(tr_txt) >= 15
                    and "MYMEMORY WARNING" not in upper
                    and "QUERY LENGTH LIMIT" not in upper
                    and tr_txt.lower() != cleaned.lower()
                ):
                    return tr_txt
        except Exception:
            pass

        return None

    @staticmethod
    async def fetch_wikidata_expanded(
        client: httpx.AsyncClient,
        imdb_id: str,
    ) -> dict[str, Any]:
        """Expanded anti-WAF Wikidata SPARQL + Wikipedia PT/EN summary fallback."""
        if not STRICT_IMDB_RE.match(imdb_id):
            return {}
        sparql = f"""
        SELECT ?image ?pubDate ?descPt ?descEn ?ptTitle ?enTitle
               (GROUP_CONCAT(DISTINCT ?dirLabel; separator=", ") AS ?directors)
               (GROUP_CONCAT(DISTINCT ?castLabel; separator=", ") AS ?cast)
        WHERE {{
          ?item wdt:P345 "{imdb_id}" .
          OPTIONAL {{ ?item wdt:P18 ?image . }}
          OPTIONAL {{ ?item wdt:P577 ?pubDate . }}
          OPTIONAL {{
            ?item wdt:P57 ?dir . ?dir rdfs:label ?dirLabel .
            FILTER(LANG(?dirLabel) = "en")
          }}
          OPTIONAL {{
            ?item wdt:P161 ?actor . ?actor rdfs:label ?castLabel .
            FILTER(LANG(?castLabel) = "en")
          }}
          OPTIONAL {{ ?item schema:description ?descPt . FILTER(LANG(?descPt) = "pt") }}
          OPTIONAL {{ ?item schema:description ?descEn . FILTER(LANG(?descEn) = "en") }}
          OPTIONAL {{
            ?ptArt schema:about ?item ;
                   schema:isPartOf <https://pt.wikipedia.org/> ;
                   schema:name ?ptTitle .
          }}
          OPTIONAL {{
            ?enArt schema:about ?item ;
                   schema:isPartOf <https://en.wikipedia.org/> ;
                   schema:name ?enTitle .
          }}
        }}
        GROUP BY ?image ?pubDate ?descPt ?descEn ?ptTitle ?enTitle
        LIMIT 1
        """
        out: dict[str, Any] = {}
        try:
            async with domain_semaphores.get("wikidata"):
                resp = await client.get(
                    "https://query.wikidata.org/sparql",
                    params={"query": sparql, "format": "json"},
                    headers={
                        "User-Agent": DEFAULT_BOT_HEADERS["User-Agent"],
                        "Accept": "application/sparql-results+json",
                    },
                )
            if resp.status_code != 200:
                return {}
            bindings = (resp.json().get("results") or {}).get("bindings") or []
            if not bindings:
                return {}
            row = bindings[0]
            img = (row.get("image") or {}).get("value")
            if img:
                if img.startswith("http://"):
                    img = "https://" + img[7:]
                safe_i = validate_safe_url(img, ("http", "https"))
                if safe_i:
                    out["poster_url"] = safe_i
            pub = (row.get("pubDate") or {}).get("value")
            if pub:
                out["release_date"] = pub[:10]
            dirs = (row.get("directors") or {}).get("value")
            if dirs:
                out["directors"] = dirs
            cast_str = (row.get("cast") or {}).get("value")
            if cast_str:
                out["cast_members"] = ", ".join(
                    [c.strip() for c in cast_str.split(",") if c.strip()][:12]
                )

            pt_title = (row.get("ptTitle") or {}).get("value")
            en_title = (row.get("enTitle") or {}).get("value")
            if pt_title:
                slug = quote(pt_title.replace(" ", "_"), safe="")
                async with domain_semaphores.get("wikipedia"):
                    wp_r = await client.get(
                        f"https://pt.wikipedia.org/api/rest_v1/page/summary/{slug}",
                        headers={"User-Agent": DEFAULT_BOT_HEADERS["User-Agent"]},
                    )
                if wp_r.status_code == 200:
                    ext = str(wp_r.json().get("extract") or "").strip()
                    if len(ext) >= 20:
                        out["synopsis_ptbr"] = ext
            if en_title and not out.get("synopsis"):
                slug_en = quote(en_title.replace(" ", "_"), safe="")
                async with domain_semaphores.get("wikipedia"):
                    wp_en = await client.get(
                        f"https://en.wikipedia.org/api/rest_v1/page/summary/{slug_en}",
                        headers={"User-Agent": DEFAULT_BOT_HEADERS["User-Agent"]},
                    )
                if wp_en.status_code == 200:
                    ext_en = str(wp_en.json().get("extract") or "").strip()
                    if len(ext_en) >= 20:
                        out["synopsis"] = ext_en
            if not out.get("synopsis_ptbr") and (row.get("descPt") or {}).get("value"):
                out["synopsis_ptbr"] = row["descPt"]["value"]
            if not out.get("synopsis") and (row.get("descEn") or {}).get("value"):
                out["synopsis"] = row["descEn"]["value"]
        except Exception:
            pass
        return out

    @classmethod
    async def scrape_imdb_3layer(
        cls,
        client: httpx.AsyncClient,
        imdb_id: str,
        *,
        include_ptbr: bool = True,
        is_series: bool = False,
    ) -> tuple[dict[str, Any], IMDbScrapeStatus, list[str]]:
        """Execute parallel suggestion CDN + EN/PT HTML + Cinemeta + Wikidata fallback."""
        if not STRICT_IMDB_RE.match(imdb_id):
            return {}, "error", ["IMDb ID inválido para scraping seguro."]

        warnings: list[str] = []

        async def _get_en() -> tuple[int, dict[str, Any]]:
            async with domain_semaphores.get("imdb"):
                st, html_en = await _read_bounded_html(
                    client,
                    f"https://www.imdb.com/title/{imdb_id}/",
                    {**BROWSER_LIKE_HEADERS, "Accept-Language": "en-US,en;q=0.9"},
                )
            return st, parse_imdb_html_payload(html_en, is_ptbr=False) if st == 200 else {}

        async def _get_pt() -> tuple[int, dict[str, Any]]:
            if not include_ptbr:
                return 0, {}
            async with domain_semaphores.get("imdb"):
                st, html_pt = await _read_bounded_html(
                    client,
                    f"https://www.imdb.com/pt/title/{imdb_id}/",
                    {**BROWSER_LIKE_HEADERS, "Accept-Language": "pt-BR,pt;q=0.9,en;q=0.5"},
                )
            return st, parse_imdb_html_payload(html_pt, is_ptbr=True) if st == 200 else {}

        cdn_task = cls.fetch_imdb_suggestion_cdn(client, imdb_id)
        en_task = _get_en()
        pt_task = _get_pt()
        cdn_res, (en_status, en_data), (pt_status, pt_data) = await asyncio.gather(
            cdn_task, en_task, pt_task, return_exceptions=False
        )

        merged: dict[str, Any] = {}
        for k, v in cdn_res.items():
            if v:
                merged[k] = v
        for k, v in en_data.items():
            if v and not k.startswith("_"):
                merged[k] = v
        for k in ("title_ptbr", "synopsis_ptbr", "genres_ptbr"):
            if pt_data.get(k):
                merged[k] = pt_data[k]

        waf_blocked = en_status in (202, 403, 429) or pt_status in (202, 403, 429)
        status_label: IMDbScrapeStatus = "error"
        if en_data.get("_source_layer") == "ok_next_data":
            status_label = "ok_next_data"
        elif en_data.get("_source_layer") == "ok_ld_json":
            status_label = "ok_ld_json"
        elif cdn_res:
            status_label = "ok_suggestion_cdn"

        used_cinemeta = False
        if waf_blocked or not merged.get("synopsis"):
            cm_data, cm_eps = await cls.fetch_cinemeta_imdb_mirror(
                client, imdb_id, is_series=is_series
            )
            for k, v in cm_data.items():
                if v and not merged.get(k):
                    merged[k] = v
            if cm_eps:
                merged["_cinemeta_episodes"] = cm_eps
            if cm_data.get("synopsis") or cm_data.get("directors"):
                used_cinemeta = True
                status_label = "ok_cinemeta"

        if waf_blocked or not merged.get("synopsis") or not merged.get("poster_url"):
            wd_data = await cls.fetch_wikidata_expanded(client, imdb_id)
            for k, v in wd_data.items():
                if v and not merged.get(k):
                    merged[k] = v
            if waf_blocked and not used_cinemeta:
                status_label = "waf_202_fallback"
                warnings.append(
                    "IMDb aplicou desafio WAF (HTTP 202); acionado fallback CDN/Wikidata."
                )

        return merged, status_label, warnings

    @staticmethod
    async def fetch_rich_tmdb(
        client: httpx.AsyncClient,
        imdb_id: str,
        *,
        fallback_title: Optional[str] = None,
        fallback_year: Optional[int] = None,
        is_series: bool = False,
        known_people: Optional[list[str]] = None,
    ) -> tuple[dict[str, Any], Optional[tuple[str, int]]]:
        """Fetch PT-BR & EN-US metadata from TMDB via /find or verified /search fallback."""
        read_token, api_key = resolve_tmdb_credential()
        if not read_token and not api_key:
            return {}, None

        headers = {"Accept": "application/json"}
        base_params: dict[str, str] = {}
        if read_token:
            headers["Authorization"] = f"Bearer {read_token}"
        elif api_key:
            base_params["api_key"] = api_key

        try:
            async with domain_semaphores.get("tmdb"):
                find_r = await client.get(
                    f"https://api.themoviedb.org/3/find/{imdb_id}",
                    params={**base_params, "external_source": "imdb_id", "language": "pt-BR"},
                    headers=headers,
                )
            movies: list[dict[str, Any]] = []
            tvs: list[dict[str, Any]] = []
            if find_r.status_code == 200:
                fdata = find_r.json()
                movies = fdata.get("movie_results") or []
                tvs = fdata.get("tv_results") or []

            matched_via_search = False
            search_candidates_count = 0
            item: Optional[dict[str, Any]] = (
                movies[0] if movies else (tvs[0] if tvs else None)
            )
            is_movie = bool(movies) if item else (not is_series)

            # Fallback: deterministic /search/{movie|tv} when TMDB lacks external_ids.imdb_id
            if (not isinstance(item, dict) or not item.get("id")) and fallback_title:
                search_path = "tv" if is_series else "movie"
                s_params: dict[str, str] = {
                    **base_params,
                    "query": fallback_title,
                    "language": "pt-BR",
                }
                if fallback_year:
                    yr_key = "first_air_date_year" if is_series else "year"
                    s_params[yr_key] = str(fallback_year)
                async with domain_semaphores.get("tmdb"):
                    srch_r = await client.get(
                        f"https://api.themoviedb.org/3/search/{search_path}",
                        params=s_params,
                        headers=headers,
                    )
                if srch_r.status_code == 200:
                    target_norm = _norm_title_cmp(fallback_title)
                    valid_cands: list[dict[str, Any]] = []
                    for cand in (srch_r.json().get("results") or [])[:5]:
                        if not isinstance(cand, dict) or not cand.get("id"):
                            continue
                        c_t1 = _norm_title_cmp(cand.get("title") or cand.get("name"))
                        c_t2 = _norm_title_cmp(
                            cand.get("original_title") or cand.get("original_name")
                        )
                        if target_norm not in (c_t1, c_t2):
                            continue
                        c_dt = str(cand.get("release_date") or cand.get("first_air_date") or "")
                        if fallback_year and len(c_dt) >= 4 and c_dt[:4].isdigit():
                            if abs(int(c_dt[:4]) - int(fallback_year)) > 1:
                                continue
                        valid_cands.append(cand)
                    if valid_cands:
                        item = valid_cands[0]
                        is_movie = not is_series
                        matched_via_search = True
                        search_candidates_count = len(valid_cands)

            if not isinstance(item, dict) or not item.get("id"):
                return {}, None

            tmdb_id = int(item["id"])
            media_path = "movie" if is_movie else "tv"

            async with domain_semaphores.get("tmdb"):
                pt_det_r, en_det_r = await asyncio.gather(
                    client.get(
                        f"https://api.themoviedb.org/3/{media_path}/{tmdb_id}",
                        params={
                            **base_params,
                            "language": "pt-BR",
                            "append_to_response": (
                                "credits,videos,watch/providers,content_ratings,"
                                "release_dates,external_ids"
                            ),
                        },
                        headers=headers,
                    ),
                    client.get(
                        f"https://api.themoviedb.org/3/{media_path}/{tmdb_id}",
                        params={
                            **base_params,
                            "language": "en-US",
                            "append_to_response": "videos",
                        },
                        headers=headers,
                    ),
                )

            if matched_via_search and pt_det_r.status_code == 200:
                pt_check = pt_det_r.json()
                ext_imdb = EntityResolutionService.normalize_imdb_id(
                    (pt_check.get("external_ids") or {}).get("imdb_id")
                )
                # Guard against homonym collision: reject if linked to another IMDb ID
                if ext_imdb and ext_imdb != imdb_id:
                    return {}, None
                if not ext_imdb and search_candidates_count > 1 and known_people:
                    cred_check = pt_check.get("credits") or {}
                    tmdb_names = {
                        _norm_title_cmp(p.get("name"))
                        for p in (cred_check.get("cast") or []) + (cred_check.get("crew") or [])
                        if isinstance(p, dict) and p.get("name")
                    }
                    known_norms = {_norm_title_cmp(n) for n in known_people if n}
                    if known_norms and not (tmdb_names & known_norms):
                        return {}, None

            out: dict[str, Any] = {
                "tmdb_id": tmdb_id,
                "title_ptbr": item.get("title") or item.get("name"),
                "synopsis_ptbr": item.get("overview"),
                "poster_url": (
                    f"https://image.tmdb.org/t/p/w500{item['poster_path']}"
                    if item.get("poster_path")
                    else None
                ),
                "backdrop_url": (
                    f"https://image.tmdb.org/t/p/original{item['backdrop_path']}"
                    if item.get("backdrop_path")
                    else None
                ),
            }

            if pt_det_r.status_code == 200:
                pt_d = pt_det_r.json()
                if pt_d.get("overview"):
                    out["synopsis_ptbr"] = pt_d["overview"]
                if pt_d.get("tagline"):
                    out["tagline"] = pt_d["tagline"]
                rel_dt = pt_d.get("release_date") or pt_d.get("first_air_date")
                if rel_dt:
                    out["release_date"] = str(rel_dt)[:10]
                rt = pt_d.get("runtime") or (
                    (pt_d.get("episode_run_time") or [None])[0]
                    if isinstance(pt_d.get("episode_run_time"), list)
                    else None
                )
                if isinstance(rt, int) and rt > 0:
                    out["runtime_minutes"] = rt
                if pt_d.get("number_of_seasons"):
                    out["total_seasons"] = int(pt_d["number_of_seasons"])
                if pt_d.get("status"):
                    out["status"] = pt_d["status"]
                nets = pt_d.get("networks") or []
                if nets and isinstance(nets[0], dict) and nets[0].get("name"):
                    out["network"] = nets[0]["name"]
                wp = extract_tmdb_watch_providers(pt_d)
                if wp:
                    out["streaming_providers"] = ", ".join(wp)
                g_names = [
                    g.get("name")
                    for g in (pt_d.get("genres") or [])
                    if isinstance(g, dict) and g.get("name")
                ]
                if g_names:
                    out["genres_ptbr"] = ", ".join(g_names)

                credits = pt_d.get("credits") or {}
                crew = credits.get("crew") or []
                cast_list = credits.get("cast") or []
                dirs = [
                    str(c.get("name")).strip()
                    for c in crew
                    if isinstance(c, dict) and c.get("job") == "Director" and c.get("name")
                ]
                creators = [
                    str(c.get("name")).strip()
                    for c in (pt_d.get("created_by") or [])
                    if isinstance(c, dict) and c.get("name")
                ]
                actors: list[str] = []
                cast_details: list[dict[str, Optional[str]]] = []
                for c in cast_list[:15]:
                    if isinstance(c, dict) and c.get("name"):
                        nm = str(c["name"]).strip()
                        actors.append(nm)
                        cast_details.append(
                            {
                                "name": nm,
                                "character_name": str(c.get("character") or "").strip() or None,
                            }
                        )
                if dirs:
                    out["directors"] = ", ".join(dict.fromkeys(dirs))
                if creators:
                    out["creators"] = ", ".join(dict.fromkeys(creators))
                if actors:
                    out["cast_members"] = ", ".join(dict.fromkeys(actors))
                if cast_details:
                    out["cast_details"] = cast_details

                for vid in (pt_d.get("videos") or {}).get("results") or []:
                    if (
                        isinstance(vid, dict)
                        and vid.get("site") == "YouTube"
                        and vid.get("type") in ("Trailer", "Teaser")
                        and vid.get("key")
                    ):
                        out["trailer_url"] = f"https://www.youtube.com/watch?v={vid['key']}"
                        break

            if en_det_r.status_code == 200:
                en_d = en_det_r.json()
                if en_d.get("overview"):
                    out["synopsis"] = en_d["overview"]
                if not out.get("trailer_url"):
                    for vid in (en_d.get("videos") or {}).get("results") or []:
                        if (
                            isinstance(vid, dict)
                            and vid.get("site") == "YouTube"
                            and vid.get("type") in ("Trailer", "Teaser")
                            and vid.get("key")
                        ):
                            out["trailer_url"] = f"https://www.youtube.com/watch?v={vid['key']}"
                            break

            return out, (media_path, tmdb_id)
        except Exception:
            return {}, None

    @classmethod
    async def fetch_series_episodes(
        cls,
        client: httpx.AsyncClient,
        imdb_id: str,
        *,
        tmdb_tv_id: Optional[int] = None,
        target_seasons: Optional[list[int]] = None,
        max_fallback_seasons: int = 4,
    ) -> tuple[list[dict[str, Any]], Optional[int]]:
        """Fetch series episodes via TVMaze 1-shot primary or capped TMDB/IMDb season fallback."""
        episodes_out: list[dict[str, Any]] = []
        tvmaze_id: Optional[int] = None

        # 1. TVMaze 1-shot (returns ALL seasons with real titles, airdate, summary, rating)
        try:
            async with domain_semaphores.get("tvmaze"):
                lk = await client.get(
                    "https://api.tvmaze.com/lookup/shows",
                    params={"imdb": imdb_id},
                )
            if lk.status_code == 200 and isinstance(lk.json(), dict) and lk.json().get("id"):
                tvmaze_id = int(lk.json()["id"])
                async with domain_semaphores.get("tvmaze"):
                    ep_r = await client.get(f"https://api.tvmaze.com/shows/{tvmaze_id}/episodes")
                if ep_r.status_code == 200 and isinstance(ep_r.json(), list):
                    for ep in ep_r.json():
                        if not isinstance(ep, dict):
                            continue
                        s_num = int(ep.get("season") or 0)
                        e_num = int(ep.get("number") or 0)
                        if s_num <= 0 or e_num <= 0:
                            continue
                        if target_seasons and s_num not in target_seasons:
                            continue
                        episodes_out.append(
                            {
                                "season": s_num,
                                "episode": e_num,
                                "title": str(ep.get("name") or "").strip() or None,
                                "air_date": str(ep.get("airdate") or "").strip() or None,
                                "overview": _strip_html(ep.get("summary")),
                                "runtime_minutes": ep.get("runtime"),
                                "rating_score": (ep.get("rating") or {}).get("average")
                                if isinstance(ep.get("rating"), dict)
                                else None,
                            }
                        )
                    if episodes_out:
                        return episodes_out, tvmaze_id
        except Exception:
            pass

        seasons_to_fetch = (target_seasons or [1, 2, 3, 4])[:max_fallback_seasons]

        # 2. TMDB season fallback (capped to max_fallback_seasons)
        read_token, api_key = resolve_tmdb_credential()
        if tmdb_tv_id and (read_token or api_key):
            headers = {"Accept": "application/json"}
            params: dict[str, str] = {"language": "pt-BR"}
            if read_token:
                headers["Authorization"] = f"Bearer {read_token}"
            elif api_key:
                params["api_key"] = api_key

            async def _fetch_tmdb_s(s_num: int) -> list[dict[str, Any]]:
                try:
                    async with domain_semaphores.get("tmdb"):
                        sr = await client.get(
                            f"https://api.themoviedb.org/3/tv/{tmdb_tv_id}/season/{s_num}",
                            params=params,
                            headers=headers,
                        )
                    if sr.status_code != 200:
                        return []
                    rows: list[dict[str, Any]] = []
                    for ep in sr.json().get("episodes") or []:
                        if not isinstance(ep, dict):
                            continue
                        e_num = int(ep.get("episode_number") or 0)
                        if e_num <= 0:
                            continue
                        rows.append(
                            {
                                "season": s_num,
                                "episode": e_num,
                                "title": str(ep.get("name") or "").strip() or None,
                                "air_date": str(ep.get("air_date") or "").strip() or None,
                                "overview": _strip_html(ep.get("overview")),
                                "runtime_minutes": ep.get("runtime"),
                                "rating_score": ep.get("vote_average"),
                            }
                        )
                    return rows
                except Exception:
                    return []

            season_batches = await asyncio.gather(*(_fetch_tmdb_s(s) for s in seasons_to_fetch))
            for batch in season_batches:
                episodes_out.extend(batch)
            if episodes_out:
                return episodes_out, tvmaze_id

        # 3. Cinemeta open IMDb JSON mirror for series episodes (WAF-free)
        _, cm_eps = await cls.fetch_cinemeta_imdb_mirror(client, imdb_id, is_series=True)
        if cm_eps:
            if target_seasons:
                cm_eps = [e for e in cm_eps if int(e.get("season") or 0) in target_seasons]
            if cm_eps:
                return cm_eps, tvmaze_id

        # 4. IMDb /episodes/?season={s} __NEXT_DATA__ fallback (capped to max_fallback_seasons)
        if STRICT_IMDB_RE.match(imdb_id):
            for s_num in seasons_to_fetch:
                try:
                    async with domain_semaphores.get("imdb"):
                        st, body = await _read_bounded_html(
                            client,
                            f"https://www.imdb.com/title/{imdb_id}/episodes/?season={s_num}",
                            {**BROWSER_LIKE_HEADERS, "Accept-Language": "en-US,en;q=0.9"},
                        )
                    if st != 200 or not body:
                        continue
                    nm = re.search(
                        r'<script[^>]+id=["\']__NEXT_DATA__["\'][^>]*>(.*?)</script>',
                        body,
                        re.DOTALL | re.IGNORECASE,
                    )
                    if not nm:
                        continue
                    nd = json.loads(nm.group(1).strip())
                    items = (
                        ((nd.get("props") or {}).get("pageProps") or {}).get("contentData") or {}
                    ).get("section", {}).get("episodes", {}).get("items") or []
                    for idx, it in enumerate(items, start=1):
                        if not isinstance(it, dict):
                            continue
                        e_num = int(it.get("episode") or idx)
                        rel = it.get("releaseDate") or {}
                        air_dt = None
                        if isinstance(rel, dict) and rel.get("year"):
                            yr = int(rel["year"])
                            mo = int(rel.get("month") or 0)
                            dy = int(rel.get("day") or 0)
                            air_dt = (
                                f"{yr:04d}-{mo:02d}-{dy:02d}"
                                if (mo and dy)
                                else (f"{yr:04d}-{mo:02d}" if mo else f"{yr:04d}")
                            )
                        ep_tt = str(it.get("id") or "").strip()
                        episodes_out.append(
                            {
                                "episode_imdb_id": ep_tt if STRICT_IMDB_RE.match(ep_tt) else None,
                                "season": s_num,
                                "episode": e_num,
                                "title": str(it.get("titleText") or "").strip() or None,
                                "air_date": air_dt,
                                "overview": _strip_html(it.get("plot")),
                                "rating_score": it.get("aggregateRating"),
                                "rating_votes": it.get("voteCount"),
                            }
                        )
                except Exception:
                    continue

        return episodes_out, tvmaze_id

    @staticmethod
    def upsert_hydrated_episodes(
        session: Session,
        show_imdb_id: str,
        episodes_payload: list[dict[str, Any]],
        *,
        force: bool = False,
    ) -> int:
        """Batch-upsert hydrated episode titles, air_date and overview (AMP-03)."""
        if not episodes_payload:
            return 0

        existing_rows = list(
            session.exec(
                select(IMDbEpisodeCatalog).where(IMDbEpisodeCatalog.show_imdb_id == show_imdb_id)
            ).all()
        )
        by_se: dict[tuple[int, int], IMDbEpisodeCatalog] = {}
        by_pk: dict[str, IMDbEpisodeCatalog] = {}
        for r in existing_rows:
            by_pk[r.episode_imdb_id] = r
            if r.season and r.episode:
                by_se[(int(r.season), int(r.episode))] = r

        now_iso = _utc_iso()
        updated = 0
        new_rows: list[IMDbEpisodeCatalog] = []

        for ep in episodes_payload:
            s_num = int(ep.get("season") or 0)
            e_num = int(ep.get("episode") or 0)
            if s_num <= 0 or e_num <= 0:
                continue

            incoming_title = str(ep.get("title") or "").strip() or None
            incoming_air = str(ep.get("air_date") or "").strip() or None
            incoming_ov = _strip_html(ep.get("overview"))
            incoming_rt = ep.get("runtime_minutes")
            incoming_score = ep.get("rating_score")
            incoming_votes = ep.get("rating_votes")

            existing = by_se.get((s_num, e_num))
            if existing is not None:
                row_changed = False
                if incoming_title and not _is_generic_ep_title(incoming_title):
                    if force or _is_generic_ep_title(existing.title):
                        if existing.title != incoming_title:
                            existing.title = incoming_title
                            row_changed = True
                if incoming_air and (
                    force
                    or not existing.air_date
                    or len(incoming_air) > len(existing.air_date or "")
                ):
                    if existing.air_date != incoming_air:
                        existing.air_date = incoming_air
                        row_changed = True
                if incoming_ov and (
                    force
                    or not existing.overview
                    or len(incoming_ov) > len(existing.overview or "") + 15
                ):
                    if existing.overview != incoming_ov:
                        existing.overview = incoming_ov
                        row_changed = True
                if (
                    isinstance(incoming_rt, int)
                    and incoming_rt > 0
                    and not existing.runtime_minutes
                ):
                    existing.runtime_minutes = incoming_rt
                    row_changed = True
                if (
                    isinstance(incoming_score, (int, float))
                    and incoming_score > 0
                    and (force or not existing.rating_score)
                ):
                    existing.rating_score = float(incoming_score)
                    row_changed = True
                if (
                    isinstance(incoming_votes, int)
                    and incoming_votes > 0
                    and (force or not existing.rating_votes)
                ):
                    existing.rating_votes = incoming_votes
                    row_changed = True
                if row_changed:
                    existing.updated_at = now_iso
                    session.add(existing)
                    updated += 1
            else:
                cand_pk = str(ep.get("episode_imdb_id") or "").strip()
                if not cand_pk or cand_pk in by_pk:
                    cand_pk = f"{show_imdb_id}:S{s_num:02d}E{e_num:03d}"
                if cand_pk in by_pk:
                    continue
                yr_val: Optional[int] = None
                if incoming_air and len(incoming_air) >= 4 and incoming_air[:4].isdigit():
                    yr_val = int(incoming_air[:4])
                new_row = IMDbEpisodeCatalog(
                    episode_imdb_id=cand_pk,
                    show_imdb_id=show_imdb_id,
                    season=s_num,
                    episode=e_num,
                    title=incoming_title or f"Episódio {e_num}",
                    air_date=incoming_air,
                    overview=incoming_ov,
                    start_year=yr_val,
                    runtime_minutes=int(incoming_rt)
                    if isinstance(incoming_rt, int) and incoming_rt > 0
                    else None,
                    rating_score=float(incoming_score)
                    if isinstance(incoming_score, (int, float)) and incoming_score > 0
                    else None,
                    rating_votes=int(incoming_votes)
                    if isinstance(incoming_votes, int) and incoming_votes > 0
                    else 0,
                    updated_at=now_iso,
                )
                by_pk[cand_pk] = new_row
                by_se[(s_num, e_num)] = new_row
                new_rows.append(new_row)
                updated += 1

        if new_rows:
            session.add_all(new_rows)
        return updated

    @staticmethod
    async def resolve_deterministic_imdb_id(
        session: Session,
        work_identifier: str | int,
        client: httpx.AsyncClient,
    ) -> Optional[str]:
        """Resolve canonical ttXXXXXXX from local DB or deterministic TMDB/TVMaze cross-ref (5B)."""
        ident = str(work_identifier).strip()
        norm = EntityResolutionService.normalize_imdb_id(ident)
        if norm and STRICT_IMDB_RE.match(norm):
            return norm

        if ident.isdigit():
            num = int(ident)
            cat = session.exec(
                select(IMDbCatalogShow).where(IMDbCatalogShow.imdb_num == num)
            ).first()
            if cat and cat.imdb_id:
                return EntityResolutionService.normalize_imdb_id(cat.imdb_id)
            padded = f"tt{ident.zfill(7)}"
            cat_pad = session.get(IMDbCatalogShow, padded)
            if cat_pad:
                return cat_pad.imdb_id
            mw = session.get(MediaWork, num)
            if mw and mw.imdb_id:
                return EntityResolutionService.normalize_imdb_id(mw.imdb_id)
            sr = session.get(ShowRecord, num)
            if sr and sr.imdb_id:
                return EntityResolutionService.normalize_imdb_id(sr.imdb_id)

            # Deterministic TMDB /external_ids fallback
            read_token, api_key = resolve_tmdb_credential()
            if read_token or api_key:
                headers = {"Accept": "application/json"}
                params: dict[str, str] = {}
                if read_token:
                    headers["Authorization"] = f"Bearer {read_token}"
                elif api_key:
                    params["api_key"] = api_key
                for mtype in ("tv", "movie"):
                    try:
                        async with domain_semaphores.get("tmdb"):
                            r = await client.get(
                                f"https://api.themoviedb.org/3/{mtype}/{num}/external_ids",
                                params=params,
                                headers=headers,
                            )
                        if r.status_code == 200:
                            ext_imdb = EntityResolutionService.normalize_imdb_id(
                                r.json().get("imdb_id")
                            )
                            if ext_imdb and STRICT_IMDB_RE.match(ext_imdb):
                                return ext_imdb
                    except Exception:
                        continue
        return None

    @classmethod
    async def fetch_ptbr_synopsis_jit(
        cls,
        session: Session,
        work_identifier: str | int,
    ) -> dict[str, Any]:
        """Explicit user-triggered JIT lookup for missing PT-BR synopsis (DEC-006)."""
        http_client = create_shared_http_client(
            timeout=SCRAPE_TIMEOUT_SEC, headers=DEFAULT_BOT_HEADERS
        )
        try:
            imdb_id = await cls.resolve_deterministic_imdb_id(session, work_identifier, http_client)
            if not imdb_id:
                return {"found": False, "imdb_id": None, "synopsis_ptbr": None, "source": None}

            lock = _get_singleflight_lock(_INFLIGHT_PTBR_LOCKS, imdb_id)
            async with lock:
                row = session.get(IMDbCatalogShow, imdb_id)
                if row and (row.synopsis_ptbr or "").strip():
                    return {
                        "found": True,
                        "imdb_id": imdb_id,
                        "synopsis_ptbr": row.synopsis_ptbr,
                        "title_ptbr": row.title_ptbr,
                        "source": "cache",
                    }
                snap_title = row.primary_title if row else None
                snap_year = row.start_year if row else None
                snap_is_series = bool(
                    row
                    and row.title_type in ("tvSeries", "tvMiniSeries", "tv_show", "mini_series")
                )
                snap_syn_en = (row.synopsis if row else None) or None
                snap_people = [
                    p.strip()
                    for p in f"{(row.directors if row else '') or ''},"
                    f"{(row.cast_members if row else '') or ''}".split(",")
                    if p.strip()
                ]
                session.rollback()

                tmdb_task = cls.fetch_rich_tmdb(
                    http_client,
                    imdb_id,
                    fallback_title=snap_title,
                    fallback_year=snap_year,
                    is_series=snap_is_series,
                    known_people=snap_people,
                )
                imdb_pt_task = cls.scrape_imdb_3layer(
                    http_client, imdb_id, include_ptbr=True, is_series=snap_is_series
                )
                (tmdb_data, _), (imdb_data, _, _) = await asyncio.gather(tmdb_task, imdb_pt_task)

                syn_pt = _strip_html(tmdb_data.get("synopsis_ptbr"))
                src = "tmdb" if (syn_pt and len(syn_pt) >= 15) else None
                if not src:
                    cand_pt = _strip_html(imdb_data.get("synopsis_ptbr"))
                    if cand_pt and len(cand_pt) >= 15:
                        syn_pt = cand_pt
                        src = "imdb_pt"

                best_en = _strip_html(
                    tmdb_data.get("synopsis") or imdb_data.get("synopsis") or snap_syn_en
                )
                if not src and best_en and len(best_en) >= 20:
                    tr_pt = await cls.translate_synopsis_en_to_ptbr(http_client, best_en)
                    if tr_pt and len(tr_pt) >= 15:
                        syn_pt = tr_pt
                        src = "auto_ptbr"

                title_pt = (
                    str(tmdb_data.get("title_ptbr") or imdb_data.get("title_ptbr") or "").strip()
                    or None
                )
                if row is not None and (syn_pt or title_pt or best_en):
                    row = session.get(IMDbCatalogShow, imdb_id)
                    if row is not None:
                        if syn_pt:
                            row.synopsis_ptbr = syn_pt
                        if best_en and not (row.synopsis or "").strip():
                            row.synopsis = best_en
                        if title_pt and not (row.title_ptbr or "").strip():
                            row.title_ptbr = title_pt
                        row.updated_at = _utc_iso()
                        session.add(row)
                        session.commit()
                        discovery_cache.invalidate()

                return {
                    "found": bool(syn_pt),
                    "imdb_id": imdb_id,
                    "synopsis_ptbr": syn_pt,
                    "title_ptbr": title_pt,
                    "source": src,
                }
        finally:
            await http_client.aclose()

    @classmethod
    async def execute_deep_refresh(
        cls,
        session: Session,
        eztv_session: Session,
        work_identifier: str | int,
        *,
        force: bool = False,
    ) -> dict[str, Any]:
        """Execute Trifásico Deep Refresh: Snapshot -> Fan-Out -> Atomic Commit (AMP-02)."""
        http_client = create_shared_http_client(
            timeout=SCRAPE_TIMEOUT_SEC, headers=DEFAULT_BOT_HEADERS
        )
        try:
            imdb_id = await cls.resolve_deterministic_imdb_id(session, work_identifier, http_client)
            if not imdb_id or not STRICT_IMDB_RE.match(imdb_id):
                raise ValueError(
                    f"Não foi possível resolver um IMDb ID válido para '{work_identifier}'."
                )

            lock = _get_singleflight_lock(_INFLIGHT_REFRESH_LOCKS, imdb_id)
            async with lock:
                # Phase 1: Snapshot Read (release transaction before any external HTTP await!)
                row = session.get(IMDbCatalogShow, imdb_id)
                snap_title = (row.primary_title if row else None) or imdb_id
                snap_year = row.start_year if row else None
                snap_type = row.title_type if row else "movie"
                snap_tmdb_id = row.tmdb_id if row else None
                snap_syn_en = (row.synopsis if row else None) or None
                snap_syn_pt = (row.synopsis_ptbr if row else None) or None
                snap_people = [
                    p.strip()
                    for p in f"{(row.directors if row else '') or ''},"
                    f"{(row.cast_members if row else '') or ''}".split(",")
                    if p.strip()
                ]
                is_series = snap_type in ("tvSeries", "tvMiniSeries", "tv_show", "mini_series")

                needs_imdb_scrape = force or (
                    row is None
                    or not (row.poster_url or "").strip()
                    or not (row.synopsis_ptbr or "").strip()
                    or not (row.synopsis or "").strip()
                    or not (row.directors or "").strip()
                    or not (row.cast_members or "").strip()
                    or not (row.release_date and len(row.release_date) >= 7)
                    or not (row.trailer_url or "").strip()
                    or not row.rating_score
                )
                session.rollback()
                eztv_session.rollback()

                # Phase 2: Pure Async HTTP Fan-Out (Metadata || Episodes || P2P Sources)
                tmdb_data, tmdb_ref = await cls.fetch_rich_tmdb(
                    http_client,
                    imdb_id,
                    fallback_title=snap_title if snap_title != imdb_id else None,
                    fallback_year=snap_year,
                    is_series=is_series,
                    known_people=snap_people,
                )
                eff_tmdb_tv_id = (
                    tmdb_ref[1]
                    if (tmdb_ref and tmdb_ref[0] == "tv")
                    else (snap_tmdb_id if is_series else None)
                )

                still_missing_core = (
                    force
                    or needs_imdb_scrape
                    and (
                        not (tmdb_data.get("poster_url") or (row and row.poster_url))
                        or not (tmdb_data.get("synopsis_ptbr") or (row and row.synopsis_ptbr))
                        or not (tmdb_data.get("synopsis") or (row and row.synopsis))
                        or not (tmdb_data.get("directors") or (row and row.directors))
                        or not (tmdb_data.get("cast_members") or (row and row.cast_members))
                        or not (tmdb_data.get("trailer_url") or (row and row.trailer_url))
                    )
                )

                async def _noop_imdb() -> tuple[dict[str, Any], IMDbScrapeStatus, list[str]]:
                    return {}, "skipped", []

                async def _noop_eps() -> tuple[list[dict[str, Any]], Optional[int]]:
                    return [], None

                async def _refresh_p2p() -> dict[str, Any]:
                    try:
                        main_bind = session.get_bind()
                        src_bind = eztv_session.get_bind()
                        with Session(src_bind) as s_sess, Session(main_bind) as m_sess:
                            return await SourcesRegistryService.get_releases_for_imdb(
                                sources_session=s_sess,
                                mainstream_session=m_sess,
                                imdb_id=imdb_id,
                                include_live=True,
                                live_mode="force",
                                title=snap_title,
                                year=snap_year,
                            )
                    except Exception as exc:
                        logger.warning("Deep refresh P2P warning for %s: %s", imdb_id, exc)
                        return {"items": [], "available_sources": []}

                imdb_task = (
                    cls.scrape_imdb_3layer(
                        http_client, imdb_id, include_ptbr=True, is_series=is_series
                    )
                    if still_missing_core
                    else _noop_imdb()
                )
                eps_task = (
                    cls.fetch_series_episodes(
                        http_client,
                        imdb_id,
                        tmdb_tv_id=eff_tmdb_tv_id,
                        max_fallback_seasons=4,
                    )
                    if is_series
                    else _noop_eps()
                )
                p2p_task = _refresh_p2p()

                (
                    (imdb_data, scrape_status, warnings),
                    (episodes_payload, tvmaze_id),
                    p2p_res,
                ) = await asyncio.gather(imdb_task, eps_task, p2p_task)

                if is_series and not episodes_payload and imdb_data.get("_cinemeta_episodes"):
                    episodes_payload = list(imdb_data["_cinemeta_episodes"])

                cand_en_syn = _strip_html(
                    tmdb_data.get("synopsis") or imdb_data.get("synopsis") or snap_syn_en
                )
                cand_pt_syn = _strip_html(
                    tmdb_data.get("synopsis_ptbr") or imdb_data.get("synopsis_ptbr")
                )
                auto_translated_pt: Optional[str] = None
                if (
                    cand_en_syn
                    and len(cand_en_syn) >= 20
                    and not cand_pt_syn
                    and (force or not snap_syn_pt)
                ):
                    auto_translated_pt = await cls.translate_synopsis_en_to_ptbr(
                        http_client, cand_en_syn
                    )

                # Phase 3: Short Atomic Commit with Smart Upgrade / Replace-on-Success + AMP-04
                fields_updated: list[str] = []
                row = session.get(IMDbCatalogShow, imdb_id)
                if row is None:
                    digits = imdb_id[2:]
                    row = IMDbCatalogShow(
                        imdb_id=imdb_id,
                        imdb_num=int(digits) if digits.isdigit() else None,
                        title_type="tvSeries" if (is_series or tvmaze_id) else "movie",
                        primary_title=str(
                            imdb_data.get("primary_title")
                            or tmdb_data.get("title_ptbr")
                            or snap_title
                        ),
                    )
                    session.add(row)
                    fields_updated.append("created_catalog_entry")

                # Coalesce TMDB high-res imagery/PT-BR + IMDb authoritative rating/credits/dates
                combined: dict[str, Any] = {}
                for src_dict in (imdb_data, tmdb_data):
                    for k, v in src_dict.items():
                        if v is not None and v != "" and not k.startswith("_"):
                            combined[k] = v
                # Prefer IMDb rating_score/rating_votes & release_date if IMDb returned them
                for auth_k in ("rating_score", "rating_votes", "content_rating"):
                    if imdb_data.get(auth_k):
                        combined[auth_k] = imdb_data[auth_k]
                if not combined.get("trailer_url") and imdb_data.get("trailer_url"):
                    combined["trailer_url"] = imdb_data["trailer_url"]
                # Prefer YouTube trailer from TMDB over IMDb video link when available
                if str(tmdb_data.get("trailer_url") or "").startswith("https://www.youtube.com"):
                    combined["trailer_url"] = tmdb_data["trailer_url"]
                if auto_translated_pt and not combined.get("synopsis_ptbr"):
                    combined["synopsis_ptbr"] = auto_translated_pt

                def _set_str(
                    attr: str, new_val: Optional[str], *, min_len: int = 1, better_len: bool = False
                ) -> None:
                    if not new_val:
                        return
                    cleaned = str(new_val).strip()
                    if len(cleaned) < min_len:
                        return
                    curr = (getattr(row, attr, None) or "").strip()
                    should_write = (
                        not curr or force or (better_len and len(cleaned) > len(curr) + 20)
                    )
                    if should_write and cleaned != curr:
                        setattr(row, attr, cleaned)
                        if attr not in fields_updated:
                            fields_updated.append(attr)

                safe_poster = validate_safe_url(combined.get("poster_url"), ("http", "https"))
                if safe_poster:
                    _set_str("poster_url", safe_poster)
                safe_backdrop = validate_safe_url(combined.get("backdrop_url"), ("http", "https"))
                if safe_backdrop:
                    _set_str("backdrop_url", safe_backdrop)
                safe_trailer = validate_safe_url(combined.get("trailer_url"), ("http", "https"))
                if safe_trailer:
                    curr_tr = (row.trailer_url or "").strip()
                    if (
                        not curr_tr
                        or force
                        or ("youtube.com" in safe_trailer and "youtube.com" not in curr_tr)
                    ) and safe_trailer != curr_tr:
                        row.trailer_url = safe_trailer
                        fields_updated.append("trailer_url")

                _set_str("title_ptbr", combined.get("title_ptbr"))
                _set_str("original_title", combined.get("original_title"))
                _set_str("tagline", combined.get("tagline"))
                _set_str(
                    "synopsis_ptbr",
                    _strip_html(combined.get("synopsis_ptbr")),
                    min_len=15,
                    better_len=True,
                )
                _set_str(
                    "synopsis", _strip_html(combined.get("synopsis")), min_len=15, better_len=True
                )
                _set_str("directors", combined.get("directors"))
                _set_str("creators", combined.get("creators"))
                _set_str("cast_members", combined.get("cast_members"), better_len=True)
                _set_str("content_rating", combined.get("content_rating"))
                _set_str("countries", combined.get("countries"))
                _set_str("languages", combined.get("languages"))
                _set_str("network", combined.get("network"))
                _set_str("status", combined.get("status"))

                new_rd = str(combined.get("release_date") or "").strip()
                curr_rd = (row.release_date or "").strip()
                if (
                    new_rd
                    and (not curr_rd or force or len(new_rd) > len(curr_rd))
                    and new_rd != curr_rd
                ):
                    row.release_date = new_rd
                    fields_updated.append("release_date")
                    if len(new_rd) >= 4 and new_rd[:4].isdigit() and not row.start_year:
                        row.start_year = int(new_rd[:4])

                if (
                    isinstance(combined.get("runtime_minutes"), int)
                    and combined["runtime_minutes"] > 0
                ):
                    if not row.runtime_minutes or force:
                        if row.runtime_minutes != int(combined["runtime_minutes"]):
                            row.runtime_minutes = int(combined["runtime_minutes"])
                            fields_updated.append("runtime_minutes")

                if isinstance(combined.get("total_seasons"), int) and combined["total_seasons"] > 0:
                    if not row.total_seasons or int(combined["total_seasons"]) > int(
                        row.total_seasons or 0
                    ):
                        row.total_seasons = int(combined["total_seasons"])
                        fields_updated.append("total_seasons")

                if combined.get("rating_score") and float(combined["rating_score"]) > 0:
                    new_sc = round(float(combined["rating_score"]), 1)
                    if row.rating_score != new_sc:
                        row.rating_score = new_sc
                        fields_updated.append("rating_score")
                if combined.get("rating_votes") and int(combined["rating_votes"]) > 0:
                    new_vt = int(combined["rating_votes"])
                    if new_vt != int(row.rating_votes or 0):
                        row.rating_votes = new_vt
                        fields_updated.append("rating_votes")

                # AMP-04: Taxonomy-preserving canonical normalization
                raw_g_pt = combined.get("genres_ptbr")
                raw_g_en = combined.get("genres")
                if raw_g_pt or raw_g_en:
                    canon_genres = merge_canonical_genres(
                        raw_g_pt,
                        raw_g_en,
                        None if force else row.genres_ptbr,
                        None if force else row.genres,
                    )
                    if canon_genres:
                        joined_g = ", ".join(canon_genres)
                        if joined_g != (row.genres_ptbr or ""):
                            row.genres_ptbr = joined_g
                            fields_updated.append("genres_ptbr")
                        if raw_g_en and (not row.genres or force):
                            row.genres = str(raw_g_en)

                if combined.get("streaming_providers"):
                    canon_provs = merge_canonical_providers(
                        combined.get("streaming_providers"),
                        None if force else row.streaming_providers,
                        row.network,
                        keep_unknown=True,
                    )
                    if canon_provs:
                        joined_p = ", ".join(canon_provs)
                        if joined_p != (row.streaming_providers or ""):
                            row.streaming_providers = joined_p
                            fields_updated.append("streaming_providers")

                if combined.get("tmdb_id") and (not row.tmdb_id or force):
                    row.tmdb_id = int(combined["tmdb_id"])
                    row.tmdb_synced = 1
                if tvmaze_id and (not row.tvmaze_id or force):
                    row.tvmaze_id = tvmaze_id

                has_p = bool((row.poster_url or "").strip())
                has_s = bool((row.synopsis_ptbr or "").strip() or (row.synopsis or "").strip())
                row.details_fetched = (
                    1 if (has_p and has_s) else (2 if (has_p or has_s) else row.details_fetched)
                )
                row.updated_at = _utc_iso()
                session.add(row)

                episodes_updated = 0
                if episodes_payload:
                    episodes_updated = cls.upsert_hydrated_episodes(
                        session, imdb_id, episodes_payload, force=force
                    )
                    if episodes_updated > 0:
                        max_s = max(
                            (int(e.get("season") or 0) for e in episodes_payload), default=0
                        )
                        if max_s > int(row.total_seasons or 0):
                            row.total_seasons = max_s
                            session.add(row)

                # Propagate refreshed visual metadata onto ShowRecord if tracked by user
                sr = session.exec(select(ShowRecord).where(ShowRecord.imdb_id == imdb_id)).first()
                if sr is not None:
                    if row.poster_url:
                        sr.poster_url = row.poster_url
                    if row.backdrop_url:
                        sr.backdrop_url = row.backdrop_url
                    if row.synopsis_ptbr or row.synopsis:
                        sr.overview = row.synopsis_ptbr or row.synopsis or sr.overview
                    if row.rating_score:
                        sr.rating = float(row.rating_score)
                    if row.title_ptbr:
                        sr.title = row.title_ptbr
                    sr.updated_at = datetime.now(timezone.utc)
                    session.add(sr)

                # Propagate onto EZTVShow if present
                try:
                    ez = eztv_session.exec(
                        select(EZTVShow).where(EZTVShow.imdb_id == imdb_id)
                    ).first()
                    if ez is not None:
                        if row.poster_url and (not ez.poster_url or force):
                            ez.poster_url = row.poster_url
                        best_syn = row.synopsis_ptbr or row.synopsis
                        if best_syn and (not ez.synopsis or force):
                            ez.synopsis = best_syn
                        eztv_session.add(ez)
                        eztv_session.commit()
                except Exception:
                    eztv_session.rollback()

                session.commit()
                discovery_cache.invalidate()
                catalog_cache.invalidate()

                from src.backend.repositories.discovery_engine import DiscoveryEngineRepository

                dossier = DiscoveryEngineRepository.get_work_dossier(
                    session, imdb_id, eztv_session=eztv_session
                )
                if dossier is not None and combined.get("cast_details"):
                    char_map = {
                        c["name"]: c.get("character_name")
                        for c in combined["cast_details"]
                        if isinstance(c, dict) and c.get("name")
                    }
                    for cr in dossier.get("credits") or []:
                        if cr.get("role_type") == "actor" and not cr.get("character_name"):
                            cr["character_name"] = char_map.get(cr.get("name"))

                releases_items = p2p_res.get("items") or []
                avail_sources = list(
                    dict.fromkeys(
                        list(p2p_res.get("available_sources") or [])
                        + list((dossier or {}).get("media_sources") or [])
                    )
                )
                return {
                    "dossier": dossier,
                    "diff": {
                        "imdb_id": imdb_id,
                        "force": force,
                        "fields_updated": fields_updated,
                        "episodes_updated": episodes_updated,
                        "sources_count": len(avail_sources),
                        "releases_found": len(releases_items),
                        "imdb_scrape_status": scrape_status,
                        "warnings": warnings,
                    },
                }
        finally:
            await http_client.aclose()
