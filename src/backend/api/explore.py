"""FastAPI router for the Layer 1 Audiovisual Discovery Core (ADR-008)."""

from __future__ import annotations

from typing import Any, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlmodel import Session

from src.backend.core.cache import catalog_cache, discovery_cache
from src.backend.core.database import get_eztv_session, get_session
from src.backend.repositories.discovery_engine import DiscoveryEngineRepository
from src.backend.repositories.preferences import (
    ExplorePreferencesRepository,
    UserExplorePreferences,
)
from src.backend.services.discovery_feed import DiscoveryFeedService, RouletteScope
from src.backend.services.federated_catalog import FederatedCatalogService
from src.backend.services.hydration_orchestrator import (
    HydrationPipelineStatus,
    hydration_orchestrator,
)
from src.backend.services.imdb_deep_scraper import IMDbDeepScraperService
from src.backend.services.imdb_sync_service import IMDbSyncJobStatus, imdb_sync_service

router = APIRouter(prefix="/explore", tags=["Audiovisual Discovery Engine"])


def _ensure_seeded(session: Session) -> None:
    """Ensure the federated catalog is seeded in the active session."""
    FederatedCatalogService().ensure_federated_catalog_seeded(session)


@router.get("/works")
def explore_works(
    q: Optional[str] = Query(
        None, description="Busca textual em títulos, sinopses, franquias e elenco"
    ),
    work_types: Optional[str] = Query(
        None,
        description="Tipos separados por vírgula: movie,tv_show,mini_series,documentary,animation",
    ),
    genres_any: Optional[str] = Query(None, description="Gêneros com operador OR"),
    genres_all: Optional[str] = Query(None, description="Gêneros com operador AND"),
    genres_not: Optional[str] = Query(None, description="Gêneros excluídos com operador NOT"),
    year_from: Optional[int] = Query(None, description="Ano inicial de lançamento"),
    year_to: Optional[int] = Query(None, description="Ano final de lançamento"),
    min_rating: Optional[float] = Query(None, ge=0.0, le=10.0, description="Nota canônica mínima"),
    max_rating: Optional[float] = Query(None, ge=0.0, le=10.0, description="Nota canônica máxima"),
    min_runtime: Optional[int] = Query(None, ge=0, description="Duração mínima em minutos"),
    max_runtime: Optional[int] = Query(None, ge=0, description="Duração máxima em minutos"),
    status: Optional[str] = Query(None, description="Status de produção ou exibição"),
    streaming_providers: Optional[str] = Query(
        None,
        description="Plataformas de streaming (Netflix, Prime Video, Max, Apple TV+, MUBI)",
    ),
    territory: Optional[str] = Query(None, description="Território de disponibilidade (BR, US)"),
    country: Optional[str] = Query(None, description="País de origem (US, GB, KR, DE, BR)"),
    language: Optional[str] = Query(None, description="Idioma original (en, ko, de, pt)"),
    person_query: Optional[str] = Query(
        None, description="Nome de ator, diretor, roteirista ou criador"
    ),
    role_type: Optional[str] = Query(
        None, description="Papel da pessoa: director, actor, writer, creator"
    ),
    min_seasons: Optional[int] = Query(None, ge=0, description="Quantidade mínima de temporadas"),
    exclude_watched: bool = Query(
        False, description="Ocultar obras já assistidas ou em acompanhamento"
    ),
    only_with_p2p: bool = Query(False, description="Restringir a obras com seeds P2P ativos"),
    data_sources: Optional[str] = Query(
        None,
        description=(
            "Fontes de dados: eztv,p2p_active,imdb,tmdb,tvmaze,ptbr,"
            "youtube_trailer,personal_library"
        ),
    ),
    sort_by: str = Query(
        "rating", description="Ordenação: rating, popularity, year_desc, year_asc, runtime, title"
    ),
    page: int = Query(1, ge=1),
    page_size: int = Query(24, ge=1, le=100),
    session: Session = Depends(get_session),
    eztv_session: Session = Depends(get_eztv_session),
) -> dict[str, Any]:
    """Query the unified audiovisual catalog with boolean/relational filters and dynamic facets."""
    _ensure_seeded(session)
    return DiscoveryEngineRepository.query_works(
        session=session,
        eztv_session=eztv_session,
        q=q,
        work_types=work_types,
        genres_any=genres_any,
        genres_all=genres_all,
        genres_not=genres_not,
        year_from=year_from,
        year_to=year_to,
        min_rating=min_rating,
        max_rating=max_rating,
        min_runtime=min_runtime,
        max_runtime=max_runtime,
        status=status,
        streaming_providers=streaming_providers,
        territory=territory,
        country=country,
        language=language,
        person_query=person_query,
        role_type=role_type,
        min_seasons=min_seasons,
        exclude_watched=exclude_watched,
        only_with_p2p=only_with_p2p,
        data_sources=data_sources,
        sort_by=sort_by,
        page=page,
        page_size=page_size,
    )


