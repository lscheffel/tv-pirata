import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  ArrowLeft,
  Award,
  Bookmark,
  Calendar,
  Check,
  CheckCheck,
  CheckCircle2,
  Circle,
  Clock,
  Download,
  ExternalLink,
  Film,
  Globe,
  HardDrive,
  Heart,
  Languages,
  Magnet,
  Play,
  RefreshCw,
  Search,
  Sparkles,
  Star,
  Tv,
  Users,
  X,
} from "lucide-react";
import {
  DossierSeason,
  DossierSeasonMeta,
  FilterSnapshot,
  MediaWorkDossier,
  UnifiedShow,
  UserWorkStatus,
} from "../types";
import { api, isAbortError, RequestAbortChannel } from "../services/api";
import { useTitlePatch } from "../context/TitlePatchContext";
import { useToast } from "../context/ToastContext";
import { MediaBadge } from "./MediaBadge";
import { ProviderBadge, StatusBadge } from "./ShowBadges";
import { TitleQuickActionsMenu } from "./TitleQuickActionsMenu";

interface ExtendedTitleModalProps {
  show: UnifiedShow | null;
  onClose: () => void;
  onOpenTorrents: (show: UnifiedShow, initialSeason?: number | "ALL") => void;
  onFilterCatalog: (patch: Partial<FilterSnapshot>, label?: string) => void;
  onAddToCollection?: (show: UnifiedShow) => void;
}

interface HistoryRef {
  id: number | string;
  imdb_id?: string | null;
  title: string;
}

const WORK_TYPE_LABELS: Record<string, string> = {
  movie: "Filme",
  tv_show: "Série de TV",
  mini_series: "Minissérie",
  tv_movie: "Telefilme",
  documentary: "Documentário",
  animation: "Animação",
  special: "Especial",
  short: "Curta-Metragem",
};

const PT_MONTHS = [
  "Jan",
  "Fev",
  "Mar",
  "Abr",
  "Mai",
  "Jun",
  "Jul",
  "Ago",
  "Set",
  "Out",
  "Nov",
  "Dez",
];

function formatReleaseMonthYear(rawDate?: string | null, fallbackYear?: number | null): string {
  if (rawDate) {
    const clean = rawDate.trim();
    const m = clean.match(/^(\d{4})-(\d{2})(?:-(\d{2}))?/);
    if (m) {
      const year = m[1];
      const monthIdx = parseInt(m[2], 10) - 1;
      if (monthIdx >= 0 && monthIdx < 12) {
        return `${PT_MONTHS[monthIdx]}/${year}`;
      }
      return year;
    }
    if (/^\d{4}$/.test(clean)) {
      return clean;
    }
  }
  return fallbackYear ? String(fallbackYear) : "";
}

function formatVotesPtBr(votes?: number): string {
  if (!votes || votes <= 0) return "";
  if (votes >= 1_000_000) {
    return `${(votes / 1_000_000).toFixed(1).replace(".", ",")}M votos`;
  }
  if (votes >= 1_000) {
    return `${(votes / 1_000).toFixed(1).replace(".", ",")}k votos`;
  }
  return `${votes} votos`;
}

function extractYouTubeEmbedUrl(url?: string | null): string | null {
  if (!url) return null;
  const watchMatch = url.match(/(?:youtube\.com\/watch\?v=|youtu\.be\/|youtube\.com\/embed\/)([A-Za-z0-9_-]{6,15})/);
  if (watchMatch && watchMatch[1]) {
    return `https://www.youtube-nocookie.com/embed/${watchMatch[1]}?autoplay=1&rel=0`;
  }
  return null;
}

