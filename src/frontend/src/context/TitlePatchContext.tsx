import React, { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import {
  MediaWorkDossier,
  RefreshDiffReport,
  UnifiedShow,
  UserTitleState,
  UserWorkStatus,
} from "../types";
import { api } from "../services/api";
import { useToast } from "./ToastContext";

const FIELD_LABELS_PT: Record<string, string> = {
  poster_url: "Capa",
  backdrop_url: "Backdrop",
  title_ptbr: "Título PT-BR",
  original_title: "Título Original",
  synopsis_ptbr: "Sinopse PT-BR",
  synopsis: "Sinopse EN",
  directors: "Direção",
  creators: "Criadores",
  cast_members: "Elenco",
  release_date: "Data de Estreia",
  runtime_minutes: "Duração",
  rating_score: "Nota",
  rating_votes: "Votos",
  genres_ptbr: "Categorias",
  streaming_providers: "Provedores",
  trailer_url: "Trailer",
  content_rating: "Classificação",
  status: "Status",
  network: "Rede/Estúdio",
  total_seasons: "Temporadas",
};

export function normalizeImdbKey(imdbId?: string | null): string | null {
  if (!imdbId) return null;
  const clean = imdbId.trim().toLowerCase();
  if (!clean) return null;
  if (clean.startsWith("tt")) return clean;
  if (/^\d+$/.test(clean)) return `tt${clean.padStart(7, "0")}`;
  return null;
}

export interface TitlePatchData {
  title?: string;
  original_title?: string;
  overview?: string;
  synopsis_ptbr?: string | null;
  synopsis_en?: string | null;
  poster_url?: string;
  backdrop_url?: string;
  rating?: number;
  vote_count?: number;
  genres?: string[];
  first_air_date?: string;
  runtime_minutes?: number | null;
  origin_country?: string | null;
  directors?: string[];
  top_cast?: string[];
  streaming_providers?: string[];
  status?: string;
  has_media?: boolean;
  media_sources?: string[];
  sources_count?: number;
  trailer_url?: string | null;
  content_rating?: string | null;
}

interface TitlePatchContextValue {
  patchesByImdb: Record<string, TitlePatchData>;
  userStateByImdb: Record<string, UserTitleState>;
  isRefreshing: (imdbId?: string | null, workId?: string | number) => boolean;
  isPtbrUnavailableInSession: (imdbId?: string | null) => boolean;
  resolveUnifiedShow: (show: UnifiedShow) => UnifiedShow;
  getUserState: (imdbId?: string | null) => UserTitleState;
  isInLibrary: (imdbId?: string | null, fallback?: boolean) => boolean;
  isFavorite: (imdbId?: string | null) => boolean;
  reloadUserStates: () => Promise<void>;
  applyDossierSnapshot: (dossier: MediaWorkDossier) => void;
  mutateWorkState: (
    imdbId: string,
    payload: {
      in_library?: boolean;
      is_favorite?: boolean;
      user_status?: UserWorkStatus;
      mark_all_episodes?: boolean;
      title?: string;
    }
  ) => Promise<UserTitleState | null>;
  triggerDeepRefresh: (
    workId: string | number,
    imdbId?: string | null,
    options?: { force?: boolean; title?: string }
  ) => Promise<{ dossier: MediaWorkDossier | null; diff: RefreshDiffReport } | null>;
  fetchPtbrSynopsis: (
    workId: string | number,
    imdbId?: string | null
  ) => Promise<{ found: boolean; synopsis_ptbr?: string | null; source?: string | null }>;
}

const DEFAULT_USER_STATE: UserTitleState = {
  imdb_id: "",
  show_record_id: null,
  in_library: false,
  is_favorite: false,
  user_status: "unwatched",
  watched_episodes_count: 0,
  total_episodes_count: 0,
};

const TitlePatchContext = createContext<TitlePatchContextValue | undefined>(undefined);

/**
 * Non-regressive selective merge (ADR-022 DEC-007 / Reevaluator §2.3):
 * Incoming null/undefined/empty strings/empty arrays NEVER erase valid existing values.
 */
function selectiveMergePatch(prev: TitlePatchData | undefined, next: TitlePatchData): TitlePatchData {
  const merged: TitlePatchData = { ...(prev || {}) };
  (Object.keys(next) as Array<keyof TitlePatchData>).forEach((k) => {
    const val = next[k];
    if (val === undefined || val === null) return;
    if (typeof val === "string" && val.trim() === "") return;
    if (Array.isArray(val) && val.length === 0) return;
    if (typeof val === "number" && val <= 0 && (merged[k] as number | undefined) && (merged[k] as number) > 0) {
      return;
    }
    (merged as Record<string, unknown>)[k] = val;
  });
  return merged;
}

export const TitlePatchProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const { showToast } = useToast();
  const [patchesByImdb, setPatchesByImdb] = useState<Record<string, TitlePatchData>>({});
  const [userStateByImdb, setUserStateByImdb] = useState<Record<string, UserTitleState>>({});
  const [refreshingKeys, setRefreshingKeys] = useState<Set<string>>(new Set());
  const [ptbrUnavailable, setPtbrUnavailable] = useState<Set<string>>(new Set());
  const inflightRefreshRef = useRef<Set<string>>(new Set());
  const inflightPtbrRef = useRef<Set<string>>(new Set());

  const reloadUserStates = useCallback(async () => {
    try {
      const states = await api.library.getStates();
      setUserStateByImdb(states || {});
    } catch {
      // Non-fatal on initial load
    }
  }, []);

  useEffect(() => {
    reloadUserStates();
  }, [reloadUserStates]);

  const applyDossierSnapshot = useCallback((dossier: MediaWorkDossier) => {
    const norm = normalizeImdbKey(dossier.imdb_id);
    if (!norm) return;

    const patch: TitlePatchData = {
      title: dossier.title,
      original_title: dossier.original_title || undefined,
      overview: dossier.overview || dossier.synopsis_ptbr || dossier.synopsis_en || undefined,
      synopsis_ptbr: dossier.synopsis_ptbr,
      synopsis_en: dossier.synopsis_en,
      poster_url: dossier.poster_url || undefined,
      backdrop_url: dossier.backdrop_url || undefined,
      rating: dossier.canonical_rating,
      vote_count: dossier.vote_count,
      genres: dossier.genres,
      first_air_date: dossier.release_date || undefined,
      runtime_minutes: dossier.runtime_minutes,
      origin_country: dossier.origin_country,
      directors: dossier.directors,
      top_cast: dossier.top_cast,
      streaming_providers: dossier.streaming_providers,
      status: dossier.status,
      has_media: dossier.has_media,
      media_sources: dossier.media_sources,
      sources_count: dossier.sources_count,
      trailer_url: dossier.trailer_url,
      content_rating: dossier.content_rating,
    };

    setPatchesByImdb((prev) => ({
      ...prev,
      [norm]: selectiveMergePatch(prev[norm], patch),
    }));

    if (dossier.user_state) {
      setUserStateByImdb((prev) => ({
        ...prev,
        [norm]: dossier.user_state!,
      }));
    }
  }, []);

  const isRefreshing = useCallback(
    (imdbId?: string | null, workId?: string | number): boolean => {
      const norm = normalizeImdbKey(imdbId);
      if (norm && refreshingKeys.has(norm)) return true;
      if (workId !== undefined && refreshingKeys.has(String(workId))) return true;
      return false;
    },
    [refreshingKeys]
  );

  const isPtbrUnavailableInSession = useCallback(
    (imdbId?: string | null): boolean => {
      const norm = normalizeImdbKey(imdbId);
      return norm ? ptbrUnavailable.has(norm) : false;
    },
    [ptbrUnavailable]
  );

  const resolveUnifiedShow = useCallback(
    (show: UnifiedShow): UnifiedShow => {
      const norm = normalizeImdbKey(show.imdb_id);
      if (!norm || !patchesByImdb[norm]) return show;
      const p = patchesByImdb[norm];
      return {
        ...show,
        title: p.title || show.title,
        original_title: p.original_title || show.original_title,
        overview: p.overview || show.overview,
        poster_url: p.poster_url || show.poster_url,
        backdrop_url: p.backdrop_url || show.backdrop_url,
        rating: p.rating !== undefined && p.rating > 0 ? p.rating : show.rating,
        vote_count: p.vote_count ?? show.vote_count,
        genres: p.genres && p.genres.length > 0 ? p.genres : show.genres,
        first_air_date: p.first_air_date || show.first_air_date,
        runtime_minutes: p.runtime_minutes ?? show.runtime_minutes,
        origin_country: p.origin_country ?? show.origin_country,
        directors: p.directors && p.directors.length > 0 ? p.directors : show.directors,
        top_cast: p.top_cast && p.top_cast.length > 0 ? p.top_cast : show.top_cast,
        streaming_providers:
          p.streaming_providers && p.streaming_providers.length > 0
            ? p.streaming_providers
            : show.streaming_providers,
        status: p.status || show.status,
        has_media: p.has_media ?? show.has_media,
        media_sources:
          p.media_sources && p.media_sources.length > 0 ? p.media_sources : show.media_sources,
        sources_count: p.sources_count ?? show.sources_count,
        trailer_url: p.trailer_url ?? show.trailer_url,
        content_rating: p.content_rating ?? show.content_rating,
      };
    },
    [patchesByImdb]
  );

  const getUserState = useCallback(
    (imdbId?: string | null): UserTitleState => {
      const norm = normalizeImdbKey(imdbId);
      if (!norm) return DEFAULT_USER_STATE;
      return userStateByImdb[norm] || { ...DEFAULT_USER_STATE, imdb_id: norm };
    },
    [userStateByImdb]
  );

  const isInLibrary = useCallback(
    (imdbId?: string | null, fallback = false): boolean => {
      const norm = normalizeImdbKey(imdbId);
      if (!norm) return fallback;
      const st = userStateByImdb[norm];
      return st ? Boolean(st.in_library) : fallback;
    },
    [userStateByImdb]
  );

  const isFavorite = useCallback(
    (imdbId?: string | null): boolean => {
      const norm = normalizeImdbKey(imdbId);
      if (!norm) return false;
      return Boolean(userStateByImdb[norm]?.is_favorite);
    },
    [userStateByImdb]
  );

  const mutateWorkState = useCallback(
    async (
      imdbId: string,
      payload: {
        in_library?: boolean;
        is_favorite?: boolean;
        user_status?: UserWorkStatus;
        mark_all_episodes?: boolean;
        title?: string;
      }
    ): Promise<UserTitleState | null> => {
      const norm = normalizeImdbKey(imdbId);
      if (!norm) {
        showToast("Este título não possui IMDb ID para vincular estado.", "error");
        return null;
      }
      try {
        const nextState = await api.library.updateWorkState(norm, payload);
        setUserStateByImdb((prev) => ({
          ...prev,
          [norm]: nextState,
        }));
        return nextState;
      } catch {
        showToast("Falha ao atualizar estado pessoal da obra", "error");
        return null;
      }
    },
    [showToast]
  );

  const triggerDeepRefresh = useCallback(
    async (
      workId: string | number,
      imdbId?: string | null,
      options: { force?: boolean; title?: string } = {}
    ): Promise<{ dossier: MediaWorkDossier | null; diff: RefreshDiffReport } | null> => {
      const lockKey = normalizeImdbKey(imdbId) || String(workId);
      if (inflightRefreshRef.current.has(lockKey)) {
        return null;
      }
      inflightRefreshRef.current.add(lockKey);
      setRefreshingKeys((prev) => {
        const next = new Set(prev);
        next.add(lockKey);
        return next;
      });

      const labelTitle = options.title ? `"${options.title}"` : "Título";
      showToast(
        options.force
          ? `Re-busca completa forçada iniciada para ${labelTitle}...`
          : `Atualizando capa, sinopse, dados e fontes de ${labelTitle}...`,
        "info"
      );

      try {
        const res = await api.explore.deepRefreshWork(lockKey, Boolean(options.force));
        if (res.dossier) {
          applyDossierSnapshot(res.dossier);
        }

        const d = res.diff;
        const parts: string[] = [];
        if (d.fields_updated.length > 0) {
          const readable = d.fields_updated
            .filter((f) => f !== "created_catalog_entry")
            .map((f) => FIELD_LABELS_PT[f] || f);
          if (readable.length > 0) {
            parts.push(readable.slice(0, 5).join(", ") + (readable.length > 5 ? ` +${readable.length - 5}` : ""));
          }
        }
        if (d.episodes_updated > 0) {
          parts.push(`${d.episodes_updated} episódio(s)`);
        }
        if (d.releases_found > 0) {
          parts.push(`${d.releases_found} release(s) em ${d.sources_count} fonte(s)`);
        } else if (d.sources_count > 0) {
          parts.push(`${d.sources_count} fonte(s) verificada(s)`);
        }

        const summaryMsg =
          parts.length > 0
            ? `${labelTitle} atualizado: ${parts.join(" • ")}`
            : `${labelTitle}: metadados já estavam completos • fontes verificadas`;

        if (d.warnings && d.warnings.length > 0) {
          showToast(`${summaryMsg} (${d.warnings[0]})`, "info");
        } else {
          showToast(summaryMsg, "success");
        }
        return res;
      } catch {
        showToast(`Não foi possível atualizar dados externos de ${labelTitle}.`, "error");
        return null;
      } finally {
        inflightRefreshRef.current.delete(lockKey);
        setRefreshingKeys((prev) => {
          const next = new Set(prev);
          next.delete(lockKey);
          return next;
        });
      }
    },
    [applyDossierSnapshot, showToast]
  );

  const fetchPtbrSynopsis = useCallback(
    async (
      workId: string | number,
      imdbId?: string | null
    ): Promise<{ found: boolean; synopsis_ptbr?: string | null; source?: string | null }> => {
      const lockKey = normalizeImdbKey(imdbId) || String(workId);
      if (inflightPtbrRef.current.has(lockKey)) {
        return { found: false };
      }
      inflightPtbrRef.current.add(lockKey);
      try {
        const res = await api.explore.fetchWorkPtbr(lockKey);
        const norm = normalizeImdbKey(res.imdb_id || imdbId);
        if (res.found && res.synopsis_ptbr && norm) {
          setPatchesByImdb((prev) => ({
            ...prev,
            [norm]: selectiveMergePatch(prev[norm], {
              synopsis_ptbr: res.synopsis_ptbr,
              overview: res.synopsis_ptbr || undefined,
              title: res.title_ptbr || undefined,
            }),
          }));
          showToast("Sinopse em português localizada e salva!", "success");
        } else if (norm) {
          setPtbrUnavailable((prev) => {
            const next = new Set(prev);
            next.add(norm);
            return next;
          });
          showToast("Tradução PT-BR ainda indisponível nas fontes consultadas.", "info");
        }
        return res;
      } catch {
        showToast("Falha ao consultar sinopse em português.", "error");
        return { found: false };
      } finally {
        inflightPtbrRef.current.delete(lockKey);
      }
    },
    [showToast]
  );

  return (
    <TitlePatchContext.Provider
      value={{
        patchesByImdb,
        userStateByImdb,
        isRefreshing,
        isPtbrUnavailableInSession,
        resolveUnifiedShow,
        getUserState,
        isInLibrary,
        isFavorite,
        reloadUserStates,
        applyDossierSnapshot,
        mutateWorkState,
        triggerDeepRefresh,
        fetchPtbrSynopsis,
      }}
    >
      {children}
    </TitlePatchContext.Provider>
  );
};

export function useTitlePatch(): TitlePatchContextValue {
  const ctx = useContext(TitlePatchContext);
  if (!ctx) {
    throw new Error("useTitlePatch must be used within a TitlePatchProvider");
  }
  return ctx;
}
