import React, { useEffect, useRef, useState } from "react";
import {
  Bookmark,
  Check,
  CheckCircle2,
  FolderPlus,
  Heart,
  Magnet,
  MoreVertical,
  RefreshCw,
  Sparkles,
  X,
} from "lucide-react";
import { MediaWorkDossier, UnifiedShow } from "../types";
import { useTitlePatch } from "../context/TitlePatchContext";
import { useToast } from "../context/ToastContext";

interface TitleQuickActionsMenuProps {
  show: UnifiedShow;
  onOpenTorrents?: (show: UnifiedShow) => void;
  onAddToCollection?: (show: UnifiedShow) => void;
  onRefreshed?: (dossier: MediaWorkDossier | null) => void;
  includeForceRefresh?: boolean;
  align?: "right" | "left";
  direction?: "up" | "down";
  compact?: boolean;
}

export const TitleQuickActionsMenu: React.FC<TitleQuickActionsMenuProps> = ({
  show,
  onOpenTorrents,
  onAddToCollection,
  onRefreshed,
  includeForceRefresh = false,
  align = "right",
  direction = "up",
  compact = false,
}) => {
  const { showToast } = useToast();
  const {
    getUserState,
    isRefreshing,
    mutateWorkState,
    triggerDeepRefresh,
  } = useTitlePatch();
  const [open, setOpen] = useState(false);
  const rootRef = useRef<HTMLDivElement>(null);

  const userState = getUserState(show.imdb_id);
  const refreshing = isRefreshing(show.imdb_id, show.id);
  const isSaved = userState.in_library;
  const isFav = userState.is_favorite;
  const isWatched = userState.user_status === "completed";

  useEffect(() => {
    if (!open) return;
    const onDocClick = (e: MouseEvent) => {
      if (rootRef.current && !rootRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    };
    document.addEventListener("mousedown", onDocClick);
    return () => document.removeEventListener("mousedown", onDocClick);
  }, [open]);

  const handleToggleFavorite = async () => {
    if (!show.imdb_id) {
      showToast("Este item não possui IMDb ID para favoritar.", "info");
      return;
    }
    setOpen(false);
    const next = await mutateWorkState(show.imdb_id, {
      is_favorite: !isFav,
      title: show.title,
    });
    if (next) {
      showToast(
        next.is_favorite ? `"${show.title}" adicionado aos Favoritos!` : "Removido dos Favoritos",
        "success"
      );
    }
  };

  const handleToggleLibrary = async () => {
    if (!show.imdb_id) {
      showToast("Este item não possui IMDb ID canônico.", "info");
      return;
    }
    setOpen(false);
    const next = await mutateWorkState(show.imdb_id, {
      in_library: !isSaved,
      title: show.title,
    });
    if (next) {
      showToast(
        next.in_library
          ? `"${show.title}" incluído na Minha Lista!`
          : `"${show.title}" removido da Minha Lista`,
        "success"
      );
    }
  };

  const handleToggleWatched = async () => {
    if (!show.imdb_id) {
      showToast("Este item não possui IMDb ID canônico.", "info");
      return;
    }
    setOpen(false);
    const nextStatus = isWatched
      ? isSaved
        ? "plan_to_watch"
        : "unwatched"
      : "completed";
    const next = await mutateWorkState(show.imdb_id, {
      user_status: nextStatus,
      mark_all_episodes: nextStatus === "completed" ? true : false,
      title: show.title,
    });
    if (next) {
      showToast(
        next.user_status === "completed"
          ? `"${show.title}" marcado como Assistido!`
          : `"${show.title}" marcado como Não Assistido`,
        "success"
      );
    }
  };

  const handleDeepRefresh = async (force: boolean) => {
    setOpen(false);
    const targetId = show.imdb_id || show.id;
    const res = await triggerDeepRefresh(targetId, show.imdb_id, {
      force,
      title: show.title,
    });
    if (res && onRefreshed) {
      onRefreshed(res.dossier);
    }
  };

  const menuPosClass =
    direction === "up"
      ? `bottom-full mb-1.5 ${align === "right" ? "right-0" : "left-0"}`
      : `top-full mt-1.5 ${align === "right" ? "right-0" : "left-0"}`;

  return (
    <div
      ref={rootRef}
      className="relative inline-flex"
      onClick={(e) => e.stopPropagation()}
      onKeyDown={(e) => e.stopPropagation()}
    >
      {open && (
        <div
          role="menu"
          aria-label={`Ações para ${show.title}`}
          className={`absolute ${menuPosClass} z-40 min-w-[235px] flex flex-col gap-1 p-1.5 rounded-xl bg-surface-elevated/95 border border-white/20 shadow-2xl backdrop-blur-md`}
        >
          <button
            type="button"
            role="menuitem"
            disabled={refreshing}
            onClick={() => handleDeepRefresh(false)}
            className="min-h-[40px] px-3 rounded-lg bg-amber-500/15 hover:bg-amber-500/30 border border-amber-400/30 text-amber-100 flex items-center gap-2 text-xs font-bold text-left transition-colors cursor-pointer disabled:opacity-60"
          >
            <RefreshCw className={`w-4 h-4 shrink-0 text-amber-300 ${refreshing ? "animate-spin" : ""}`} />
            <span>
              {refreshing
                ? "Atualizando dados..."
                : "Atualizar capa, sinopse, dados e fontes"}
            </span>
          </button>

          {includeForceRefresh && (
            <button
              type="button"
              role="menuitem"
              disabled={refreshing}
              onClick={() => handleDeepRefresh(true)}
              className="min-h-[38px] px-3 rounded-lg bg-canvas hover:bg-purple-600/30 border border-purple-400/20 text-purple-200 flex items-center gap-2 text-xs font-bold text-left transition-colors cursor-pointer disabled:opacity-60"
            >
              <Sparkles className="w-3.5 h-3.5 shrink-0 text-purple-300" />
              <span>Forçar re-busca limpa (sobrescrever)</span>
            </button>
          )}

          <button
            type="button"
            role="menuitem"
            onClick={handleToggleFavorite}
            className={`min-h-[38px] px-3 rounded-lg flex items-center gap-2 text-xs font-bold transition-colors cursor-pointer ${
              isFav
                ? "bg-rose-600/30 border border-rose-400/40 text-rose-200"
                : "bg-canvas hover:bg-rose-600/25 text-slate-100"
            }`}
          >
            <Heart className={`w-4 h-4 shrink-0 ${isFav ? "fill-rose-400 text-rose-400" : ""}`} />
            <span>{isFav ? "Favoritado" : "Favoritar"}</span>
          </button>

          <button
            type="button"
            role="menuitem"
            onClick={handleToggleLibrary}
            className={`min-h-[38px] px-3 rounded-lg flex items-center gap-2 text-xs font-bold transition-colors cursor-pointer ${
              isSaved
                ? "bg-emerald-600/30 border border-emerald-400/40 text-emerald-200"
                : "bg-canvas hover:bg-brand-red text-slate-100"
            }`}
          >
            {isSaved ? <Check className="w-4 h-4 shrink-0 text-emerald-400" /> : <Bookmark className="w-4 h-4 shrink-0" />}
            <span>{isSaved ? "Na Minha Lista" : "Incluir na Biblioteca"}</span>
          </button>

          <button
            type="button"
            role="menuitem"
            onClick={handleToggleWatched}
            className={`min-h-[38px] px-3 rounded-lg flex items-center gap-2 text-xs font-bold transition-colors cursor-pointer ${
              isWatched
                ? "bg-cyan-600/30 border border-cyan-400/40 text-cyan-200"
                : "bg-canvas hover:bg-cyan-600/25 text-slate-100"
            }`}
          >
            <CheckCircle2 className={`w-4 h-4 shrink-0 ${isWatched ? "text-cyan-300" : ""}`} />
            <span>{isWatched ? "Assistido (Desmarcar)" : "Marcar como Assistido"}</span>
          </button>

          {onOpenTorrents && show.imdb_id && (
            <button
              type="button"
              role="menuitem"
              onClick={() => {
                onOpenTorrents(show);
                setOpen(false);
              }}
              className="min-h-[38px] px-3 rounded-lg bg-canvas hover:bg-emerald-600 text-slate-100 flex items-center gap-2 text-xs font-bold transition-colors cursor-pointer"
            >
              <Magnet className="w-4 h-4 shrink-0" />
              <span>Fontes de Mídia &amp; Streams</span>
            </button>
          )}

          {onAddToCollection && (
            <button
              type="button"
              role="menuitem"
              onClick={() => {
                onAddToCollection(show);
                setOpen(false);
              }}
              className="min-h-[38px] px-3 rounded-lg bg-canvas hover:bg-sky-600 text-slate-100 flex items-center gap-2 text-xs font-bold transition-colors cursor-pointer"
            >
              <FolderPlus className="w-4 h-4 shrink-0" />
              <span>Coleções</span>
            </button>
          )}
        </div>
      )}

      <button
        type="button"
        onClick={() => setOpen((prev) => !prev)}
        aria-expanded={open}
        aria-label={open ? "Fechar menu de ações" : "Mais opções do título"}
        title="Opções: Atualizar capa/sinopse/fontes, Favoritar, Biblioteca, Status"
        className={`${
          compact ? "min-w-[36px] min-h-[36px]" : "min-w-[44px] min-h-[44px]"
        } rounded-full flex items-center justify-center border backdrop-blur-md transition-colors cursor-pointer shadow-lg ${
          open
            ? "bg-brand-red text-white border-brand-red"
            : refreshing
              ? "bg-amber-500/30 text-amber-200 border-amber-400/60"
              : "bg-black/80 text-slate-100 border-white/25 hover:bg-brand-red hover:border-brand-red"
        }`}
      >
        {refreshing ? (
          <RefreshCw className="w-4 h-4 animate-spin text-amber-300" />
        ) : open ? (
          <X className="w-4 h-4" />
        ) : (
          <MoreVertical className="w-4 h-4" />
        )}
      </button>
    </div>
  );
};