export const ExtendedTitleModal: React.FC<ExtendedTitleModalProps> = ({
  show,
  onClose,
  onOpenTorrents,
  onFilterCatalog,
  onAddToCollection,
}) => {
  const { showToast } = useToast();
  const {
    getUserState,
    isRefreshing,
    isPtbrUnavailableInSession,
    applyDossierSnapshot,
    mutateWorkState,
    triggerDeepRefresh,
    fetchPtbrSynopsis,
  } = useTitlePatch();

  const dossierAbortRef = useRef<RequestAbortChannel>(new RequestAbortChannel());
  const seasonAbortRef = useRef<RequestAbortChannel>(new RequestAbortChannel());

  const [currentTarget, setCurrentTarget] = useState<HistoryRef | null>(null);
  const [historyStack, setHistoryStack] = useState<HistoryRef[]>([]);
  const [dossier, setDossier] = useState<MediaWorkDossier | null>(null);
  const [loadingDossier, setLoadingDossier] = useState<boolean>(true);

  const [synopsisLang, setSynopsisLang] = useState<"pt" | "en">("pt");
  const [fetchingPtbr, setFetchingPtbr] = useState<boolean>(false);
  const [showYoutubePlayer, setShowYoutubePlayer] = useState<boolean>(false);
  const [expandAllCast, setExpandAllCast] = useState<boolean>(false);

  const [activeBottomTab, setActiveBottomTab] = useState<"episodes" | "similar">("episodes");
  const [activeSeasonNum, setActiveSeasonNum] = useState<number>(1);
  const [seasonsMap, setSeasonsMap] = useState<Record<number, DossierSeason>>({});
  const [seasonsMeta, setSeasonsMeta] = useState<DossierSeasonMeta[]>([]);
  const [loadingSeason, setLoadingSeason] = useState<boolean>(false);
  const [hydratingSeason, setHydratingSeason] = useState<boolean>(false);
  const [episodeFilterQuery, setEpisodeFilterQuery] = useState<string>("");

  // Reset root target & history when parent `show` changes
  useEffect(() => {
    if (!show) {
      setCurrentTarget(null);
      setHistoryStack([]);
      setDossier(null);
      return;
    }
    setHistoryStack([]);
    setCurrentTarget({
      id: show.imdb_id || show.id,
      imdb_id: show.imdb_id,
      title: show.title,
    });
  }, [show]);

  const hydrateFromDossier = useCallback(
    (data: MediaWorkDossier) => {
      setDossier(data);
      applyDossierSnapshot(data);
      setSynopsisLang(data.synopsis_ptbr ? "pt" : "en");
      setShowYoutubePlayer(false);
      setExpandAllCast(false);
      setEpisodeFilterQuery("");

      const sMap: Record<number, DossierSeason> = {};
      (data.seasons || []).forEach((s) => {
        sMap[s.season_number] = s;
      });
      setSeasonsMap(sMap);
      const meta = data.seasons_meta || [];
      setSeasonsMeta(meta);

      const isTv =
        meta.length > 0 ||
        data.work_type === "tv_show" ||
        data.work_type === "mini_series";
      setActiveBottomTab(isTv && meta.length > 0 ? "episodes" : "similar");
      if (meta.length > 0) {
        setActiveSeasonNum(meta[0].season_number);
      }
    },
    [applyDossierSnapshot]
  );

  // Fetch canonical dossier whenever `currentTarget` changes (AMP-05 AbortController)
  useEffect(() => {
    if (!currentTarget) return;
    const signal = dossierAbortRef.current.nextSignal();
    setLoadingDossier(true);

    api.explore
      .getWorkDossier(currentTarget.imdb_id || currentTarget.id, { signal })
      .then((data) => {
        hydrateFromDossier(data);
      })
      .catch((err) => {
        if (isAbortError(err)) return;
        // Fallback minimal dossier constructed from initial UnifiedShow
        if (show) {
          setDossier({
            id: show.id,
            work_type: show.work_type || (show.seasons?.length ? "tv_show" : "movie"),
            title: show.title,
            original_title: show.original_title,
            overview: show.overview || "",
            synopsis_ptbr: show.overview || null,
            synopsis_en: null,
            release_date: show.first_air_date,
            release_year: show.first_air_date
              ? parseInt(String(show.first_air_date).slice(0, 4), 10) || null
              : null,
            runtime_minutes: show.runtime_minutes,
            status: show.status || "Released",
            origin_country: show.origin_country || "US",
            original_language: show.original_language || "en",
            poster_url: show.poster_url,
            backdrop_url: show.backdrop_url,
            canonical_rating: show.rating || 0,
            rating_source: show.source_provider || "imdb",
            ratings_breakdown: show.rating
              ? { imdb: { rating: show.rating, votes: show.vote_count || 0 } }
              : {},
            popularity_score: show.vote_count || 0,
            vote_count: show.vote_count || 0,
            seasons_count: show.seasons?.length || 0,
            episodes_count: 0,
            network_or_studio: show.network,
            genres: show.genres || [],
            directors: show.directors || [],
            top_cast: show.top_cast || [],
            streaming_providers: show.streaming_providers || [],
            imdb_id: show.imdb_id,
            tmdb_id: show.tmdb_id,
            tvmaze_id: show.tvmaze_id,
            p2p_max_seeds: 0,
            has_media: show.has_media,
            media_sources: show.media_sources,
            sources_count: show.sources_count,
            trailer_url: show.trailer_url,
            content_rating: show.content_rating,
            external_identifiers: [],
            provenance: [],
            credits: [],
            availabilities: [],
            explicit_relations: [],
            similar_works: [],
            calendar_events: [],
          });
          setSynopsisLang("pt");
          setActiveBottomTab("similar");
        }
      })
      .finally(() => {
        if (!signal.aborted) setLoadingDossier(false);
      });

    return () => {
      dossierAbortRef.current.abort();
      seasonAbortRef.current.abort();
    };
  }, [currentTarget, hydrateFromDossier, show]);

  // On-demand season loader for >300 episode series (DEC-002)
  const handleSelectSeason = useCallback(
    async (seasonNum: number, forceHydrate = false) => {
      setActiveSeasonNum(seasonNum);
      setEpisodeFilterQuery("");
      if (!dossier) return;
      if (seasonsMap[seasonNum] && !forceHydrate) return;

      const workKey = dossier.imdb_id || dossier.id;
      const signal = seasonAbortRef.current.nextSignal();
      if (forceHydrate) setHydratingSeason(true);
      else setLoadingSeason(true);

      try {
        const res = await api.explore.getWorkSeasonEpisodes(workKey, seasonNum, forceHydrate, {
          signal,
        });
        setSeasonsMap((prev) => ({
          ...prev,
          [seasonNum]: res.season,
        }));
        if (res.seasons_meta) {
          setSeasonsMeta(res.seasons_meta);
        }
        if (forceHydrate) {
          showToast(`Temporada ${seasonNum} hidratada com sucesso!`, "success");
        }
      } catch (err) {
        if (!isAbortError(err)) {
          showToast(`Erro ao carregar Temporada ${seasonNum}`, "error");
        }
      } finally {
        if (!signal.aborted) {
          setLoadingSeason(false);
          setHydratingSeason(false);
        }
      }
    },
    [dossier, seasonsMap, showToast]
  );

  if (!show) return null;

  const effectiveImdb = dossier?.imdb_id || show.imdb_id || null;
  const userState = getUserState(effectiveImdb);
  const refreshing = isRefreshing(effectiveImdb, dossier?.id || show.id);

  const unifiedForActions: UnifiedShow = {
    id: dossier?.id || show.id,
    tmdb_id: dossier?.tmdb_id || show.tmdb_id,
    tvmaze_id: dossier?.tvmaze_id || show.tvmaze_id,
    imdb_id: effectiveImdb || undefined,
    title: dossier?.title || show.title,
    original_title: dossier?.original_title || show.original_title,
    overview: dossier?.overview || show.overview || "",
    poster_url: dossier?.poster_url || show.poster_url,
    backdrop_url: dossier?.backdrop_url || show.backdrop_url,
    rating: dossier?.canonical_rating ?? show.rating,
    vote_count: dossier?.vote_count ?? show.vote_count,
    genres: dossier?.genres || show.genres || [],
    first_air_date: dossier?.release_date || show.first_air_date,
    status: dossier?.status || show.status,
    network: dossier?.network_or_studio || show.network,
    streaming_providers: dossier?.streaming_providers || show.streaming_providers,
    has_media: dossier?.has_media ?? show.has_media,
    media_sources: dossier?.media_sources || show.media_sources,
    sources_count: dossier?.sources_count ?? show.sources_count,
    source_provider: dossier?.rating_source || show.source_provider || "imdb",
    seasons: [],
  };

  const isSeries =
    seasonsMeta.length > 0 ||
    dossier?.work_type === "tv_show" ||
    dossier?.work_type === "mini_series";

  const synPt = dossier?.synopsis_ptbr?.trim() || "";
  const synEn = dossier?.synopsis_en?.trim() || "";
  const fallbackOverview = dossier?.overview?.trim() || show.overview?.trim() || "";
  const hasBothLangs = Boolean(synPt && synEn);
  const onlyEnAvailable = Boolean(!synPt && (synEn || fallbackOverview));
  const ptbrMarkedUnavailable = isPtbrUnavailableInSession(effectiveImdb);

  const displayedSynopsis =
    synopsisLang === "pt"
      ? synPt || synEn || fallbackOverview
      : synEn || fallbackOverview || synPt;

  const handleSwitchSynopsisLang = async (target: "pt" | "en") => {
    setSynopsisLang(target);
    if (target === "pt" && !synPt && !ptbrMarkedUnavailable && dossier) {
      setFetchingPtbr(true);
      const res = await fetchPtbrSynopsis(dossier.imdb_id || dossier.id, effectiveImdb);
      setFetchingPtbr(false);
      if (res.found && res.synopsis_ptbr) {
        setDossier((prev) =>
          prev
            ? {
                ...prev,
                synopsis_ptbr: res.synopsis_ptbr,
                overview: res.synopsis_ptbr || prev.overview,
              }
            : prev
        );
      }
    }
  };

  const handleHeaderRefresh = async () => {
    const targetId = effectiveImdb || dossier?.id || show.id;
    const res = await triggerDeepRefresh(targetId, effectiveImdb, {
      force: false,
      title: unifiedForActions.title,
    });
    if (res?.dossier) {
      hydrateFromDossier(res.dossier);
    }
  };

  const handleToggleFavorite = async () => {
    if (!effectiveImdb) return;
    const next = await mutateWorkState(effectiveImdb, {
      is_favorite: !userState.is_favorite,
      title: unifiedForActions.title,
    });
    if (next) {
      showToast(
        next.is_favorite ? "Adicionado aos Favoritos!" : "Removido dos Favoritos",
        "success"
      );
    }
  };

  const handleToggleLibrary = async () => {
    if (!effectiveImdb) return;
    const next = await mutateWorkState(effectiveImdb, {
      in_library: !userState.in_library,
      title: unifiedForActions.title,
    });
    if (next) {
      showToast(
        next.in_library ? "Incluído na Minha Lista!" : "Removido da Minha Lista",
        "success"
      );
    }
  };

  const handleChangeStatus = async (newStatus: UserWorkStatus, markAllEps?: boolean) => {
    if (!effectiveImdb) return;
    const next = await mutateWorkState(effectiveImdb, {
      user_status: newStatus,
      mark_all_episodes: markAllEps,
      title: unifiedForActions.title,
    });
    if (next && markAllEps !== undefined) {
      // Update local episode checkmarks immediately
      setSeasonsMap((prev) => {
        const copy: Record<number, DossierSeason> = {};
        Object.entries(prev).forEach(([k, sObj]) => {
          copy[Number(k)] = {
            ...sObj,
            watched_count: markAllEps ? sObj.episode_count : 0,
            episodes: sObj.episodes.map((ep) => ({ ...ep, is_watched: markAllEps })),
          };
        });
        return copy;
      });
      setSeasonsMeta((prev) =>
        prev.map((m) => ({
          ...m,
          watched_count: markAllEps ? m.episode_count : 0,
        }))
      );
    }
  };

  const handleToggleEpisode = async (seasonNum: number, episodeNum: number, currentWatched?: boolean) => {
    if (!effectiveImdb) return;
    const optimisticNext = !currentWatched;

    setSeasonsMap((prev) => {
      const sObj = prev[seasonNum];
      if (!sObj) return prev;
      const updatedEps = sObj.episodes.map((ep) =>
        ep.episode_number === episodeNum ? { ...ep, is_watched: optimisticNext } : ep
      );
      const wCount = updatedEps.filter((e) => e.is_watched).length;
      return {
        ...prev,
        [seasonNum]: { ...sObj, watched_count: wCount, episodes: updatedEps },
      };
    });
    setSeasonsMeta((prev) =>
      prev.map((m) =>
        m.season_number === seasonNum
          ? {
              ...m,
              watched_count: Math.max(0, m.watched_count + (optimisticNext ? 1 : -1)),
            }
          : m
      )
    );

    try {
      await api.watches.toggleEpisodeByImdb(effectiveImdb, seasonNum, episodeNum, optimisticNext);
    } catch {
      showToast("Erro ao atualizar episódio", "error");
    }
  };

  const handleWatchAllSeason = async (season: DossierSeason) => {
    if (!effectiveImdb) return;
    const allWatched =
      season.episodes.length > 0 && season.episodes.every((ep) => Boolean(ep.is_watched));
    const nextWatched = !allWatched;

    try {
      await api.watches.watchSeasonByImdb(effectiveImdb, season.season_number, nextWatched);
      setSeasonsMap((prev) => ({
        ...prev,
        [season.season_number]: {
          ...season,
          watched_count: nextWatched ? season.episode_count : 0,
          episodes: season.episodes.map((ep) => ({ ...ep, is_watched: nextWatched })),
        },
      }));
      setSeasonsMeta((prev) =>
        prev.map((m) =>
          m.season_number === season.season_number
            ? { ...m, watched_count: nextWatched ? m.episode_count : 0 }
            : m
        )
      );
      showToast(
        nextWatched
          ? `Temporada ${season.season_number} marcada como assistida!`
          : `Temporada ${season.season_number} desmarcada`,
        "success"
      );
    } catch {
      showToast("Erro ao atualizar temporada", "error");
    }
  };

  const handleNavigateSimilar = (item: { id: number; imdb_id?: string | null; title: string }) => {
    if (currentTarget) {
      setHistoryStack((prev) => [...prev.slice(-4), currentTarget]);
    }
    setCurrentTarget({
      id: item.imdb_id || item.id,
      imdb_id: item.imdb_id,
      title: item.title,
    });
  };

  const handleGoBackSimilar = () => {
    if (historyStack.length === 0) return;
    const prevTarget = historyStack[historyStack.length - 1];
    setHistoryStack((prev) => prev.slice(0, -1));
    setCurrentTarget(prevTarget);
  };

  const releaseLabel = formatReleaseMonthYear(dossier?.release_date || show.first_air_date, dossier?.release_year);
  const votesLabel = formatVotesPtBr(dossier?.vote_count ?? show.vote_count);
  const trailerUrl = dossier?.trailer_url || show.trailer_url || null;
  const youtubeEmbed = extractYouTubeEmbedUrl(trailerUrl);

  const directors = useMemo(() => {
    const fromCredits = (dossier?.credits || []).filter((c) => c.role_type === "director").map((c) => c.name);
    return fromCredits.length > 0 ? fromCredits : dossier?.directors || show.directors || [];
  }, [dossier, show.directors]);

  const creators = useMemo(
    () => (dossier?.credits || []).filter((c) => c.role_type === "creator").map((c) => c.name),
    [dossier]
  );

  const castCredits = useMemo(() => {
    const actors = (dossier?.credits || []).filter((c) => c.role_type === "actor");
    if (actors.length > 0) return actors;
    return (dossier?.top_cast || show.top_cast || []).map((nm, i) => ({
      person_id: i + 100,
      name: nm,
      role_type: "actor",
      character_name: null,
      department: "Acting",
    }));
  }, [dossier, show.top_cast]);

  const visibleCast = expandAllCast ? castCredits : castCredits.slice(0, 6);
  const hiddenCastCount = Math.max(0, castCredits.length - visibleCast.length);

  const officialProviders = useMemo(
    () =>
      Array.from(
        new Set(
          dossier?.streaming_providers && dossier.streaming_providers.length > 0
            ? dossier.streaming_providers
            : show.streaming_providers || []
        )
      ),
    [dossier, show.streaming_providers]
  );

  const indexedMediaSources = useMemo(
    () =>
      dossier?.media_sources && dossier.media_sources.length > 0
        ? dossier.media_sources
        : show.media_sources || (show.eztv_available ? ["eztv"] : []),
    [dossier, show.media_sources, show.eztv_available]
  );

  const totalEpisodesAll = useMemo(
    () => seasonsMeta.reduce((acc, s) => acc + s.episode_count, 0),
    [seasonsMeta]
  );
  const totalWatchedAll = useMemo(
    () => seasonsMeta.reduce((acc, s) => acc + s.watched_count, 0),
    [seasonsMeta]
  );
  const progressPct =
    totalEpisodesAll > 0 ? Math.min(100, Math.round((totalWatchedAll / totalEpisodesAll) * 100)) : 0;

  const activeSeasonObj = seasonsMap[activeSeasonNum];
  const filteredEpisodes = useMemo(() => {
    const eps = activeSeasonObj?.episodes || [];
    const q = episodeFilterQuery.trim().toLowerCase();
    if (!q) return eps;
    return eps.filter(
      (ep) =>
        String(ep.episode_number).includes(q) ||
        ep.title.toLowerCase().includes(q) ||
        (ep.overview || "").toLowerCase().includes(q)
    );
  }, [activeSeasonObj, episodeFilterQuery]);

  return (
    <div
      onClick={onClose}
      className="fixed inset-0 z-50 flex items-center justify-center p-2 sm:p-5 bg-black/85 backdrop-blur-md overflow-y-auto"
    >
      <div
        onClick={(e) => e.stopPropagation()}
        role="dialog"
        aria-modal="true"
        aria-label={`Dossiê estendido de ${unifiedForActions.title}`}
        className="relative w-full max-w-5xl bg-surface rounded-2xl border border-white/15 shadow-2xl overflow-hidden my-auto max-h-[94vh] flex flex-col"
      >
        {/* Top Floating Controls: Back (Similar Stack), Direct Refresh (6D), 3-Dots (⋮), Close */}
        <div className="absolute top-3 inset-x-3 z-30 flex items-center justify-between pointer-events-none">
          <div className="pointer-events-auto">
            {historyStack.length > 0 && (
              <button
                type="button"
                onClick={handleGoBackSimilar}
                className="min-h-[38px] px-3 rounded-full bg-black/75 hover:bg-black/95 border border-white/20 text-xs font-bold text-slate-100 flex items-center gap-1.5 backdrop-blur-md cursor-pointer shadow-lg"
              >
                <ArrowLeft className="w-3.5 h-3.5 text-brand-red" />
                <span className="max-w-[180px] truncate">
                  Voltar: {historyStack[historyStack.length - 1].title}
                </span>
              </button>
            )}
          </div>

          <div className="pointer-events-auto flex items-center gap-2">
            <button
              type="button"
              disabled={refreshing}
              onClick={handleHeaderRefresh}
              title="Atualizar capa, sinopse, dados e fontes (Smart Upgrade)"
              aria-label="Atualizar capa, sinopse, dados e fontes"
              className="min-w-[38px] min-h-[38px] px-2.5 rounded-full bg-black/75 hover:bg-amber-500/30 border border-white/20 hover:border-amber-400/50 text-slate-200 hover:text-amber-200 flex items-center gap-1.5 text-xs font-bold backdrop-blur-md transition-colors cursor-pointer disabled:opacity-60"
            >
              <RefreshCw className={`w-4 h-4 ${refreshing ? "animate-spin text-amber-300" : ""}`} />
              <span className="hidden sm:inline">{refreshing ? "Atualizando..." : "Atualizar"}</span>
            </button>

            <TitleQuickActionsMenu
              show={unifiedForActions}
              onOpenTorrents={(s) => onOpenTorrents(s, "ALL")}
              onAddToCollection={onAddToCollection}
              onRefreshed={(d) => {
                if (d) hydrateFromDossier(d);
              }}
              includeForceRefresh
              align="right"
              direction="down"
              compact
            />

            <button
              type="button"
              onClick={onClose}
              aria-label="Fechar modal"
              className="min-w-[38px] min-h-[38px] rounded-full bg-black/75 hover:bg-brand-red border border-white/20 text-slate-200 hover:text-white flex items-center justify-center backdrop-blur-md transition-colors cursor-pointer"
            >
              <X className="w-5 h-5" />
            </button>
          </div>
        </div>

        {/* Scrollable Modal Container (10B-Adaptive) */}
        <div className="overflow-y-auto flex-1">
          {/* Compact Cinematic Backdrop Banner */}
          <div className="relative h-40 sm:h-52 w-full bg-surface-elevated overflow-hidden">
            {(unifiedForActions.backdrop_url || unifiedForActions.poster_url) && (
              <img
                src={unifiedForActions.backdrop_url || unifiedForActions.poster_url}
                alt={unifiedForActions.title}
                className="w-full h-full object-cover object-top filter brightness-[0.55] blur-[1px] sm:blur-0"
              />
            )}
            <div className="absolute inset-0 bg-gradient-to-t from-surface via-surface/70 to-black/30" />
          </div>

          {/* Primary Overview Grid (Immediate 2-Column Desktop / 1-Column Mobile) */}
          <div className="px-4 sm:px-6 -mt-20 sm:-mt-24 relative z-10 pb-6 space-y-5">
            <div className="flex flex-col sm:flex-row gap-5 items-start">
              {/* Left: 2:3 Vertical Poster */}
              <div className="w-28 sm:w-40 shrink-0 rounded-xl overflow-hidden border-2 border-white/15 shadow-2xl bg-surface-elevated aspect-[2/3]">
                {unifiedForActions.poster_url ? (
                  <img
                    src={unifiedForActions.poster_url}
                    alt={unifiedForActions.title}
                    className="w-full h-full object-cover"
                  />
                ) : (
                  <div className="w-full h-full flex flex-col items-center justify-center p-3 text-center text-xs font-bold text-slate-300">
                    <Film className="w-6 h-6 text-slate-500 mb-1" />
                    <span>Sem Capa</span>
                  </div>
                )}
              </div>

              {/* Right: Title, Technical Specs, Ratings/Votes & Personal/Media Controls */}
              <div className="flex-1 min-w-0 space-y-3 pt-1 sm:pt-6">
                {/* Format + Status + Ratings Row */}
                <div className="flex flex-wrap items-center gap-2 text-xs">
                  <span className="px-2.5 py-0.5 rounded-md bg-brand-red text-white font-black uppercase tracking-wider text-[11px]">
                    {WORK_TYPE_LABELS[dossier?.work_type || ""] ||
                      (isSeries ? "Série de TV" : "Filme")}
                  </span>

                  <StatusBadge status={unifiedForActions.status} />

                  {unifiedForActions.rating > 0 &&
                    (effectiveImdb ? (
                      <a
                        href={`https://www.imdb.com/title/${encodeURIComponent(effectiveImdb)}/`}
                        target="_blank"
                        rel="noopener noreferrer"
                        title="Abrir página oficial no IMDb"
                        className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full bg-yellow-500/20 hover:bg-yellow-500/30 text-yellow-200 font-extrabold border border-yellow-400/40 transition-colors"
                      >
                        <Star className="w-3.5 h-3.5 fill-yellow-400 text-yellow-400" />
                        <span>{unifiedForActions.rating.toFixed(1)}</span>
                        {votesLabel && (
                          <span className="text-[11px] font-semibold text-yellow-100/80">
                            ({votesLabel})
                          </span>
                        )}
                        <ExternalLink className="w-3 h-3 opacity-75" />
                      </a>
                    ) : (
                      <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full bg-yellow-500/20 text-yellow-200 font-extrabold border border-yellow-400/40">
                        <Star className="w-3.5 h-3.5 fill-yellow-400 text-yellow-400" />
                        <span>{unifiedForActions.rating.toFixed(1)}</span>
                      </span>
                    ))}

                  {Object.entries(dossier?.ratings_breakdown || {})
                    .filter(([src]) => src.toLowerCase() !== "imdb")
                    .map(([src, val]) => (
                      <span
                        key={src}
                        className="inline-flex items-center gap-1 px-2 py-0.5 rounded-md bg-surface-elevated border border-white/15 text-slate-200 font-bold"
                      >
                        <Award className="w-3 h-3 text-amber-400" />
                        {val.rating.toFixed(1)}{" "}
                        <span className="uppercase text-[10px] text-slate-400">{src}</span>
                      </span>
                    ))}
                </div>

                {/* Title & Original Title */}
                <div>
                  <h2 className="text-2xl sm:text-3xl font-black text-white leading-tight">
                    {unifiedForActions.title}
                  </h2>
                  {unifiedForActions.original_title &&
                    unifiedForActions.original_title.toLowerCase() !==
                      unifiedForActions.title.toLowerCase() && (
                      <p className="text-xs sm:text-sm text-slate-300 italic mt-0.5">
                        Título original: {unifiedForActions.original_title}
                      </p>
                    )}
                  {dossier?.tagline && (
                    <p className="text-xs text-amber-200/90 font-medium mt-1">
                      &ldquo;{dossier.tagline}&rdquo;
                    </p>
                  )}
                </div>

                {/* Technical Specs Bar: Month/Year, Runtime, Content Rating, Country/Lang, Network */}
                <div className="flex flex-wrap items-center gap-x-3.5 gap-y-1.5 text-xs text-slate-200">
                  {releaseLabel && (
                    <span className="inline-flex items-center gap-1 font-semibold">
                      <Calendar className="w-3.5 h-3.5 text-brand-red" />
                      {releaseLabel}
                    </span>
                  )}
                  {(dossier?.runtime_minutes || show.runtime_minutes) && (
                    <span className="inline-flex items-center gap-1">
                      <Clock className="w-3.5 h-3.5 text-sky-400" />
                      {dossier?.runtime_minutes || show.runtime_minutes} min
                    </span>
                  )}
                  {(dossier?.content_rating || show.content_rating) && (
                    <span className="px-1.5 py-0.5 rounded border border-white/25 bg-white/5 text-[11px] font-extrabold text-white">
                      {dossier?.content_rating || show.content_rating}
                    </span>
                  )}
                  {dossier?.origin_country && (
                    <span className="inline-flex items-center gap-1">
                      <Globe className="w-3.5 h-3.5 text-emerald-400" />
                      {dossier.origin_country}
                      {dossier.original_language
                        ? ` (${dossier.original_language.toUpperCase()})`
                        : ""}
                    </span>
                  )}
                  {unifiedForActions.network && (
                    <span className="inline-flex items-center gap-1 text-slate-300">
                      <Tv className="w-3.5 h-3.5 text-purple-400" />
                      {unifiedForActions.network}
                    </span>
                  )}
                  {isSeries && totalEpisodesAll > 0 && (
                    <span className="text-slate-300 font-semibold">
                      {seasonsMeta.length} temp • {totalEpisodesAll} ep
                    </span>
                  )}
                </div>

                {/* Primary Actions + 3 Independent Personal Controls (5A + 6B + 8B) */}
                <div className="flex flex-wrap items-center gap-2 pt-1">
                  {effectiveImdb && (
                    <button
                      type="button"
                      onClick={() => onOpenTorrents(unifiedForActions, "ALL")}
                      className="min-h-[40px] px-4 rounded-xl bg-brand-red hover:bg-brand-redHover text-white font-bold text-xs sm:text-sm flex items-center gap-2 shadow-cinema-glow transition-all cursor-pointer"
                    >
                      <Magnet className="w-4 h-4" />
                      <span>
                        Fontes &amp; Torrents
                        {indexedMediaSources.length > 0
                          ? ` (${indexedMediaSources.length})`
                          : ""}
                      </span>
                    </button>
                  )}

                  {trailerUrl &&
                    (youtubeEmbed ? (
                      <button
                        type="button"
                        onClick={() => setShowYoutubePlayer((prev) => !prev)}
                        className={`min-h-[40px] px-3.5 rounded-xl border text-xs font-bold flex items-center gap-1.5 transition-colors cursor-pointer ${
                          showYoutubePlayer
                            ? "bg-rose-600/30 border-rose-400 text-rose-100"
                            : "bg-surface-elevated hover:bg-white/10 border-white/20 text-white"
                        }`}
                      >
                        <Play className="w-3.5 h-3.5 fill-current text-rose-400" />
                        <span>{showYoutubePlayer ? "Fechar Trailer" : "Assistir Trailer"}</span>
                      </button>
                    ) : (
                      <a
                        href={trailerUrl}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="min-h-[40px] px-3.5 rounded-xl bg-surface-elevated hover:bg-white/10 border border-white/20 text-white text-xs font-bold inline-flex items-center gap-1.5 transition-colors"
                      >
                        <Play className="w-3.5 h-3.5 fill-current text-amber-400" />
                        <span>Ver Trailer (Externo)</span>
                        <ExternalLink className="w-3 h-3 opacity-75" />
                      </a>
                    ))}

                  {/* 1. Favorite Control */}
                  <button
                    type="button"
                    onClick={handleToggleFavorite}
                    className={`min-h-[40px] px-3 rounded-xl border text-xs font-bold flex items-center gap-1.5 transition-colors cursor-pointer ${
                      userState.is_favorite
                        ? "bg-rose-950/70 border-rose-500/60 text-rose-200"
                        : "bg-surface-elevated hover:bg-white/10 border-white/15 text-slate-200"
                    }`}
                  >
                    <Heart
                      className={`w-4 h-4 ${
                        userState.is_favorite ? "fill-rose-400 text-rose-400" : ""
                      }`}
                    />
                    <span>{userState.is_favorite ? "Favorito" : "Favoritar"}</span>
                  </button>

                  {/* 2. Library Inclusion Control */}
                  <button
                    type="button"
                    onClick={handleToggleLibrary}
                    className={`min-h-[40px] px-3 rounded-xl border text-xs font-bold flex items-center gap-1.5 transition-colors cursor-pointer ${
                      userState.in_library
                        ? "bg-emerald-950/70 border-emerald-500/60 text-emerald-200"
                        : "bg-surface-elevated hover:bg-white/10 border-white/15 text-slate-200"
                    }`}
                  >
                    {userState.in_library ? (
                      <Check className="w-4 h-4 text-emerald-400" />
                    ) : (
                      <Bookmark className="w-4 h-4" />
                    )}
                    <span>{userState.in_library ? "Na Biblioteca" : "+ Biblioteca"}</span>
                  </button>

                  {/* 3. Watch Status Control (Binary quick button for Movies / Select + Batch for Series) */}
                  {!isSeries ? (
                    <button
                      type="button"
                      onClick={() =>
                        handleChangeStatus(
                          userState.user_status === "completed"
                            ? userState.in_library
                              ? "plan_to_watch"
                              : "unwatched"
                            : "completed"
                        )
                      }
                      className={`min-h-[40px] px-3 rounded-xl border text-xs font-bold flex items-center gap-1.5 transition-colors cursor-pointer ${
                        userState.user_status === "completed"
                          ? "bg-cyan-950/70 border-cyan-400/60 text-cyan-200"
                          : "bg-surface-elevated hover:bg-white/10 border-white/15 text-slate-200"
                      }`}
                    >
                      <CheckCircle2
                        className={`w-4 h-4 ${
                          userState.user_status === "completed" ? "text-cyan-400" : ""
                        }`}
                      />
                      <span>
                        {userState.user_status === "completed" ? "Assistido" : "Não Assistido"}
                      </span>
                    </button>
                  ) : (
                    <select
                      aria-label="Status de visualização da série"
                      value={userState.user_status}
                      onChange={(e) => {
                        const val = e.target.value as UserWorkStatus;
                        if (val === "completed") {
                          const markAll = window.confirm(
                            "Deseja marcar também todos os episódios desta série como assistidos?"
                          );
                          handleChangeStatus(val, markAll ? true : undefined);
                        } else if (val === "unwatched") {
                          handleChangeStatus("unwatched", false);
                        } else {
                          handleChangeStatus(val);
                        }
                      }}
                      className="min-h-[40px] px-3 rounded-xl bg-surface-elevated border border-white/20 text-xs font-bold text-slate-100 focus:outline-none focus:border-brand-red cursor-pointer"
                    >
                      <option value="unwatched">Status: Não Assistido</option>
                      <option value="plan_to_watch">Status: Quero Ver</option>
                      <option value="watching">Status: Assistindo</option>
                      <option value="completed">Status: Assistido</option>
                      <option value="paused">Status: Pausado</option>
                      <option value="abandoned">Status: Abandonado</option>
                    </select>
                  )}
                </div>
              </div>
            </div>

            {/* Inline Conditional YouTube Player (8B) */}
            {showYoutubePlayer && youtubeEmbed && (
              <div className="rounded-2xl overflow-hidden border border-white/15 bg-black aspect-video w-full max-w-3xl mx-auto shadow-2xl">
                <iframe
                  src={youtubeEmbed}
                  title={`Trailer de ${unifiedForActions.title}`}
                  allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture"
                  allowFullScreen
                  className="w-full h-full border-0"
                />
              </div>
            )}

            {/* Bilingual Synopsis + PT-BR / EN-US Toggle (DEC-006) */}
            <div className="p-4 rounded-2xl bg-surface-elevated/60 border border-white/10 space-y-2">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <h3 className="text-xs font-extrabold uppercase tracking-wider text-slate-300">
                    Sinopse
                  </h3>
                  {onlyEnAvailable && (
                    <span className="px-2 py-0.5 rounded bg-amber-500/15 border border-amber-400/30 text-[10px] font-bold text-amber-200">
                      Disponível apenas em EN
                    </span>
                  )}
                </div>

                <div className="flex items-center gap-1.5">
                  <Languages className="w-3.5 h-3.5 text-slate-400" />
                  <div className="inline-flex rounded-lg bg-canvas p-0.5 border border-white/10">
                    <button
                      type="button"
                      disabled={fetchingPtbr}
                      onClick={() => handleSwitchSynopsisLang("pt")}
                      title={
                        synPt
                          ? "Exibir sinopse em Português"
                          : "Clique para buscar sinopse em Português (JIT)"
                      }
                      className={`px-2.5 py-1 rounded-md text-[11px] font-bold transition-colors cursor-pointer ${
                        synopsisLang === "pt" && synPt
                          ? "bg-brand-red text-white"
                          : "text-slate-300 hover:text-white"
                      }`}
                    >
                      {fetchingPtbr ? "Buscando PT..." : synPt ? "PT-BR" : "Buscar PT-BR"}
                    </button>
                    <button
                      type="button"
                      onClick={() => handleSwitchSynopsisLang("en")}
                      disabled={!synEn && !onlyEnAvailable && !hasBothLangs}
                      className={`px-2.5 py-1 rounded-md text-[11px] font-bold transition-colors cursor-pointer disabled:opacity-40 ${
                        synopsisLang === "en" || (!synPt && onlyEnAvailable)
                          ? "bg-sky-600 text-white"
                          : "text-slate-300 hover:text-white"
                      }`}
                    >
                      EN-US
                    </button>
                  </div>
                </div>
              </div>

              {loadingDossier && !displayedSynopsis ? (
                <p className="text-sm text-slate-400 animate-pulse">Carregando sinopse...</p>
              ) : (
                <p className="text-sm text-slate-200 leading-relaxed">
                  {displayedSynopsis ||
                    "Nenhuma sinopse catalogada ainda. Use o botão Atualizar acima para buscar no TMDB / IMDb."}
                </p>
              )}
            </div>

            {/* 2-Column Metadata Grid: Categories + Official Streams vs P2P/SMB | Director & Cast (7A + 8D + 9B) */}
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
              {/* Left Box: Categories & Separated Official Streams vs Indexed P2P/SMB Sources */}
              <div className="p-4 rounded-2xl bg-surface-elevated/45 border border-white/10 space-y-3">
                {unifiedForActions.genres.length > 0 && (
                  <div className="space-y-1.5">
                    <span className="text-[11px] font-extrabold uppercase tracking-wider text-slate-400 block">
                      Categorias
                    </span>
                    <div className="flex flex-wrap gap-1.5">
                      {unifiedForActions.genres.map((g) => (
                        <button
                          key={g}
                          type="button"
                          onClick={() => {
                            onClose();
                            onFilterCatalog({ genresAny: [g] }, `Categoria: ${g}`);
                          }}
                          title={`Filtrar Catálogo por ${g}`}
                          className="px-2.5 py-1 rounded-lg bg-canvas hover:bg-brand-red/25 border border-white/15 hover:border-brand-red text-xs font-semibold text-slate-200 hover:text-white transition-colors cursor-pointer"
                        >
                          {g}
                        </button>
                      ))}
                    </div>
                  </div>
                )}

                {/* Band 1: Official Streaming Platforms */}
                <div className="space-y-1.5 pt-2 border-t border-white/10">
                  <span className="text-[11px] font-extrabold uppercase tracking-wider text-slate-400 block">
                    Onde Assistir (Streams Oficiais)
                  </span>
                  {officialProviders.length > 0 ? (
                    <div className="flex flex-wrap gap-1.5">
                      {officialProviders.map((prov) => (
                        <ProviderBadge
                          key={prov}
                          provider={prov}
                          onClick={() => {
                            onClose();
                            onFilterCatalog({ selectedProviders: [prov] }, `Provedor: ${prov}`);
                          }}
                          title={`Filtrar Catálogo por ${prov}`}
                        />
                      ))}
                    </div>
                  ) : (
                    <p className="text-xs text-slate-400">
                      Nenhum serviço de assinatura mapeado para esta obra.
                    </p>
                  )}
                </div>

                {/* Band 2: Indexed P2P / SMB Media Sources */}
                <div className="space-y-1.5 pt-2 border-t border-white/10">
                  <span className="text-[11px] font-extrabold uppercase tracking-wider text-slate-400 block">
                    Fontes de Mídia Indexadas (P2P / SMB)
                  </span>
                  <div className="flex flex-wrap items-center gap-2">
                    {indexedMediaSources.length > 0 ? (
                      <MediaBadge
                        sources={indexedMediaSources}
                        onClick={() => onOpenTorrents(unifiedForActions, "ALL")}
                        title="Clique para inspecionar releases nas fontes indexadas"
                      />
                    ) : (
                      <span className="text-xs text-slate-400">
                        Sem releases em cache local •
                      </span>
                    )}
                    {effectiveImdb && (
                      <button
                        type="button"
                        onClick={() => onOpenTorrents(unifiedForActions, "ALL")}
                        className="text-xs font-bold text-emerald-300 hover:text-emerald-200 underline underline-offset-2 cursor-pointer"
                      >
                        Consultar todas as fontes ao vivo
                      </button>
                    )}
                  </div>
                </div>
              </div>

              {/* Right Box: Directors, Creators & Principal Cast (Top 6 + Expand) */}
              <div className="p-4 rounded-2xl bg-surface-elevated/45 border border-white/10 space-y-3">
                {(directors.length > 0 || creators.length > 0) && (
                  <div className="space-y-1.5">
                    <span className="text-[11px] font-extrabold uppercase tracking-wider text-slate-400 block">
                      {directors.length > 0 ? "Direção" : "Criação / Roteiro"}
                    </span>
                    <div className="flex flex-wrap gap-1.5">
                      {directors.map((d) => (
                        <button
                          key={`dir-${d}`}
                          type="button"
                          onClick={() => {
                            onClose();
                            onFilterCatalog(
                              { personFilter: d, roleFilter: "director" },
                              `Direção: ${d}`
                            );
                          }}
                          title={`Ver filmografia de ${d} no Catálogo`}
                          className="px-2.5 py-1 rounded-lg bg-amber-500/15 hover:bg-amber-500/30 border border-amber-400/30 text-amber-100 text-xs font-bold cursor-pointer transition-colors"
                        >
                          {d}
                        </button>
                      ))}
                      {creators.map((c) => (
                        <button
                          key={`cr-${c}`}
                          type="button"
                          onClick={() => {
                            onClose();
                            onFilterCatalog(
                              { personFilter: c, roleFilter: "creator" },
                              `Criação: ${c}`
                            );
                          }}
                          title={`Ver obras criadas por ${c} no Catálogo`}
                          className="px-2.5 py-1 rounded-lg bg-purple-500/15 hover:bg-purple-500/30 border border-purple-400/30 text-purple-100 text-xs font-bold cursor-pointer transition-colors"
                        >
                          {c}
                        </button>
                      ))}
                    </div>
                  </div>
                )}

                <div
                  className={`space-y-1.5 ${
                    directors.length > 0 || creators.length > 0 ? "pt-2 border-t border-white/10" : ""
                  }`}
                >
                  <div className="flex items-center justify-between">
                    <span className="text-[11px] font-extrabold uppercase tracking-wider text-slate-400 flex items-center gap-1">
                      <Users className="w-3.5 h-3.5 text-sky-400" />
                      Elenco Principal
                    </span>
                    {castCredits.length > 6 && (
                      <button
                        type="button"
                        onClick={() => setExpandAllCast((p) => !p)}
                        className="text-[11px] font-bold text-sky-300 hover:text-white underline cursor-pointer"
                      >
                        {expandAllCast ? "Recolher" : `+${hiddenCastCount} ver todos`}
                      </button>
                    )}
                  </div>

                  {visibleCast.length > 0 ? (
                    <div className="flex flex-wrap gap-1.5">
                      {visibleCast.map((actor) => (
                        <button
                          key={`${actor.name}-${actor.person_id}`}
                          type="button"
                          onClick={() => {
                            onClose();
                            onFilterCatalog(
                              { personFilter: actor.name, roleFilter: "actor" },
                              `Elenco: ${actor.name}`
                            );
                          }}
                          title={
                            actor.character_name
                              ? `${actor.name} como ${actor.character_name} — clique para filtrar no Catálogo`
                              : `Filtrar obras com ${actor.name} no Catálogo`
                          }
                          className="px-2.5 py-1 rounded-lg bg-canvas hover:bg-sky-500/20 border border-white/15 hover:border-sky-400/50 text-xs font-semibold text-slate-100 transition-colors cursor-pointer"
                        >
                          <span>{actor.name}</span>
                          {expandAllCast && actor.character_name && (
                            <span className="text-[10px] text-slate-400 ml-1">
                              ({actor.character_name})
                            </span>
                          )}
                        </button>
                      ))}
                    </div>
                  ) : (
                    <p className="text-xs text-slate-400">
                      Elenco ainda não detalhado para este título.
                    </p>
                  )}
                </div>
              </div>
            </div>

            {/* Conditional Bottom Section: Tabs for Series (`Episódios` | `Similares & Proveniência`), Direct Similar/Provenance for Movies */}
            <div className="pt-2 space-y-4">
              {isSeries && seasonsMeta.length > 0 && (
                <div className="flex items-center justify-between border-b border-white/10 pb-2 gap-3 flex-wrap">
                  <div className="flex items-center gap-2">
                    <button
                      type="button"
                      onClick={() => setActiveBottomTab("episodes")}
                      className={`px-4 py-2 rounded-xl text-xs sm:text-sm font-extrabold transition-colors cursor-pointer ${
                        activeBottomTab === "episodes"
                          ? "bg-brand-red text-white shadow-cinema-glow"
                          : "bg-surface-elevated text-slate-300 hover:text-white"
                      }`}
                    >
                      Episódios ({totalWatchedAll}/{totalEpisodesAll})
                    </button>
                    <button
                      type="button"
                      onClick={() => setActiveBottomTab("similar")}
                      className={`px-4 py-2 rounded-xl text-xs sm:text-sm font-extrabold transition-colors cursor-pointer ${
                        activeBottomTab === "similar"
                          ? "bg-brand-red text-white shadow-cinema-glow"
                          : "bg-surface-elevated text-slate-300 hover:text-white"
                      }`}
                    >
                      Similares &amp; Proveniência ({(dossier?.similar_works || []).length})
                    </button>
                  </div>

                  {totalEpisodesAll > 0 && (
                    <div className="flex items-center gap-2 text-xs text-slate-300">
                      <div className="w-28 h-2 rounded-full bg-surface-elevated overflow-hidden border border-white/10">
                        <div
                          className="h-full bg-emerald-500 transition-all duration-300"
                          style={{ width: `${progressPct}%` }}
                        />
                      </div>
                      <span className="font-mono font-bold text-emerald-300">{progressPct}%</span>
                    </div>
                  )}
                </div>
              )}

              {/* Episodes Panel (Only when Series & `activeBottomTab === "episodes"`) */}
              {isSeries && seasonsMeta.length > 0 && activeBottomTab === "episodes" && (
                <div className="space-y-4">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex gap-1.5 overflow-x-auto no-scrollbar py-1">
                      {seasonsMeta.map((sm) => (
                        <button
                          key={sm.season_number}
                          type="button"
                          onClick={() => handleSelectSeason(sm.season_number, false)}
                          className={`px-3 py-1.5 rounded-xl text-xs font-bold whitespace-nowrap transition-all cursor-pointer border ${
                            activeSeasonNum === sm.season_number
                              ? "bg-white text-black border-white shadow"
                              : "bg-surface-elevated text-slate-300 border-white/10 hover:text-white"
                          }`}
                        >
                          T{sm.season_number}{" "}
                          <span className="opacity-70 font-mono">
                            ({sm.watched_count}/{sm.episode_count})
                          </span>
                        </button>
                      ))}
                    </div>

                    <div className="flex flex-wrap items-center gap-2">
                      {effectiveImdb && (
                        <button
                          type="button"
                          onClick={() => onOpenTorrents(unifiedForActions, activeSeasonNum)}
                          title={`Abrir torrents filtrados para a Temporada ${activeSeasonNum}`}
                          className="px-2.5 py-1.5 rounded-lg bg-emerald-500/15 hover:bg-emerald-500/25 border border-emerald-400/30 text-emerald-200 text-xs font-bold flex items-center gap-1.5 cursor-pointer"
                        >
                          <Download className="w-3.5 h-3.5" />
                          <span>Torrents T{activeSeasonNum}</span>
                        </button>
                      )}

                      <button
                        type="button"
                        disabled={hydratingSeason}
                        onClick={() => handleSelectSeason(activeSeasonNum, true)}
                        title="Buscar títulos reais, datas e sinopses para os episódios desta temporada"
                        className="px-2.5 py-1.5 rounded-lg bg-white/5 hover:bg-white/10 border border-white/10 text-slate-200 text-xs font-semibold flex items-center gap-1.5 cursor-pointer disabled:opacity-50"
                      >
                        <Sparkles
                          className={`w-3.5 h-3.5 text-amber-400 ${
                            hydratingSeason ? "animate-spin" : ""
                          }`}
                        />
                        <span>{hydratingSeason ? "Hidratando..." : "Hidratar T" + activeSeasonNum}</span>
                      </button>

                      {activeSeasonObj && activeSeasonObj.episodes.length > 0 && (
                        <button
                          type="button"
                          onClick={() => handleWatchAllSeason(activeSeasonObj)}
                          className="px-2.5 py-1.5 rounded-lg bg-white/5 hover:bg-emerald-500/20 border border-white/10 text-slate-200 hover:text-emerald-200 text-xs font-semibold flex items-center gap-1.5 cursor-pointer"
                        >
                          <CheckCheck className="w-3.5 h-3.5" />
                          <span>Marcar Temporada</span>
                        </button>
                      )}
                    </div>
                  </div>

                  {/* Quick Local Filter for >25 Episode Seasons (8D) */}
                  {(activeSeasonObj?.episodes.length || 0) > 25 && (
                    <div className="relative max-w-sm">
                      <Search className="w-3.5 h-3.5 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
                      <input
                        type="text"
                        value={episodeFilterQuery}
                        onChange={(e) => setEpisodeFilterQuery(e.target.value)}
                        placeholder="Filtrar episódio por número ou título..."
                        className="w-full pl-8 pr-3 py-1.5 rounded-xl bg-canvas border border-white/15 text-xs text-white focus:outline-none focus:border-brand-red"
                      />
                    </div>
                  )}

                  {loadingSeason || (loadingDossier && !activeSeasonObj) ? (
                    <div className="py-8 text-center text-slate-400 text-sm animate-pulse">
                      Carregando episódios da Temporada {activeSeasonNum}...
                    </div>
                  ) : filteredEpisodes.length > 0 ? (
                    <div className="space-y-2 max-h-[380px] overflow-y-auto pr-1">
                      {filteredEpisodes.map((ep) => (
                        <div
                          key={`${ep.season_number}-${ep.episode_number}`}
                          className={`flex items-start justify-between gap-3 p-3 rounded-xl border transition-colors ${
                            ep.is_watched
                              ? "bg-emerald-950/25 border-emerald-500/35 text-slate-200"
                              : "bg-surface-elevated/45 border-white/10 hover:border-white/20 text-slate-200"
                          }`}
                        >
                          <div className="flex items-start gap-3 flex-1 min-w-0">
                            <button
                              type="button"
                              onClick={() =>
                                handleToggleEpisode(
                                  ep.season_number,
                                  ep.episode_number,
                                  ep.is_watched
                                )
                              }
                              aria-label={
                                ep.is_watched
                                  ? `Desmarcar episódio ${ep.episode_number}`
                                  : `Marcar episódio ${ep.episode_number} como assistido`
                              }
                              className="mt-0.5 p-0.5 hover:scale-110 transition-transform cursor-pointer"
                            >
                              {ep.is_watched ? (
                                <CheckCircle2 className="w-5 h-5 text-emerald-400 fill-emerald-500/20" />
                              ) : (
                                <Circle className="w-5 h-5 text-slate-400 hover:text-white" />
                              )}
                            </button>

                            <div className="min-w-0 flex-1">
                              <div className="flex flex-wrap items-center gap-2">
                                <span className="text-xs font-mono font-bold text-slate-400">
                                  #{String(ep.episode_number).padStart(2, "0")}
                                </span>
                                <span className="text-sm font-bold text-white">
                                  {ep.title || `Episódio ${ep.episode_number}`}
                                </span>
                                {ep.rating && ep.rating > 0 ? (
                                  <span className="inline-flex items-center gap-0.5 text-[11px] font-bold text-yellow-300">
                                    <Star className="w-3 h-3 fill-yellow-400 text-yellow-400" />
                                    {ep.rating.toFixed(1)}
                                  </span>
                                ) : null}
                                {ep.is_available && (
                                  <span className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded text-[10px] font-bold bg-emerald-500/20 text-emerald-300 border border-emerald-500/30">
                                    <HardDrive className="w-2.5 h-2.5" />
                                    SMB
                                  </span>
                                )}
                              </div>
                              {ep.overview && (
                                <p className="text-xs text-slate-300 line-clamp-2 mt-1">
                                  {ep.overview}
                                </p>
                              )}
                            </div>
                          </div>

                          {ep.air_date && (
                            <span className="text-[11px] text-slate-400 font-mono shrink-0">
                              {ep.air_date}
                            </span>
                          )}
                        </div>
                      ))}
                    </div>
                  ) : (
                    <div className="py-6 text-center text-xs text-slate-400">
                      Nenhum episódio encontrado para este filtro.
                    </div>
                  )}
                </div>
              )}

              {/* Similar Works & Provenance Panel */}
              {(!isSeries || seasonsMeta.length === 0 || activeBottomTab === "similar") && (
                <div className="space-y-4">
                  {(dossier?.similar_works || []).length > 0 && (
                    <div className="space-y-2.5">
                      <h3 className="text-xs font-extrabold uppercase tracking-wider text-slate-300">
                        Títulos Similares Recomendados
                      </h3>
                      <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-6 gap-3">
                        {dossier!.similar_works.map((sim) => (
                          <button
                            key={sim.imdb_id || sim.id}
                            type="button"
                            onClick={() => handleNavigateSimilar(sim)}
                            className="group text-left rounded-xl overflow-hidden bg-surface-elevated border border-white/10 hover:border-brand-red/60 transition-all cursor-pointer flex flex-col"
                          >
                            <div className="relative aspect-[2/3] w-full bg-canvas overflow-hidden">
                              {sim.poster_url ? (
                                <img
                                  src={sim.poster_url}
                                  alt={sim.title}
                                  loading="lazy"
                                  className="w-full h-full object-cover group-hover:scale-105 transition-transform"
                                />
                              ) : (
                                <div className="w-full h-full flex items-center justify-center p-2 text-[11px] text-slate-400 text-center">
                                  {sim.title}
                                </div>
                              )}
                              {sim.canonical_rating > 0 && (
                                <span className="absolute top-1.5 right-1.5 px-1.5 py-0.5 rounded bg-black/80 text-yellow-300 text-[10px] font-bold flex items-center gap-0.5">
                                  <Star className="w-2.5 h-2.5 fill-yellow-400" />
                                  {sim.canonical_rating.toFixed(1)}
                                </span>
                              )}
                            </div>
                            <div className="p-2">
                              <div className="text-xs font-bold text-white line-clamp-1 group-hover:text-brand-red">
                                {sim.title}
                              </div>
                              <div className="text-[10px] text-slate-400">
                                {sim.release_year || ""}
                              </div>
                            </div>
                          </button>
                        ))}
                      </div>
                    </div>
                  )}

                  {/* Provenance & Technical Identifiers */}
                  <div className="p-3.5 rounded-xl bg-surface-elevated/40 border border-white/10 space-y-2">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="text-[11px] font-extrabold uppercase tracking-wider text-slate-400">
                        Proveniência de Dados &amp; Chaves Cruzadas
                      </span>
                      {dossier?.updated_at && (
                        <span className="text-[11px] text-slate-400 font-mono">
                          Atualizado: {String(dossier.updated_at).slice(0, 19).replace("T", " ")}
                        </span>
                      )}
                    </div>
                    <div className="flex flex-wrap gap-2 text-[11px]">
                      {(dossier?.external_identifiers || []).map((ext) => (
                        <span
                          key={`${ext.provider}-${ext.external_id}`}
                          className="px-2 py-0.5 rounded bg-canvas border border-white/10 text-slate-300 font-mono"
                        >
                          {ext.provider.toUpperCase()}: {ext.external_id}
                        </span>
                      ))}
                      {(dossier?.provenance || []).map((p, idx) => (
                        <span
                          key={`${p.source_provider}-${idx}`}
                          className="px-2 py-0.5 rounded bg-sky-950/40 border border-sky-500/25 text-sky-200"
                        >
                          {p.source_provider.toUpperCase()} ({p.field_name})
                        </span>
                      ))}
                    </div>
                  </div>
                </div>
              )}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
};
