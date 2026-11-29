"""API endpoints for managing personal media library and title state (ADR-022)."""

from __future__ import annotations

from typing import Any, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlmodel import Session

from src.backend.core.cache import discovery_cache
from src.backend.core.database import get_session
from src.backend.models.db import ShowRecord
from src.backend.models.unified import UnifiedShow
from src.backend.repositories.library import LibraryRepository

router = APIRouter(prefix="/library", tags=["Personal Library"])

CanonicalStatusLiteral = Literal[
    "unwatched",
    "plan_to_watch",
    "watching",
    "completed",
    "paused",
    "abandoned",
    "dropped",
    "on_hold",
]


class ImportShowRequest(BaseModel):
    show: UnifiedShow
    user_status: str = "plan_to_watch"
    in_library: bool = True
    is_favorite: Optional[bool] = None


class UpdateStatusRequest(BaseModel):
    user_status: str


class UpdateWorkStatePayload(BaseModel):
    in_library: Optional[bool] = None
    is_favorite: Optional[bool] = None
    user_status: Optional[CanonicalStatusLiteral] = None
    mark_all_episodes: Optional[bool] = None
    title: Optional[str] = None


@router.get("/shows", response_model=list[ShowRecord])
def list_library_shows(
    status: Optional[str] = Query(None, description="Filter by user status"),
    in_library_only: Optional[bool] = Query(None, description="Filter explicit library items"),
    favorites_only: Optional[bool] = Query(None, description="Filter favorited items"),
    session: Session = Depends(get_session),
) -> list[ShowRecord]:
    """List works saved or tracked in the personal library."""
    repo = LibraryRepository(session)
    return repo.list_shows(
        user_status=status,
        in_library_only=in_library_only,
        favorites_only=favorites_only,
    )


@router.get("/states")
def list_library_states(
    session: Session = Depends(get_session),
) -> dict[str, dict[str, Any]]:
    """Return map of imdb_id -> UserTitleState for client TitlePatchContext hydration."""
    repo = LibraryRepository(session)
    return repo.list_all_states_by_imdb()


@router.post("/works/{imdb_id}/state")
def update_work_state(
    imdb_id: str,
    payload: UpdateWorkStatePayload,
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    """Atomically mutate in_library, is_favorite, user_status and batch episode watches."""
    repo = LibraryRepository(session)
    try:
        state = repo.update_work_state_by_imdb(
            imdb_id,
            in_library=payload.in_library,
            is_favorite=payload.is_favorite,
            user_status=payload.user_status,
            mark_all_episodes=payload.mark_all_episodes,
            fallback_title=payload.title,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    discovery_cache.invalidate()
    return state


@router.post("/shows", response_model=ShowRecord)
def add_show_to_library(
    payload: ImportShowRequest,
    session: Session = Depends(get_session),
) -> ShowRecord:
    """Save a discovered show and its seasons/episodes into the personal database."""
    repo = LibraryRepository(session)
    res = repo.upsert_from_unified(
        payload.show,
        user_status=payload.user_status,
        in_library=payload.in_library,
        is_favorite=payload.is_favorite,
    )
    discovery_cache.invalidate()
    return res


@router.get("/shows/{show_id}", response_model=ShowRecord)
def get_library_show(
    show_id: int,
    session: Session = Depends(get_session),
) -> ShowRecord:
    """Retrieve show details from personal library."""
    repo = LibraryRepository(session)
    show = repo.get_show_by_id(show_id)
    if not show:
        raise HTTPException(status_code=404, detail="Show not found in library.")
    return show


@router.patch("/shows/{show_id}/status", response_model=ShowRecord)
def update_show_status(
    show_id: int,
    payload: UpdateStatusRequest,
    session: Session = Depends(get_session),
) -> ShowRecord:
    """Update viewing status (plan_to_watch, watching, completed, paused, abandoned)."""
    repo = LibraryRepository(session)
    show = repo.update_show_status(show_id, payload.user_status)
    if not show:
        raise HTTPException(status_code=404, detail="Show not found in library.")
    discovery_cache.invalidate()
    return show


@router.delete("/shows/{show_id}")
def delete_show(
    show_id: int,
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    """Remove a show and all associated records from personal library."""
    repo = LibraryRepository(session)
    success = repo.delete_show(show_id)
    if not success:
        raise HTTPException(status_code=404, detail="Show not found in library.")
    discovery_cache.invalidate()
    return {"message": "Show deleted successfully", "show_id": show_id}
