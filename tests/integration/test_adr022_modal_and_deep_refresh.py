"""Integration & unit tests for ADR-022 (Safe-Rebuild, Dossier, Deep Refresh & IMDb Scraper)."""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest
import respx
from fastapi.testclient import TestClient
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine, text

import src.backend.models  # noqa: F401
from src.backend.core.database import get_eztv_session, get_session, init_db
from src.backend.main import app
from src.backend.models.catalog_domain import IMDbCatalogShow, IMDbEpisodeCatalog, imdb_metadata
from src.backend.models.eztv_db import eztv_metadata
from src.backend.models.sources_db import ExternalSourceRecord, sources_metadata


@pytest.fixture
def adr022_engines():
    ms_engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    src_engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    SQLModel.metadata.create_all(ms_engine)
    imdb_metadata.create_all(ms_engine)
    init_db(ms_engine)

    SQLModel.metadata.create_all(src_engine)
    eztv_metadata.create_all(src_engine)
    sources_metadata.create_all(src_engine)

    with Session(ms_engine) as ms:
        # 1. Massive >300 episode series (320 eps across 2 seasons)
        ms.add(
            IMDbCatalogShow(
                imdb_id="tt9200001",
                imdb_num=9200001,
                title_type="tvSeries",
                primary_title="Long Odyssey",
                title_ptbr="Longa Odisseia",
                start_year=2024,
                release_date="2024-03-15",
                status="Running",
                genres="Sci-Fi, Mystery",
                genres_ptbr="Ficção Científica, Mistério",
                synopsis="English overview of Long Odyssey.",
                synopsis_ptbr="Sinopse em português de Longa Odisseia.",
                directors="Jane Doe",
                cast_members="Actor One, Actor Two, Actor Three",
                trailer_url="https://www.youtube.com/watch?v=dQw4w9WgXcQ",
                rating_score=8.5,
                rating_votes=14200,
                poster_url="https://img.example.com/odyssey.jpg",
            )
        )
        ep_rows = []
        for s_num in (1, 2):
            for e_num in range(1, 161):
                ep_rows.append(
                    IMDbEpisodeCatalog(
                        episode_imdb_id=f"tt92{s_num:02d}{e_num:03d}",
                        show_imdb_id="tt9200001",
                        season=s_num,
                        episode=e_num,
                        title=f"Cap {s_num}.{e_num}",
                        air_date=f"2024-0{s_num}-01",
                        overview=f"Resumo do ep {e_num}",
                        rating_score=8.1,
                    )
                )
        ms.add_all(ep_rows)

        # 2. Hollow series ("Episode #1.1" without synopsis/poster) for Deep Refresh & Scraper
        ms.add(
            IMDbCatalogShow(
                imdb_id="tt9200002",
                imdb_num=9200002,
                title_type="tvSeries",
                primary_title="Sight Unseen Test",
                start_year=2024,
                genres="Crime, Drama",
                rating_score=6.4,
                rating_votes=1200,
            )
        )
        ms.add(
            IMDbEpisodeCatalog(
                episode_imdb_id="tt9299001",
                show_imdb_id="tt9200002",
                season=1,
                episode=1,
                title="Episode #1.1",
            )
        )

        # 3. English-only movie for explicit PT-BR JIT test & library state semantics
        ms.add(
            IMDbCatalogShow(
                imdb_id="tt9200003",
                imdb_num=9200003,
                title_type="movie",
                primary_title="Silent Horizon",
                start_year=2025,
                genres="Thriller, Sci-Fi",
                genres_ptbr="Suspense, Ficção Científica",
                synopsis="An astronaut faces isolation in deep orbit.",
                rating_score=7.9,
                rating_votes=8500,
                poster_url="https://img.example.com/horizon.jpg",
            )
        )
        ms.commit()

    with Session(src_engine) as ss:
        ss.add(
            ExternalSourceRecord(
                source_key="eztv",
                display_name="EZTV",
                kind="torrent_api",
                media_types="tvSeries",
                enabled=False,
                status="ready",
            )
        )
        ss.commit()

    return ms_engine, src_engine