@router.get("/works/{work_id}")
def get_work_dossier(
    work_id: str,
    session: Session = Depends(get_session),
    eztv_session: Session = Depends(get_eztv_session),
) -> dict[str, Any]:
    """Retrieve complete canonical dossier for an audiovisual work (numeric ID or ttXXXXXXX)."""
    _ensure_seeded(session)
    parsed_id: int | str = int(work_id) if work_id.isdigit() else work_id
    dossier = DiscoveryEngineRepository.get_work_dossier(
        session, parsed_id, eztv_session=eztv_session
    )
    if not dossier:
        raise HTTPException(status_code=404, detail=f"Obra canônica #{work_id} não encontrada.")
    return dossier


@router.get("/works/{work_id}/seasons/{season_num}")
async def get_work_season_episodes(
    work_id: str,
    season_num: int,
    hydrate: bool = Query(
        False, description="Hidratar episódios sob demanda se temporada estiver oca"
    ),
    session: Session = Depends(get_session),
    eztv_session: Session = Depends(get_eztv_session),
) -> dict[str, Any]:
    """Retrieve episodes for a specific season on-demand (supports >300 episode series, DEC-002)."""
    _ensure_seeded(session)
    parsed_id: int | str = int(work_id) if work_id.isdigit() else work_id
    result = DiscoveryEngineRepository.get_work_season_episodes(
        session, parsed_id, season_num, eztv_session=eztv_session
    )
    if not result:
        raise HTTPException(status_code=404, detail=f"Obra #{work_id} não encontrada.")

    if hydrate:
        from src.backend.core.domain_concurrency import create_shared_http_client
        from src.backend.models.catalog_domain import IMDbCatalogShow

        imdb_id = result["imdb_id"]
        row = session.get(IMDbCatalogShow, imdb_id)
        tmdb_tv_id = row.tmdb_id if row else None
        session.rollback()
        client = create_shared_http_client(timeout=6.0)
        try:
            eps_payload, _ = await IMDbDeepScraperService.fetch_series_episodes(
                client,
                imdb_id,
                tmdb_tv_id=tmdb_tv_id,
                target_seasons=[season_num],
                max_fallback_seasons=1,
            )
            if eps_payload:
                IMDbDeepScraperService.upsert_hydrated_episodes(
                    session, imdb_id, eps_payload, force=False
                )
                session.commit()
                result = (
                    DiscoveryEngineRepository.get_work_season_episodes(
                        session, imdb_id, season_num, eztv_session=eztv_session
                    )
                    or result
                )
        finally:
            await client.aclose()

    return result


