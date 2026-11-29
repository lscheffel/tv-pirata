"""API endpoints for tracking watched episodes and calculation of progress (ADR-022)."""

from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlmodel import Session

from src.backend.core.cache import discovery_cache
from src.backend.core.database import get_session
from src.backend.models.db import EpisodeWatchRecord
from src.backend.repositories.library import LibraryRepository

router = APIRouter(prefix="/watches", tags=["Watch History"])


class ToggleWatchRequest(BaseModel):
    is_watched: Optional[bool] = None


class WatchSeasonRequest(BaseModel):
    is_watched: bool = True


@router.post("/episodes/{episode_id}/toggle", response_model=EpisodeWatchRecord)
def toggle_episode(
    episode_id: int,
    payload: Optional[ToggleWatchRequest] = None,
    session: Session = Depends(get_session),
) -> EpisodeWatchRecord:
    """Toggle or explicitly set an episode's watched status by relational ID."""
    repo = LibraryRepository(session)
    force_state = payload.is_watched if payload else None
    return repo.toggle_episode_watch(episode_id, force_state=force_state)


@router.post("/works/{imdb_id}/episodes/{season_num}/{episode_num}/toggle")
def toggle_episode_by_imdb(
    imdb_id: str,
    season_num: int,
    episode_num: int,
    payload: Optional[ToggleWatchRequest] = None,
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    """Atomically toggle an episode by (imdb_id, season, episode) with batch materialization."""
    repo = LibraryRepository(session)
    force_state = payload.is_watched if payload else None
    try:
        res = repo.toggle_episode_by_imdb(
            imdb_id,
            season_num=season_num,
            episode_num=episode_num,
            force_state=force_state,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    discovery_cache.invalidate()
    return res


@router.post("/works/{imdb_id}/seasons/{season_num}/watch-all")
def watch_season_by_imdb(
    imdb_id: str,
    season_num: int,
    payload: Optional[WatchSeasonRequest] = None,
    watched: Optional[bool] = Query(None),
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    """Atomically mark an entire season watched/unwatched by (imdb_id, season)."""
    repo = LibraryRepository(session)
    is_watched = watched if watched is not None else (payload.is_watched if payload else True)
    try:
        res = repo.watch_season_by_imdb(imdb_id, season_num=season_num, is_watched=is_watched)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    discovery_cache.invalidate()
    return res


@router.post("/seasons/{season_id}/watch-all")
def watch_entire_season(
    season_id: int,
    payload: Optional[WatchSeasonRequest] = None,
    watched: Optional[bool] = Query(None),
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    """Mark all episodes in a season as watched or unwatched by relational season_id."""
    repo = LibraryRepository(session)
    is_watched = watched if watched is not None else (payload.is_watched if payload else True)
    count = repo.watch_all_in_season(season_id, is_watched=is_watched)
    return {
        "season_id": season_id,
        "is_watched": is_watched,
        "updated_episodes": count,
    }


@router.get("/shows/{show_id}/progress")
def get_progress(
    show_id: int,
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    """Calculate aggregated progress percentage and watched counts for a show."""
    repo = LibraryRepository(session)
    return repo.get_show_progress(show_id)