@pytest.fixture
def adr022_client(adr022_engines):
    ms_engine, src_engine = adr022_engines

    def _override_ms():
        with Session(ms_engine) as s:
            yield s
            s.commit()

    def _override_src():
        with Session(src_engine) as s:
            yield s
            s.commit()

    app.dependency_overrides[get_session] = _override_ms
    app.dependency_overrides[get_eztv_session] = _override_src
    with TestClient(app) as client:
        yield client
    app.dependency_overrides.clear()


def test_adr022_showrecord_safe_rebuild_and_fk_preservation():
    """Verify Create-Copy-Drop-Rename preserves FKs, deduplicates imdb_id, and sets in_library=1."""
    eng = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    with eng.begin() as conn:
        conn.execute(
            text(
                """
                CREATE TABLE showrecord (
                    id INTEGER NOT NULL PRIMARY KEY,
                    tmdb_id INTEGER NOT NULL,
                    tvmaze_id INTEGER,
                    imdb_id VARCHAR,
                    title VARCHAR NOT NULL,
                    original_title VARCHAR,
                    overview VARCHAR NOT NULL,
                    poster_url VARCHAR,
                    backdrop_url VARCHAR,
                    rating FLOAT NOT NULL,
                    genres VARCHAR NOT NULL,
                    first_air_date VARCHAR,
                    status VARCHAR,
                    user_status VARCHAR NOT NULL,
                    created_at DATETIME NOT NULL,
                    updated_at DATETIME NOT NULL
                )
                """
            )
        )
        conn.execute(
            text(
                """
                CREATE TABLE seasonrecord (
                    id INTEGER NOT NULL PRIMARY KEY,
                    show_id INTEGER NOT NULL REFERENCES showrecord(id),
                    season_number INTEGER NOT NULL,
                    name VARCHAR NOT NULL,
                    overview VARCHAR NOT NULL,
                    poster_url VARCHAR,
                    episode_count INTEGER NOT NULL
                )
                """
            )
        )
        conn.execute(
            text(
                "INSERT INTO showrecord VALUES "
                "(7, 100, NULL, 'tt0944947', 'Game of Thrones', NULL, 'ov', NULL, NULL, "
                "9.2, 'Drama', '2011', 'Ended', 'dropped', '2026-01-01 00:00:00', "
                "'2026-01-01 00:00:00')"
            )
        )
        conn.execute(
            text(
                "INSERT INTO showrecord VALUES "
                "(8, 101, NULL, 'tt0944947', 'GoT Duplicate', NULL, 'ov', NULL, NULL, "
                "9.2, 'Drama', '2011', 'Ended', 'on_hold', '2026-01-01 00:00:00', "
                "'2026-01-01 00:00:00')"
            )
        )
        conn.execute(text("INSERT INTO seasonrecord VALUES (1, 7, 1, 'Temporada 1', '', NULL, 10)"))

    init_db(eng)
    init_db(eng)

    with eng.connect() as conn:
        rows = conn.execute(
            text("SELECT id, imdb_id, user_status, is_favorite, in_library FROM showrecord")
        ).fetchall()
        assert rows == [(7, "tt0944947", "abandoned", 0, 1)]
        fk_season = conn.execute(text("SELECT show_id FROM seasonrecord WHERE id = 1")).scalar()
        assert fk_season == 7
        fk_check = conn.execute(text("PRAGMA foreign_key_check(seasonrecord)")).fetchall()
        assert fk_check == []


def test_adr022_orthogonal_in_library_vs_favorite_and_watched(adr022_client: TestClient):
    """Creating a record via Favorite/Watched sets in_library=False without polluting My List."""
    # Mark movie tt9200003 as Favorite + Completed WITHOUT adding to library
    res = adr022_client.post(
        "/api/library/works/tt9200003/state",
        json={"is_favorite": True, "user_status": "completed"},
    )
    assert res.status_code == 200
    st = res.json()
    assert st["imdb_id"] == "tt9200003"
    assert st["is_favorite"] is True
    assert st["in_library"] is False
    assert st["user_status"] == "completed"

    # Explicit library filter excludes it, favorites filter includes it
    in_lib = adr022_client.get("/api/library/shows?in_library_only=true").json()
    assert all(r["imdb_id"] != "tt9200003" for r in in_lib)

    favs = adr022_client.get("/api/library/shows?favorites_only=true").json()
    assert any(r["imdb_id"] == "tt9200003" for r in favs)

    # exclude_watched hides completed/abandoned items globally even when in_library=False
    unwatched_works = adr022_client.get("/api/explore/works?exclude_watched=true").json()["items"]
    assert all(w["imdb_id"] != "tt9200003" for w in unwatched_works)