@router.post("/works/{work_id}/deep-refresh")
async def deep_refresh_work(
    work_id: str,
    force: bool = Query(
        False,
        description="Forçar substituição de campos completos válidos (Replace-on-Success mantido)",
    ),
    session: Session = Depends(get_session),
    eztv_session: Session = Depends(get_eztv_session),
) -> dict[str, Any]:
    """Execute Trifásico Deep Refresh (Metadata + 3-Layer IMDb Scrape + Episodes + P2P Sources)."""
    _ensure_seeded(session)
    try:
        return await IMDbDeepScraperService.execute_deep_refresh(
            session=session,
            eztv_session=eztv_session,
            work_identifier=work_id,
            force=force,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/works/{work_id}/fetch-ptbr")
async def fetch_work_ptbr_synopsis(
    work_id: str,
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    """Explicit user-triggered JIT lookup for PT-BR synopsis (DEC-006)."""
    _ensure_seeded(session)
    return await IMDbDeepScraperService.fetch_ptbr_synopsis_jit(session, work_id)


@router.get("/people")
def list_people(
    q: Optional[str] = Query(None, description="Filtrar por nome da pessoa"),
    department: Optional[str] = Query(None, description="Departamento: Directing, Acting, Writing"),
    session: Session = Depends(get_session),
) -> list[dict[str, Any]]:
    """List directors, creators, writers, and actors indexed in the discovery engine."""
    _ensure_seeded(session)
    return DiscoveryEngineRepository.list_people(session, q=q, department=department)


@router.get("/people/collaborations")
def find_collaborations(
    person_a: str = Query(..., min_length=2, description="Primeira pessoa (ex: Denis Villeneuve)"),
    person_b: str = Query(..., min_length=2, description="Segunda pessoa (ex: Rebecca Ferguson)"),
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    """Find all works in which two professionals collaborated."""
    _ensure_seeded(session)
    return DiscoveryEngineRepository.find_shared_collaborations(session, person_a, person_b)


@router.get("/people/{person_id}")
def get_person_dossier(
    person_id: int,
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    """Retrieve complete filmography and frequent collaborators for a person."""
    _ensure_seeded(session)
    dossier = DiscoveryEngineRepository.get_person_dossier(session, person_id)
    if not dossier:
        raise HTTPException(status_code=404, detail=f"Pessoa #{person_id} não encontrada.")
    return dossier


@router.get("/calendar")
def get_release_calendar(
    work_type: Optional[str] = Query(None, description="Filtrar por tipo de obra"),
    event_type: Optional[str] = Query(None, description="Filtrar por tipo de evento"),
    confidence_level: Optional[str] = Query(
        None, description="Filtrar por nível de confiança: confirmed, estimated, announced"
    ),
    platform: Optional[str] = Query(None, description="Filtrar por plataforma ou cinema"),
    session: Session = Depends(get_session),
) -> list[dict[str, Any]]:
    """Retrieve unified audiovisual release and premiere calendar."""
    _ensure_seeded(session)
    return DiscoveryEngineRepository.get_calendar_events(
        session=session,
        work_type=work_type,
        event_type=event_type,
        confidence_level=confidence_level,
        platform=platform,
    )


@router.get("/rankings")
def get_discovery_rankings(
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    """Retrieve multi-perspective rankings and highlights."""
    _ensure_seeded(session)
    return DiscoveryEngineRepository.get_rankings_perspectives(session)


@router.post("/federate")
async def federate_catalog(
    q: Optional[str] = Query(None, description="Termo opcional para ingestão federada externa"),
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    """Synchronize local ecosystem into canonical catalog and ingest external connectors."""
    service = FederatedCatalogService()
    seed_stats = service.ensure_federated_catalog_seeded(session, force=True)
    live_ingested = 0
    if q:
        live_ingested = await service.federate_live_query(session, q)
    discovery_cache.invalidate()
    return {
        "status": "federated",
        "seed_telemetry": seed_stats,
        "live_ingested": live_ingested,
    }


@router.get("/mainstream-stats")
def get_mainstream_stats(
    session: Session = Depends(get_session),
) -> dict[str, int]:
    """Retrieve statistics for the canonical database (data/mainstream.db)."""
    return FederatedCatalogService().get_mainstream_stats(session)


@router.post("/update-mainstream")
async def update_mainstream_database(
    mode: str = Query("delta", description="Modo de atualização: delta, hydrate ou badges"),
    limit: int = Query(25, ge=1, le=200, description="Lote de títulos para hidratação"),
    session: Session = Depends(get_session),
    eztv_session: Session = Depends(get_eztv_session),
) -> dict[str, Any]:
    """Update canonical database (data/mainstream.db): cross-ref EZTV badges & hydrate metadata."""
    service = FederatedCatalogService()
    result = await service.update_mainstream_catalog(
        session=session,
        eztv_session=eztv_session,
        mode=mode,
        limit=limit,
    )
    discovery_cache.invalidate()
    catalog_cache.invalidate()
    return result


@router.get("/preferences", response_model=UserExplorePreferences)
def get_explore_preferences(
    session: Session = Depends(get_session),
) -> UserExplorePreferences:
    """Retrieve persisted UI/interaction preferences from data/mainstream.db sync_state."""
    return ExplorePreferencesRepository.get_preferences(session)


@router.put("/preferences", response_model=UserExplorePreferences)
def update_explore_preferences(
    prefs: UserExplorePreferences,
    session: Session = Depends(get_session),
) -> UserExplorePreferences:
    """Validate and persist UI/interaction preferences into data/mainstream.db sync_state."""
    return ExplorePreferencesRepository.save_preferences(session, prefs)


@router.get("/feed")
def get_discovery_feed(
    session_seed: str = Query("default", description="Semente rotativa de sessão"),
    roulette_scope: RouletteScope = Query(
        "all", description="Escopo: all, movie, tv_show, with_media"
    ),
    roulette_spin: int = Query(0, ge=0, description="Contador de giros da roleta"),
    session: Session = Depends(get_session),
    eztv_session: Session = Depends(get_eztv_session),
) -> dict[str, Any]:
    """Read-only organic showcase feed (Hero Pool, Roulette, 10x100 Unique Smart Lists)."""
    return DiscoveryFeedService.get_feed(
        session,
        eztv_session,
        session_seed=session_seed,
        roulette_scope=roulette_scope,
        roulette_spin=roulette_spin,
    )


class ImpressionsPayload(BaseModel):
    """Payload for recording exposed titles into discovery_impressions_v1."""

    imdb_ids: list[str]
    surface: str = "hero"


@router.post("/impressions")
def record_discovery_impressions(
    payload: ImpressionsPayload,
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    """Persist exposed titles into sync_state ring-buffer (decoupled from GET /feed)."""
    prefs = ExplorePreferencesRepository.get_preferences(session)
    return DiscoveryFeedService.record_impressions(
        session,
        payload.imdb_ids,
        surface=payload.surface,
        ttl_hours=prefs.impression_ttl_hours,
    )


@router.get("/hydration/status", response_model=HydrationPipelineStatus)
def get_hydration_status(
    session: Session = Depends(get_session),
    sources_session: Session = Depends(get_eztv_session),
) -> HydrationPipelineStatus:
    """Return real-time 3-pillar maturity, cursor checkpoints and 6-tier provenance."""
    return hydration_orchestrator.get_status(session, sources_session)


@router.post("/hydration/start", response_model=HydrationPipelineStatus)
async def start_hydration_pipeline(
    scope: Literal["all", "sources", "metadata"] = Query(
        "all", description="Escopo do motor unificado: all, sources ou metadata"
    ),
    run_mode: Literal["novidades", "varredura"] = Query(
        "novidades", description="Modo finito: novidades (rápido) ou varredura (profunda)"
    ),
    target_provider: Optional[str] = Query(
        None, description="Foco opcional: tmdb, tvmaze, yify, tgx, nyaasi, bitsearch, glodls"
    ),
    metadata_mode: Literal["pending", "missing_synopsis_ptbr"] = Query(
        "pending", description="Modo da fila de metadados: pending ou missing_synopsis_ptbr"
    ),
    session: Session = Depends(get_session),
    sources_session: Session = Depends(get_eztv_session),
) -> HydrationPipelineStatus:
    """Start or resume the cooperative background 3-pillar hydration pipeline."""
    return hydration_orchestrator.start(
        session,
        sources_session,
        scope=scope,
        run_mode=run_mode,
        target_provider=target_provider,
        metadata_mode=metadata_mode,
    )


class HydrationConfigUpdate(BaseModel):
    """Configuração de varredura e novidades da hidratação (ADR-020)."""

    sweep_min_votes: Optional[int] = None
    sweep_enabled_sources: Optional[list[str]] = None
    recent_pages_per_source: Optional[int] = None


@router.post("/hydration/config", response_model=HydrationPipelineStatus)
def update_hydration_config(
    payload: HydrationConfigUpdate,
    session: Session = Depends(get_session),
    sources_session: Session = Depends(get_eztv_session),
) -> HydrationPipelineStatus:
    """Persist sweep threshold, eligible sweep sources, and recent pages count."""
    try:
        return hydration_orchestrator.update_config(
            session,
            sources_session,
            sweep_min_votes=payload.sweep_min_votes,
            sweep_enabled_sources=payload.sweep_enabled_sources,
            recent_pages_per_source=payload.recent_pages_per_source,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/hydration/pause", response_model=HydrationPipelineStatus)
async def pause_hydration_pipeline(
    session: Session = Depends(get_session),
    sources_session: Session = Depends(get_eztv_session),
) -> HydrationPipelineStatus:
    """Pause background hydration cleanly while keeping resumable checkpoints intact."""
    return await hydration_orchestrator.pause(session, sources_session)


@router.post("/hydration/step")
async def step_hydration_pipeline(
    scope: Literal["all", "sources", "metadata"] = Query("all"),
    target_provider: Optional[str] = Query(None),
    metadata_mode: Literal["pending", "missing_synopsis_ptbr"] = Query("pending"),
    yts_pages: int = Query(6, ge=1, le=20),
    sidecar_pages: int = Query(2, ge=1, le=5),
    sweep_batch: int = Query(12, ge=1, le=25),
    meta_batch: int = Query(80, ge=1, le=250),
    session: Session = Depends(get_session),
    sources_session: Session = Depends(get_eztv_session),
) -> dict[str, Any]:
    """Execute one bounded, checkpointed step across the 3 hydration pillars."""
    return await hydration_orchestrator.run_single_step(
        session,
        sources_session,
        scope=scope,
        target_provider=target_provider,
        metadata_mode=metadata_mode,
        yts_pages=yts_pages,
        sidecar_pages=sidecar_pages,
        sweep_batch=sweep_batch,
        meta_batch=meta_batch,
    )


@router.post("/hydration/reset-cursor", response_model=HydrationPipelineStatus)
def reset_hydration_cursor(
    target: str = Query(
        "all",
        description="Alvo do reset: all, yify, tgx, nyaasi, bitsearch, glodls",
    ),
    session: Session = Depends(get_session),
    sources_session: Session = Depends(get_eztv_session),
) -> HydrationPipelineStatus:
    """Reset persisted checkpoints back to BOOTSTRAP page 1 / offset 0."""
    return hydration_orchestrator.reset_cursor(session, sources_session, target=target)


@router.post("/hydration/sources/{source_key}/skip-recent", response_model=HydrationPipelineStatus)
def skip_recent_source_pagination(
    source_key: str,
    session: Session = Depends(get_session),
    sources_session: Session = Depends(get_eztv_session),
) -> HydrationPipelineStatus:
    """Manually advance a Sidecar source from recent pages directly into catalog sweep."""
    return hydration_orchestrator.skip_recent(session, sources_session, source_key=source_key)


@router.get("/imdb/status", response_model=IMDbSyncJobStatus)
def get_imdb_canonical_sync_status(
    session: Session = Depends(get_session),
) -> IMDbSyncJobStatus:
    """Return status of IMDb canonical TSV sync and FTS5 rebuild."""
    return imdb_sync_service.get_status(session)


@router.post("/imdb/sync", response_model=IMDbSyncJobStatus)
async def trigger_imdb_canonical_sync(
    include_episodes: bool = Query(
        False, description="Incluir atualização de episódios (~4,5M linhas)"
    ),
    session: Session = Depends(get_session),
) -> IMDbSyncJobStatus:
    """Trigger cooperative asynchronous IMDb TSV dataset sync."""
    return await imdb_sync_service.start_sync(session, include_episodes=include_episodes)


@router.post("/imdb/reindex-fts", response_model=IMDbSyncJobStatus)
async def trigger_imdb_fts_reindex(
    session: Session = Depends(get_session),
) -> IMDbSyncJobStatus:
    """Trigger cooperative asynchronous FTS5 index rebuild on shows_fts."""
    return await imdb_sync_service.start_reindex_fts(session)
