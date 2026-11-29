"""Library and Watchlist repository managing transactional database operations (ADR-022)."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy import func
from sqlmodel import Session, col, select

from src.backend.models.catalog_domain import IMDbCatalogShow, IMDbEpisodeCatalog, MediaWork
from src.backend.models.db import (
    CollectionRecord,
    EpisodeRecord,
    EpisodeWatchRecord,
    LocalMediaRecord,
    SeasonRecord,
    ShowRecord,
    TagRecord,
)
from src.backend.models.unified import UnifiedSeason, UnifiedShow
from src.backend.services.entity_resolution import EntityResolutionService

STATUS_ALIASES: dict[str, str] = {
    "dropped": "abandoned",
    "on_hold": "paused",
}
VALID_USER_STATUSES = {
    "unwatched",
    "plan_to_watch",
    "watching",
    "completed",
    "paused",
    "abandoned",
}


def utc_now() -> datetime:
    """Return timezone-aware current UTC datetime."""
    return datetime.now(timezone.utc)


def normalize_user_status(raw: Optional[str], default: str = "plan_to_watch") -> str:
    """Normalize legacy status aliases into canonical ADR-022 status tokens."""
    if not raw:
        return default
    cleaned = raw.strip().lower()
    mapped = STATUS_ALIASES.get(cleaned, cleaned)
    return mapped if mapped in VALID_USER_STATUSES else default


class LibraryRepository:
    """Manages transactional persistence for shows, watches, media and collections."""

    def __init__(self, session: Session) -> None:
        self.session = session

    def get_show_by_imdb_id(self, imdb_id: Optional[str]) -> Optional[ShowRecord]:
        """Fetch ShowRecord by normalized IMDb ID."""
        norm_imdb = EntityResolutionService.normalize_imdb_id(imdb_id)
        if not norm_imdb:
            return None
        return self.session.exec(select(ShowRecord).where(ShowRecord.imdb_id == norm_imdb)).first()

    def find_show_by_unified(self, unified: UnifiedShow) -> Optional[ShowRecord]:
        """Find an existing ShowRecord without cross-namespace numeric ID collisions."""
        norm_imdb = EntityResolutionService.normalize_imdb_id(unified.imdb_id)
        if norm_imdb:
            show = self.get_show_by_imdb_id(norm_imdb)
            if show:
                return show
        eff_tmdb = (
            unified.tmdb_id
            if (unified.tmdb_id and unified.tmdb_id > 0)
            else (unified.id if unified.source_provider == "tmdb" and unified.id > 0 else None)
        )
        if eff_tmdb:
            return self.session.exec(
                select(ShowRecord).where(ShowRecord.tmdb_id == eff_tmdb)
            ).first()
        return None

    def sync_seasons_episodes(self, show: ShowRecord, seasons: list[UnifiedSeason]) -> None:
        """Batch-insert relational SeasonRecord, EpisodeRecord and EpisodeWatchRecord rows."""
        if show.id is None or not seasons:
            return

        existing_seasons = {
            s.season_number: s
            for s in self.session.exec(
                select(SeasonRecord).where(SeasonRecord.show_id == show.id)
            ).all()
        }

        new_seasons: list[SeasonRecord] = []
        for s in seasons:
            if s.season_number not in existing_seasons:
                season = SeasonRecord(
                    show_id=show.id,
                    season_number=s.season_number,
                    name=s.name or f"Temporada {s.season_number}",
                    overview=s.overview,
                    poster_url=s.poster_url,
                    episode_count=s.episode_count or len(s.episodes),
                )
                new_seasons.append(season)
                existing_seasons[s.season_number] = season
        if new_seasons:
            self.session.add_all(new_seasons)
            self.session.flush()

        season_ids = [s.id for s in existing_seasons.values() if s.id is not None]
        if not season_ids:
            return

        existing_eps_by_season: dict[int, set[int]] = {sid: set() for sid in season_ids}
        for ep in self.session.exec(
            select(EpisodeRecord).where(col(EpisodeRecord.season_id).in_(season_ids))
        ).all():
            existing_eps_by_season.setdefault(ep.season_id, set()).add(ep.episode_number)

        new_episodes: list[EpisodeRecord] = []
        for s in seasons:
            season = existing_seasons.get(s.season_number)
            if not season or season.id is None:
                continue
            seen_nums = existing_eps_by_season.setdefault(season.id, set())
            if s.episodes:
                for ep in s.episodes:
                    if ep.episode_number in seen_nums:
                        continue
                    seen_nums.add(ep.episode_number)
                    new_episodes.append(
                        EpisodeRecord(
                            season_id=season.id,
                            episode_number=ep.episode_number,
                            title=ep.title or f"Episódio {ep.episode_number}",
                            overview=ep.overview or "",
                            air_date=ep.air_date,
                            rating=ep.rating,
                        )
                    )
            else:
                for ep_num in range(1, (s.episode_count or 0) + 1):
                    if ep_num in seen_nums:
                        continue
                    seen_nums.add(ep_num)
                    new_episodes.append(
                        EpisodeRecord(
                            season_id=season.id,
                            episode_number=ep_num,
                            title=f"Episódio {ep_num}",
                        )
                    )

        if new_episodes:
            self.session.add_all(new_episodes)
            self.session.flush()
            new_watches = [
                EpisodeWatchRecord(episode_id=ep.id, is_watched=False)
                for ep in new_episodes
                if ep.id is not None
            ]
            if new_watches:
                self.session.add_all(new_watches)
                self.session.flush()

    def materialize_catalog_episodes_batch(
        self,
        show: ShowRecord,
        target_season: Optional[int] = None,
    ) -> dict[int, SeasonRecord]:
        """Materialize SeasonRecord/EpisodeRecord rows from IMDbEpisodeCatalog in 1 batch."""
        if show.id is None:
            return {}

        existing_seasons = {
            s.season_number: s
            for s in self.session.exec(
                select(SeasonRecord).where(SeasonRecord.show_id == show.id)
            ).all()
        }
        if not show.imdb_id:
            return existing_seasons

        try:
            stmt = select(IMDbEpisodeCatalog).where(
                IMDbEpisodeCatalog.show_imdb_id == show.imdb_id,
                col(IMDbEpisodeCatalog.season) > 0,
                col(IMDbEpisodeCatalog.episode) > 0,
            )
            if target_season is not None:
                stmt = stmt.where(IMDbEpisodeCatalog.season == target_season)
            cat_eps = list(
                self.session.exec(
                    stmt.order_by(
                        col(IMDbEpisodeCatalog.season).asc(),
                        col(IMDbEpisodeCatalog.episode).asc(),
                    )
                ).all()
            )
        except Exception:
            cat_eps = []

        if not cat_eps:
            return existing_seasons

        by_season: dict[int, list[IMDbEpisodeCatalog]] = {}
        for ce in cat_eps:
            s_num = int(ce.season or 0)
            e_num = int(ce.episode or 0)
            if s_num > 0 and e_num > 0:
                by_season.setdefault(s_num, []).append(ce)

        new_seasons: list[SeasonRecord] = []
        for s_num, eps_list in sorted(by_season.items()):
            if s_num not in existing_seasons:
                sr = SeasonRecord(
                    show_id=show.id,
                    season_number=s_num,
                    name=f"Temporada {s_num}",
                    episode_count=len(eps_list),
                )
                new_seasons.append(sr)
                existing_seasons[s_num] = sr
        if new_seasons:
            self.session.add_all(new_seasons)
            self.session.flush()

        season_ids = [s.id for s in existing_seasons.values() if s.id is not None]
        existing_eps_map: dict[tuple[int, int], EpisodeRecord] = {}
        if season_ids:
            for ep in self.session.exec(
                select(EpisodeRecord).where(col(EpisodeRecord.season_id).in_(season_ids))
            ).all():
                existing_eps_map[(ep.season_id, ep.episode_number)] = ep

        new_episodes: list[EpisodeRecord] = []
        for s_num, eps_list in by_season.items():
            s_rec = existing_seasons.get(s_num)
            if not s_rec or s_rec.id is None:
                continue
            for ce in eps_list:
                e_num = int(ce.episode or 0)
                if (s_rec.id, e_num) in existing_eps_map:
                    continue
                ep_rec = EpisodeRecord(
                    season_id=s_rec.id,
                    episode_number=e_num,
                    title=ce.title or f"Episódio {e_num}",
                    overview=ce.overview or "",
                    air_date=ce.air_date or (str(ce.start_year) if ce.start_year else None),
                    rating=ce.rating_score,
                )
                new_episodes.append(ep_rec)
                existing_eps_map[(s_rec.id, e_num)] = ep_rec

        if new_episodes:
            self.session.add_all(new_episodes)
            self.session.flush()
            watches = [
                EpisodeWatchRecord(episode_id=ep.id, is_watched=False)
                for ep in new_episodes
                if ep.id is not None
            ]
            if watches:
                self.session.add_all(watches)
                self.session.flush()

        return existing_seasons

    def ensure_show_for_imdb(
        self,
        imdb_id: str,
        *,
        default_in_library: bool = False,
        fallback_title: Optional[str] = None,
    ) -> ShowRecord:
        """Find or create a ShowRecord directly from canonical mainstream tables by imdb_id."""
        norm_imdb = EntityResolutionService.normalize_imdb_id(imdb_id)
        if not norm_imdb:
            raise ValueError(f"Invalid IMDb identifier: {imdb_id!r}")

        existing = self.get_show_by_imdb_id(norm_imdb)
        if existing:
            return existing

        cat_row: Optional[IMDbCatalogShow] = None
        try:
            cat_row = self.session.get(IMDbCatalogShow, norm_imdb)
        except Exception:
            cat_row = None

        if cat_row and cat_row.tmdb_id:
            by_tmdb = self.get_show_by_tmdb_id(cat_row.tmdb_id)
            if by_tmdb and not by_tmdb.imdb_id:
                by_tmdb.imdb_id = norm_imdb
                by_tmdb.updated_at = utc_now()
                self.session.add(by_tmdb)
                self.session.flush()
                return by_tmdb

        now = utc_now()
        if cat_row is not None:
            show = ShowRecord(
                tmdb_id=cat_row.tmdb_id if (cat_row.tmdb_id and cat_row.tmdb_id > 0) else None,
                tvmaze_id=cat_row.tvmaze_id,
                imdb_id=norm_imdb,
                title=cat_row.title_ptbr or cat_row.primary_title or fallback_title or norm_imdb,
                original_title=cat_row.original_title or cat_row.primary_title,
                overview=cat_row.synopsis_ptbr or cat_row.synopsis or "",
                poster_url=cat_row.poster_url,
                backdrop_url=cat_row.backdrop_url,
                rating=float(cat_row.rating_score or 0.0),
                genres=cat_row.genres_ptbr or cat_row.genres or "",
                first_air_date=cat_row.release_date
                or (str(cat_row.start_year) if cat_row.start_year else None),
                status=cat_row.status,
                user_status="plan_to_watch" if default_in_library else "unwatched",
                is_favorite=False,
                in_library=default_in_library,
                created_at=now,
                updated_at=now,
            )
        else:
            mw = self.session.exec(select(MediaWork).where(MediaWork.imdb_id == norm_imdb)).first()
            show = ShowRecord(
                tmdb_id=mw.tmdb_id if (mw and mw.tmdb_id and mw.tmdb_id > 0) else None,
                tvmaze_id=mw.tvmaze_id if mw else None,
                imdb_id=norm_imdb,
                title=(mw.title if mw else None) or fallback_title or norm_imdb,
                original_title=mw.original_title if mw else None,
                overview=(mw.overview if mw else None) or "",
                poster_url=mw.poster_url if mw else None,
                backdrop_url=mw.backdrop_url if mw else None,
                rating=float(mw.canonical_rating if mw else 0.0),
                genres=(mw.genres_csv if mw else None) or "",
                first_air_date=mw.release_date if mw else None,
                status=mw.status if mw else None,
                user_status="plan_to_watch" if default_in_library else "unwatched",
                is_favorite=False,
                in_library=default_in_library,
                created_at=now,
                updated_at=now,
            )

        self.session.add(show)
        self.session.flush()
        return show

    def get_user_state_by_imdb(self, imdb_id: Optional[str]) -> dict[str, Any]:
        """Return canonical UserTitleStateDTO dictionary for a work."""
        norm_imdb = EntityResolutionService.normalize_imdb_id(imdb_id)
        if not norm_imdb:
            return {
                "imdb_id": imdb_id or "",
                "show_record_id": None,
                "in_library": False,
                "is_favorite": False,
                "user_status": "unwatched",
                "watched_episodes_count": 0,
                "total_episodes_count": 0,
            }

        show = self.get_show_by_imdb_id(norm_imdb)
        total_cat_eps = 0
        try:
            total_cat_eps = int(
                self.session.exec(
                    select(func.count(IMDbEpisodeCatalog.episode_imdb_id)).where(
                        IMDbEpisodeCatalog.show_imdb_id == norm_imdb,
                        col(IMDbEpisodeCatalog.season) > 0,
                    )
                ).one()
                or 0
            )
        except Exception:
            total_cat_eps = 0

        if not show or show.id is None:
            return {
                "imdb_id": norm_imdb,
                "show_record_id": None,
                "in_library": False,
                "is_favorite": False,
                "user_status": "unwatched",
                "watched_episodes_count": 0,
                "total_episodes_count": total_cat_eps,
            }

        prog = self.get_show_progress(show.id)
        total_eps = max(total_cat_eps, int(prog["total_episodes"]))
        return {
            "imdb_id": norm_imdb,
            "show_record_id": show.id,
            "in_library": bool(show.in_library),
            "is_favorite": bool(show.is_favorite),
            "user_status": normalize_user_status(show.user_status, default="unwatched"),
            "watched_episodes_count": int(prog["watched_episodes"]),
            "total_episodes_count": total_eps,
        }

    def list_all_states_by_imdb(self) -> dict[str, dict[str, Any]]:
        """Return map of imdb_id -> lightweight UserTitleState for TitlePatchContext hydration."""
        rows = list(
            self.session.exec(select(ShowRecord).where(col(ShowRecord.imdb_id).is_not(None))).all()
        )
        out: dict[str, dict[str, Any]] = {}
        for r in rows:
            norm_imdb = EntityResolutionService.normalize_imdb_id(r.imdb_id)
            if not norm_imdb:
                continue
            out[norm_imdb] = {
                "imdb_id": norm_imdb,
                "show_record_id": r.id,
                "in_library": bool(r.in_library),
                "is_favorite": bool(r.is_favorite),
                "user_status": normalize_user_status(r.user_status, default="unwatched"),
            }
        return out

    def update_work_state_by_imdb(
        self,
        imdb_id: str,
        *,
        in_library: Optional[bool] = None,
        is_favorite: Optional[bool] = None,
        user_status: Optional[str] = None,
        mark_all_episodes: Optional[bool] = None,
        fallback_title: Optional[str] = None,
    ) -> dict[str, Any]:
        """Atomically mutate in_library, is_favorite, user_status and batch episode watches."""
        norm_imdb = EntityResolutionService.normalize_imdb_id(imdb_id)
        if not norm_imdb:
            raise ValueError(f"Invalid IMDb identifier: {imdb_id!r}")

        show = self.ensure_show_for_imdb(
            norm_imdb,
            default_in_library=bool(in_library is True),
            fallback_title=fallback_title,
        )

        if in_library is not None:
            show.in_library = bool(in_library)
            if show.in_library and show.user_status == "unwatched" and user_status is None:
                show.user_status = "plan_to_watch"
        if is_favorite is not None:
            show.is_favorite = bool(is_favorite)
        if user_status is not None:
            show.user_status = normalize_user_status(user_status, default="unwatched")

        effective_watch_all = mark_all_episodes
        if effective_watch_all is None and user_status == "unwatched":
            effective_watch_all = False

        if effective_watch_all is not None and show.id is not None:
            if effective_watch_all:
                self.materialize_catalog_episodes_batch(show)
            season_ids = [
                s.id
                for s in self.session.exec(
                    select(SeasonRecord).where(
                        SeasonRecord.show_id == show.id,
                        SeasonRecord.season_number > 0,
                    )
                ).all()
                if s.id is not None
            ]
            if season_ids:
                ep_ids = [
                    ep.id
                    for ep in self.session.exec(
                        select(EpisodeRecord).where(col(EpisodeRecord.season_id).in_(season_ids))
                    ).all()
                    if ep.id is not None
                ]
                if ep_ids:
                    existing_w = {
                        w.episode_id: w
                        for w in self.session.exec(
                            select(EpisodeWatchRecord).where(
                                col(EpisodeWatchRecord.episode_id).in_(ep_ids)
                            )
                        ).all()
                    }
                    now_ts = utc_now() if effective_watch_all else None
                    to_add: list[EpisodeWatchRecord] = []
                    for eid in ep_ids:
                        w_rec = existing_w.get(eid)
                        if w_rec:
                            w_rec.is_watched = bool(effective_watch_all)
                            w_rec.watched_at = now_ts
                            self.session.add(w_rec)
                        elif effective_watch_all:
                            to_add.append(
                                EpisodeWatchRecord(
                                    episode_id=eid, is_watched=True, watched_at=now_ts
                                )
                            )
                    if to_add:
                        self.session.add_all(to_add)

        show.updated_at = utc_now()
        self.session.add(show)
        self.session.flush()
        return self.get_user_state_by_imdb(norm_imdb)

    def toggle_episode_by_imdb(
        self,
        imdb_id: str,
        season_num: int,
        episode_num: int,
        force_state: Optional[bool] = None,
    ) -> dict[str, Any]:
        """Atomically toggle a single episode by (imdb_id, season, episode) without client sync."""
        norm_imdb = EntityResolutionService.normalize_imdb_id(imdb_id)
        if not norm_imdb:
            raise ValueError(f"Invalid IMDb identifier: {imdb_id!r}")

        show = self.ensure_show_for_imdb(norm_imdb, default_in_library=False)
        seasons_map = self.materialize_catalog_episodes_batch(show, target_season=season_num)
        season_rec = seasons_map.get(season_num)
        if not season_rec and show.id is not None:
            season_rec = SeasonRecord(
                show_id=show.id,
                season_number=season_num,
                name=f"Temporada {season_num}",
                episode_count=max(1, episode_num),
            )
            self.session.add(season_rec)
            self.session.flush()

        if not season_rec or season_rec.id is None:
            raise RuntimeError("Failed to materialize SeasonRecord.")

        ep_rec = self.session.exec(
            select(EpisodeRecord).where(
                EpisodeRecord.season_id == season_rec.id,
                EpisodeRecord.episode_number == episode_num,
            )
        ).first()
        if not ep_rec:
            ep_rec = EpisodeRecord(
                season_id=season_rec.id,
                episode_number=episode_num,
                title=f"Episódio {episode_num}",
            )
            self.session.add(ep_rec)
            self.session.flush()

        if ep_rec.id is None:
            raise RuntimeError("Failed to materialize EpisodeRecord.")

        watch = self.toggle_episode_watch(ep_rec.id, force_state=force_state)
        state = self.get_user_state_by_imdb(norm_imdb)
        if state["total_episodes_count"] > 0:
            if state["watched_episodes_count"] >= state["total_episodes_count"]:
                show.user_status = "completed"
            elif state["watched_episodes_count"] > 0 and show.user_status in (
                "unwatched",
                "plan_to_watch",
            ):
                show.user_status = "watching"
            show.updated_at = utc_now()
            self.session.add(show)
            self.session.flush()
            state["user_status"] = show.user_status

        return {
            "imdb_id": norm_imdb,
            "season_number": season_num,
            "episode_number": episode_num,
            "episode_id": ep_rec.id,
            "is_watched": bool(watch.is_watched),
            "user_state": state,
        }

    def watch_season_by_imdb(
        self,
        imdb_id: str,
        season_num: int,
        is_watched: bool = True,
    ) -> dict[str, Any]:
        """Atomically mark an entire season watched/unwatched by (imdb_id, season)."""
        norm_imdb = EntityResolutionService.normalize_imdb_id(imdb_id)
        if not norm_imdb:
            raise ValueError(f"Invalid IMDb identifier: {imdb_id!r}")

        show = self.ensure_show_for_imdb(norm_imdb, default_in_library=False)
        seasons_map = self.materialize_catalog_episodes_batch(show, target_season=season_num)
        season_rec = seasons_map.get(season_num)
        updated_count = 0
        if season_rec and season_rec.id is not None:
            updated_count = self.watch_all_in_season(season_rec.id, is_watched=is_watched)

        state = self.get_user_state_by_imdb(norm_imdb)
        if state["total_episodes_count"] > 0:
            if state["watched_episodes_count"] >= state["total_episodes_count"]:
                show.user_status = "completed"
            elif state["watched_episodes_count"] > 0 and show.user_status in (
                "unwatched",
                "plan_to_watch",
            ):
                show.user_status = "watching"
            elif state["watched_episodes_count"] == 0 and show.user_status == "completed":
                show.user_status = "plan_to_watch" if show.in_library else "unwatched"
            show.updated_at = utc_now()
            self.session.add(show)
            self.session.flush()
            state["user_status"] = show.user_status

        return {
            "imdb_id": norm_imdb,
            "season_number": season_num,
            "is_watched": is_watched,
            "updated_episodes": updated_count,
            "user_state": state,
        }

    def attach_library_watch_state(self, unified: UnifiedShow) -> UnifiedShow:
        """Attach relational SeasonRecord/EpisodeRecord IDs and watch flags when show exists."""
        show = self.find_show_by_unified(unified)
        if not show or show.id is None:
            return unified

        if unified.seasons:
            self.sync_seasons_episodes(show, unified.seasons)

        season_rows = self.session.exec(
            select(SeasonRecord).where(SeasonRecord.show_id == show.id)
        ).all()
        seasons_by_num = {s.season_number: s for s in season_rows if s.id is not None}
        season_ids = [s.id for s in season_rows if s.id is not None]

        episodes_by_key: dict[tuple[int, int], EpisodeRecord] = {}
        ep_ids: list[int] = []
        if season_ids:
            ep_rows = self.session.exec(
                select(EpisodeRecord).where(col(EpisodeRecord.season_id).in_(season_ids))
            ).all()
            season_id_to_num = {s.id: s.season_number for s in season_rows if s.id is not None}
            for ep in ep_rows:
                s_num = season_id_to_num.get(ep.season_id)
                if s_num is not None:
                    episodes_by_key[(s_num, ep.episode_number)] = ep
                if ep.id is not None:
                    ep_ids.append(ep.id)

        watched_by_ep_id: dict[int, bool] = {}
        if ep_ids:
            watch_rows = self.session.exec(
                select(EpisodeWatchRecord).where(col(EpisodeWatchRecord.episode_id).in_(ep_ids))
            ).all()
            for w in watch_rows:
                watched_by_ep_id[w.episode_id] = bool(w.is_watched)

        for season in unified.seasons:
            s_rec = seasons_by_num.get(season.season_number)
            if s_rec and s_rec.id is not None:
                season.id = s_rec.id
            for ep in season.episodes:
                ep_rec = episodes_by_key.get((season.season_number, ep.episode_number))
                if ep_rec and ep_rec.id is not None:
                    ep.id = ep_rec.id
                    ep.is_watched = watched_by_ep_id.get(ep_rec.id, False)

        return unified

    def upsert_from_unified(
        self,
        unified: UnifiedShow,
        user_status: str = "plan_to_watch",
        in_library: bool = True,
        is_favorite: Optional[bool] = None,
    ) -> ShowRecord:
        """Atomically import or update a UnifiedShow into the relational database."""
        show = self.find_show_by_unified(unified)

        genres_str = ", ".join(unified.genres) if unified.genres else ""
        norm_imdb = EntityResolutionService.normalize_imdb_id(unified.imdb_id)
        norm_status = normalize_user_status(user_status, default="plan_to_watch")
        eff_tmdb = (
            unified.tmdb_id
            if (unified.tmdb_id and unified.tmdb_id > 0)
            else (unified.id if unified.source_provider == "tmdb" and unified.id > 0 else None)
        )

        if not show:
            now = utc_now()
            show = ShowRecord(
                tmdb_id=eff_tmdb,
                tvmaze_id=unified.tvmaze_id,
                imdb_id=norm_imdb or unified.imdb_id,
                title=unified.title,
                original_title=unified.original_title,
                overview=unified.overview,
                poster_url=unified.poster_url,
                backdrop_url=unified.backdrop_url,
                rating=unified.rating,
                genres=genres_str,
                first_air_date=unified.first_air_date,
                status=unified.status,
                user_status=norm_status,
                in_library=in_library,
                is_favorite=bool(is_favorite) if is_favorite is not None else False,
                created_at=now,
                updated_at=now,
            )
            self.session.add(show)
            self.session.flush()
        else:
            show.overview = unified.overview or show.overview
            show.rating = unified.rating or show.rating
            show.poster_url = unified.poster_url or show.poster_url
            show.backdrop_url = unified.backdrop_url or show.backdrop_url
            show.status = unified.status or show.status
            show.imdb_id = show.imdb_id or norm_imdb or unified.imdb_id
            show.tvmaze_id = show.tvmaze_id or unified.tvmaze_id
            if eff_tmdb and not show.tmdb_id:
                show.tmdb_id = eff_tmdb
            if in_library:
                show.in_library = True
            if is_favorite is not None:
                show.is_favorite = bool(is_favorite)
            show.updated_at = utc_now()
            self.session.add(show)
            self.session.flush()

        self.sync_seasons_episodes(show, unified.seasons)
        return show

    def get_show_by_id(self, show_id: int) -> Optional[ShowRecord]:
        """Fetch show by internal database ID."""
        return self.session.get(ShowRecord, show_id)

    def get_show_by_tmdb_id(self, tmdb_id: int) -> Optional[ShowRecord]:
        """Fetch show by TMDB ID."""
        return self.session.exec(select(ShowRecord).where(ShowRecord.tmdb_id == tmdb_id)).first()

    def list_shows(
        self,
        user_status: Optional[str] = None,
        in_library_only: Optional[bool] = None,
        favorites_only: Optional[bool] = None,
    ) -> list[ShowRecord]:
        """List works in user personal ecosystem with optional orthogonal filters."""
        query = select(ShowRecord)
        if user_status:
            query = query.where(ShowRecord.user_status == normalize_user_status(user_status))
        if in_library_only is not None:
            query = query.where(ShowRecord.in_library == in_library_only)
        if favorites_only is True:
            query = query.where(ShowRecord.is_favorite == True)  # noqa: E712
        query = query.order_by(col(ShowRecord.title).asc())
        return list(self.session.exec(query).all())

    def update_show_status(self, show_id: int, new_status: str) -> Optional[ShowRecord]:
        """Update user categorization status (watching, completed, paused, abandoned)."""
        show = self.get_show_by_id(show_id)
        if show:
            show.user_status = normalize_user_status(new_status, default=show.user_status)
            show.updated_at = utc_now()
            self.session.add(show)
            self.session.flush()
        return show

    def delete_show(self, show_id: int) -> bool:
        """Remove show from personal library."""
        show = self.get_show_by_id(show_id)
        if not show:
            return False
        self.session.delete(show)
        self.session.flush()
        return True

    def toggle_episode_watch(
        self,
        episode_id: int,
        force_state: Optional[bool] = None,
    ) -> EpisodeWatchRecord:
        """Toggle or set watched status for an episode."""
        watch = self.session.exec(
            select(EpisodeWatchRecord).where(EpisodeWatchRecord.episode_id == episode_id)
        ).first()

        if not watch:
            watch = EpisodeWatchRecord(episode_id=episode_id)
            self.session.add(watch)

        if force_state is not None:
            watch.is_watched = force_state
        else:
            watch.is_watched = not watch.is_watched

        watch.watched_at = utc_now() if watch.is_watched else None
        self.session.add(watch)
        self.session.flush()
        return watch

    def watch_all_in_season(self, season_id: int, is_watched: bool = True) -> int:
        """Mark all episodes in a season as watched or unwatched in a single batch."""
        episodes = list(
            self.session.exec(
                select(EpisodeRecord).where(EpisodeRecord.season_id == season_id)
            ).all()
        )
        ep_ids = [ep.id for ep in episodes if ep.id is not None]
        if not ep_ids:
            return 0

        existing_map = {
            w.episode_id: w
            for w in self.session.exec(
                select(EpisodeWatchRecord).where(col(EpisodeWatchRecord.episode_id).in_(ep_ids))
            ).all()
        }
        now = utc_now() if is_watched else None
        new_watches: list[EpisodeWatchRecord] = []
        for eid in ep_ids:
            watch = existing_map.get(eid)
            if watch:
                watch.is_watched = is_watched
                watch.watched_at = now
                self.session.add(watch)
            else:
                new_watches.append(
                    EpisodeWatchRecord(episode_id=eid, is_watched=is_watched, watched_at=now)
                )
        if new_watches:
            self.session.add_all(new_watches)
        self.session.flush()
        return len(ep_ids)

    def get_show_progress(self, show_id: int) -> dict[str, Any]:
        """Calculate total and watched episode counts for a show using batch SQL queries."""
        season_ids = [
            s.id
            for s in self.session.exec(
                select(SeasonRecord).where(
                    SeasonRecord.show_id == show_id,
                    SeasonRecord.season_number > 0,
                )
            ).all()
            if s.id is not None
        ]
        if not season_ids:
            return {
                "show_id": show_id,
                "total_episodes": 0,
                "watched_episodes": 0,
                "progress_pct": 0.0,
                "is_completed": False,
            }

        ep_ids = [
            ep.id
            for ep in self.session.exec(
                select(EpisodeRecord).where(col(EpisodeRecord.season_id).in_(season_ids))
            ).all()
            if ep.id is not None
        ]
        total_episodes = len(ep_ids)
        watched_episodes = 0
        if ep_ids:
            watched_episodes = int(
                self.session.exec(
                    select(func.count(EpisodeWatchRecord.id)).where(
                        col(EpisodeWatchRecord.episode_id).in_(ep_ids),
                        EpisodeWatchRecord.is_watched == True,  # noqa: E712
                    )
                ).one()
                or 0
            )

        progress_pct = (
            round((watched_episodes / total_episodes) * 100, 1) if total_episodes > 0 else 0.0
        )
        return {
            "show_id": show_id,
            "total_episodes": total_episodes,
            "watched_episodes": watched_episodes,
            "progress_pct": progress_pct,
            "is_completed": (total_episodes > 0 and watched_episodes == total_episodes),
        }

    def set_local_media(
        self,
        episode_id: int,
        relative_path: str,
        is_available: bool = True,
    ) -> LocalMediaRecord:
        """Record or update physical SMB media availability for an episode."""
        media = self.session.exec(
            select(LocalMediaRecord).where(LocalMediaRecord.episode_id == episode_id)
        ).first()

        now = utc_now()
        if not media:
            media = LocalMediaRecord(
                episode_id=episode_id,
                relative_path=relative_path,
                is_available=is_available,
                last_seen_at=now,
            )
        else:
            media.relative_path = relative_path
            media.is_available = is_available
            media.last_seen_at = now

        self.session.add(media)
        self.session.flush()
        return media

    def create_tag(self, name: str, color: str = "#e50914") -> TagRecord:
        """Create a user classification tag."""
        tag = TagRecord(name=name.strip(), color=color)
        self.session.add(tag)
        self.session.flush()
        return tag

    def list_tags(self) -> list[TagRecord]:
        """List all available tags."""
        return list(self.session.exec(select(TagRecord).order_by(TagRecord.name)).all())

    def create_collection(
        self,
        name: str,
        description: str = "",
        filter_criteria: Optional[dict] = None,
    ) -> CollectionRecord:
        """Create a smart collection with JSON filter criteria."""
        criteria_json = json.dumps(filter_criteria or {})
        collection = CollectionRecord(
            name=name.strip(),
            description=description,
            filter_criteria=criteria_json,
            created_at=utc_now(),
        )
        self.session.add(collection)
        self.session.flush()
        return collection

    def list_collections(self) -> list[CollectionRecord]:
        """List all smart collections."""
        return list(
            self.session.exec(select(CollectionRecord).order_by(CollectionRecord.name)).all()
        )

    def query_smart_collection(self, collection_id: int) -> list[ShowRecord]:
        """Execute dynamic filter query for a smart collection."""
        collection = self.session.get(CollectionRecord, collection_id)
        if not collection:
            return []

        try:
            filters = json.loads(collection.filter_criteria)
        except Exception:
            filters = {}

        query = select(ShowRecord)
        if "user_status" in filters:
            query = query.where(ShowRecord.user_status == filters["user_status"])
        if "min_rating" in filters:
            query = query.where(ShowRecord.rating >= float(filters["min_rating"]))
        if "genre" in filters:
            query = query.where(col(ShowRecord.genres).contains(filters["genre"]))
        return list(self.session.exec(query).all())