def test_adr022_dossier_bilingual_and_season_pagination_over_300(adr022_client: TestClient):
    """Series with >300 episodes inline only Season 1 and load Season 2+ symmetrically on demand."""
    dos_res = adr022_client.get("/api/explore/works/tt9200001")
    assert dos_res.status_code == 200
    dos = dos_res.json()
    assert dos["synopsis_ptbr"] == "Sinopse em português de Longa Odisseia."
    assert dos["synopsis_en"] == "English overview of Long Odyssey."
    assert dos["release_date"] == "2024-03-15"
    assert dos["seasons_paginated"] is True
    assert len(dos["seasons_meta"]) == 2
    assert len(dos["seasons"]) == 1
    assert dos["seasons"][0]["season_number"] == 1
    assert len(dos["seasons"][0]["episodes"]) == 160

    # Fetch Season 2 on demand
    s2_res = adr022_client.get("/api/explore/works/tt9200001/seasons/2")
    assert s2_res.status_code == 200
    s2 = s2_res.json()["season"]
    assert s2["season_number"] == 2
    assert len(s2["episodes"]) == 160

    # Toggle S02E05 and mark all S01 watched atomically by imdb_id
    t_res = adr022_client.post("/api/watches/works/tt9200001/episodes/2/5/toggle")
    assert t_res.status_code == 200
    assert t_res.json()["is_watched"] is True

    w_res = adr022_client.post("/api/watches/works/tt9200001/seasons/1/watch-all")
    assert w_res.status_code == 200
    assert w_res.json()["user_state"]["watched_episodes_count"] == 161


@respx.mock
def test_adr022_deep_refresh_3layer_imdb_and_waf202_non_regression(
    adr022_client: TestClient, monkeypatch: pytest.MonkeyPatch
):
    """Verify 3-Layer IMDb __NEXT_DATA__ + TVMaze episodes + WAF 202 Replace-on-Success."""
    monkeypatch.delenv("TMDB_API_KEY", raising=False)
    monkeypatch.delenv("TMDB_READ_TOKEN", raising=False)

    next_data_en = {
        "props": {
            "pageProps": {
                "aboveTheFoldData": {
                    "titleText": {"text": "Sight Unseen"},
                    "plot": {
                        "plotText": {
                            "plainText": "A homicide detective teams up with an agoraphobic guide."
                        }
                    },
                    "primaryImage": {"url": "https://m.media-amazon.com/images/M/sight_hd.jpg"},
                    "releaseDate": {"year": 2024, "month": 1, "day": 22},
                    "ratingsSummary": {"aggregateRating": 6.8, "voteCount": 4200},
                    "runtime": {"seconds": 2640},
                    "certificate": {"rating": "TV-14"},
                    "genres": {"genres": [{"text": "Crime"}, {"text": "Mystery"}]},
                    "principalCredits": [
                        {
                            "category": {"text": "Creators"},
                            "credits": [{"name": {"nameText": {"text": "Karen Troubetzkoy"}}}],
                        },
                        {
                            "category": {"text": "Stars"},
                            "credits": [
                                {"name": {"nameText": {"text": "Dolly Lewis"}}},
                                {"name": {"nameText": {"text": "Agam Darshi"}}},
                            ],
                        },
                    ],
                    "primaryVideos": {"edges": [{"node": {"id": "vi12345678"}}]},
                }
            }
        }
    }
    next_data_pt = {
        "props": {
            "pageProps": {
                "aboveTheFoldData": {
                    "titleText": {"text": "Visão Oculta"},
                    "plot": {
                        "plotText": {
                            "plainText": (
                                "Uma detetive perde a visão e resolve crimes com ajuda remota."
                            )
                        }
                    },
                }
            }
        }
    }

    respx.get("https://v3.sg.media-imdb.com/suggestion/t/tt9200002.json").mock(
        return_value=httpx.Response(
            200,
            json={
                "d": [
                    {
                        "id": "tt9200002",
                        "i": {"imageUrl": "https://m.media-amazon.com/images/M/cdn.jpg"},
                        "s": "Dolly Lewis, Agam Darshi",
                    }
                ]
            },
        )
    )
    respx.get("https://www.imdb.com/title/tt9200002/").mock(
        return_value=httpx.Response(
            200,
            text=(
                '<html><script id="__NEXT_DATA__" type="application/json">'
                f"{json.dumps(next_data_en)}</script></html>"
            ),
        )
    )
    respx.get("https://www.imdb.com/pt/title/tt9200002/").mock(
        return_value=httpx.Response(
            200,
            text=(
                '<html><script id="__NEXT_DATA__" type="application/json">'
                f"{json.dumps(next_data_pt)}</script></html>"
            ),
        )
    )
    respx.get("https://api.tvmaze.com/lookup/shows").mock(
        return_value=httpx.Response(200, json={"id": 77701, "name": "Sight Unseen"})
    )
    respx.get("https://api.tvmaze.com/shows/77701/episodes").mock(
        return_value=httpx.Response(
            200,
            json=[
                {
                    "season": 1,
                    "number": 1,
                    "name": "Tess",
                    "airdate": "2024-01-22",
                    "summary": "<p>Tess hides her diagnosis during a major investigation.</p>",
                    "rating": {"average": 7.4},
                },
                {
                    "season": 1,
                    "number": 2,
                    "name": "Sunny",
                    "airdate": "2024-01-29",
                    "summary": "<p>Sunny guides Tess through a crime scene.</p>",
                    "rating": {"average": 7.6},
                },
            ],
        )
    )

    ref_res = adr022_client.post("/api/explore/works/tt9200002/deep-refresh")
    assert ref_res.status_code == 200
    body = ref_res.json()
    diff = body["diff"]
    dos = body["dossier"]

    assert diff["imdb_scrape_status"] == "ok_next_data"
    assert diff["episodes_updated"] == 2
    assert dos["title"] == "Visão Oculta"
    assert "Uma detetive perde a visão" in dos["synopsis_ptbr"]
    assert "A homicide detective" in dos["synopsis_en"]
    assert dos["release_date"] == "2024-01-22"
    assert dos["poster_url"] == "https://m.media-amazon.com/images/M/sight_hd.jpg"
    assert dos["trailer_url"] == "https://www.imdb.com/video/vi12345678/"
    assert "Crime & Investigação" in dos["genres"]
    assert dos["seasons"][0]["episodes"][0]["title"] == "Tess"
    assert len(dos["seasons"][0]["episodes"]) == 2

    # Simulate AWS WAF HTTP 202 challenge on force=true -> Replace-on-Success preserves valid data!
    respx.get("https://v3.sg.media-imdb.com/suggestion/t/tt9200002.json").mock(
        return_value=httpx.Response(503)
    )
    respx.get("https://v3-cinemeta.strem.io/meta/series/tt9200002.json").mock(
        return_value=httpx.Response(503)
    )
    respx.get("https://www.imdb.com/title/tt9200002/").mock(
        return_value=httpx.Response(202, text="")
    )
    respx.get("https://www.imdb.com/pt/title/tt9200002/").mock(
        return_value=httpx.Response(202, text="")
    )
    respx.get("https://query.wikidata.org/sparql").mock(
        return_value=httpx.Response(200, json={"results": {"bindings": []}})
    )

    waf_res = adr022_client.post("/api/explore/works/tt9200002/deep-refresh?force=true")
    assert waf_res.status_code == 200
    waf_body = waf_res.json()
    assert waf_body["diff"]["imdb_scrape_status"] == "waf_202_fallback"
    assert waf_body["dossier"]["poster_url"] == "https://m.media-amazon.com/images/M/sight_hd.jpg"
    assert "Uma detetive perde a visão" in waf_body["dossier"]["synopsis_ptbr"]


@respx.mock
def test_adr022_explicit_fetch_ptbr_jit(adr022_client: TestClient, monkeypatch: pytest.MonkeyPatch):
    """Explicit PT-BR JIT endpoint fetches and persists synopsis_ptbr on user request."""
    monkeypatch.delenv("TMDB_API_KEY", raising=False)
    monkeypatch.delenv("TMDB_READ_TOKEN", raising=False)

    pt_nd = {
        "props": {
            "pageProps": {
                "aboveTheFoldData": {
                    "titleText": {"text": "Horizonte Silencioso"},
                    "plot": {
                        "plotText": {
                            "plainText": (
                                "Um astronauta enfrenta isolamento extremo em órbita profunda."
                            )
                        }
                    },
                }
            }
        }
    }
    respx.get("https://v3.sg.media-imdb.com/suggestion/t/tt9200003.json").mock(
        return_value=httpx.Response(200, json={"d": []})
    )
    respx.get("https://v3-cinemeta.strem.io/meta/movie/tt9200003.json").mock(
        return_value=httpx.Response(404)
    )
    respx.get("https://www.imdb.com/title/tt9200003/").mock(
        return_value=httpx.Response(200, text="<html></html>")
    )
    respx.get("https://www.imdb.com/pt/title/tt9200003/").mock(
        return_value=httpx.Response(
            200,
            text=(
                '<html><script id="__NEXT_DATA__" type="application/json">'
                f"{json.dumps(pt_nd)}</script></html>"
            ),
        )
    )
    respx.get("https://query.wikidata.org/sparql").mock(
        return_value=httpx.Response(200, json={"results": {"bindings": []}})
    )

    r = adr022_client.post("/api/explore/works/tt9200003/fetch-ptbr")
    assert r.status_code == 200
    data = r.json()
    assert data["found"] is True
    assert "isolamento extremo" in data["synopsis_ptbr"]


@respx.mock
def test_adr022_states_of_mind_waf202_cinemeta_tmdb_search_and_ptbr_fallback(
    adr022_engines, adr022_client: TestClient, monkeypatch: pytest.MonkeyPatch
):
    """Reproduce tt23745590 (States of Mind, 2024): WAF 202 + unlinked TMDB + Cinemeta + PT-BR."""
    ms_engine, _ = adr022_engines
    with Session(ms_engine) as ms:
        ms.add(
            IMDbCatalogShow(
                imdb_id="tt23745590",
                imdb_num=23745590,
                title_type="movie",
                primary_title="States of Mind",
                original_title="States of Mind",
                start_year=2024,
                runtime_minutes=120,
                genres="Comedy,Horror,Sci-Fi",
                genres_ptbr="Comédia, Terror, Ficção Científica",
                rating_score=9.3,
                rating_votes=147,
                cast_members="Nick Byrne, Shalane Connors",
            )
        )
        ms.commit()

    monkeypatch.setenv("TMDB_API_KEY", "test_key_123")
    monkeypatch.delenv("TMDB_READ_TOKEN", raising=False)

    # 1. TMDB /find returns empty because TMDB entry 1355324 lacks external_ids.imdb_id
    respx.get("https://api.themoviedb.org/3/find/tt23745590").mock(
        return_value=httpx.Response(200, json={"movie_results": [], "tv_results": []})
    )
    # 2. TMDB /search/movie finds 1355324 by title + year
    respx.get("https://api.themoviedb.org/3/search/movie").mock(
        return_value=httpx.Response(
            200,
            json={
                "results": [
                    {
                        "id": 1355324,
                        "title": "States of Mind",
                        "original_title": "States of Mind",
                        "release_date": "2024-10-05",
                        "overview": "",
                        "backdrop_path": "/states_bg.jpg",
                    }
                ]
            },
        )
    )
    respx.get("https://api.themoviedb.org/3/movie/1355324").mock(
        side_effect=[
            httpx.Response(
                200,
                json={
                    "id": 1355324,
                    "title": "States of Mind",
                    "release_date": "2024-10-05",
                    "overview": "",
                    "external_ids": {"imdb_id": None},
                    "credits": {
                        "crew": [{"job": "Director", "name": "Ché Baker"}],
                        "cast": [
                            {"name": "Kiran Shah", "character": "Prof. Manchester"},
                            {"name": "Shalane Connors", "character": "Ali"},
                        ],
                    },
                    "videos": {"results": []},
                },
            ),
            httpx.Response(
                200,
                json={
                    "id": 1355324,
                    "overview": (
                        "Students Ali and Vanessa arrive at the mansion on the hill for a "
                        "weekend of psychic competition."
                    ),
                    "videos": {"results": []},
                },
            ),
        ]
    )

    # 3. Direct www.imdb.com returns AWS WAF HTTP 202 challenge
    respx.get("https://www.imdb.com/title/tt23745590/").mock(
        return_value=httpx.Response(202, text="")
    )
    respx.get("https://www.imdb.com/pt/title/tt23745590/").mock(
        return_value=httpx.Response(202, text="")
    )
    respx.get("https://v3.sg.media-imdb.com/suggestion/t/tt23745590.json").mock(
        return_value=httpx.Response(
            200,
            json={
                "d": [
                    {
                        "id": "tt23745590",
                        "i": {"imageUrl": "https://m.media-amazon.com/images/M/states.jpg"},
                        "s": "Nick Byrne, Shalane Connors",
                        "y": 2024,
                    }
                ]
            },
        )
    )
    # 4. Cinemeta open IMDb JSON mirror returns authoritative IMDb plot, director & country
    respx.get("https://v3-cinemeta.strem.io/meta/movie/tt23745590.json").mock(
        return_value=httpx.Response(
            200,
            json={
                "meta": {
                    "id": "tt23745590",
                    "name": "States of Mind",
                    "description": (
                        "At a meditation retreat in a haunted house, people gather for what "
                        "they believe is a competition, but discover darker purposes."
                    ),
                    "director": ["Ché Baker"],
                    "country": "Australia",
                    "language": "English",
                }
            },
        )
    )
    respx.get("https://query.wikidata.org/sparql").mock(
        return_value=httpx.Response(200, json={"results": {"bindings": []}})
    )
    # 5. EN -> PT-BR synopsis localization fallback
    respx.get("https://translate.googleapis.com/translate_a/single").mock(
        return_value=httpx.Response(
            200,
            json=[
                [
                    [
                        "As estudantes Ali e Vanessa chegam à mansão na colina para um fim de "
                        "semana de competição psíquica.",
                        "Students Ali and Vanessa...",
                    ]
                ]
            ],
        )
    )

    ref = adr022_client.post("/api/explore/works/tt23745590/deep-refresh")
    assert ref.status_code == 200
    dos = ref.json()["dossier"]
    assert dos["tmdb_id"] == 1355324
    assert dos["release_date"] == "2024-10-05"
    assert "mansão na colina" in (dos["synopsis_ptbr"] or "")
    assert "psychic competition" in (dos["synopsis_en"] or "")
    assert dos["countries_list"] == ["Australia"]
    assert dos["languages_list"] == ["English"]



def test_adr022_frontend_extended_modal_and_patch_store_contracts():
    """Verify ExtendedTitleModal, TitlePatchContext, 3-dot menu and removal of ShowDetailModal."""
    root = Path(__file__).resolve().parents[2]
    assert not (root / "src/frontend/src/components/ShowDetailModal.tsx").exists()

    modal = (root / "src/frontend/src/components/ExtendedTitleModal.tsx").read_text("utf-8")
    assert "Onde Assistir (Streams Oficiais)" in modal
    assert "Fontes de Mídia Indexadas" in modal
    assert "fetchPtbrSynopsis" in modal
    assert "youtube-nocookie.com/embed/" in modal

    patch_ctx = (root / "src/frontend/src/context/TitlePatchContext.tsx").read_text("utf-8")
    assert "selectiveMergePatch" in patch_ctx
    assert "inflightRefreshRef" in patch_ctx

    torrent_modal = (root / "src/frontend/src/components/TorrentModal.tsx").read_text("utf-8")
    assert "z-[60]" in torrent_modal
    assert "initialSeason" in torrent_modal

