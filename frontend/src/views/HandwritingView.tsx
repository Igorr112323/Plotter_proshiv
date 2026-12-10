import { useEffect, useMemo, useRef, useState, type CSSProperties } from 'react';
import {
  AlertTriangle,
  Archive,
  Camera,
  Check,
  Copy,
  Database,
  Download,
  FilePenLine,
  Fingerprint,
  GitBranch,
  History,
  Loader2,
  Lock,
  RefreshCw,
  RotateCcw,
  Search,
  ShieldCheck,
  Sparkles,
  Trash2,
  Unlock,
  Upload,
  X,
} from 'lucide-react';
import { useAppStore } from '../store/useAppStore';
import { useWritingModeStore } from '../store/useWritingModeStore';
import { GravityInspector } from '../components/layout/GravityInspector';
import { useHandwritingStore, type ProfileFilter } from '../store/useHandwritingStore';
import { resolvePen } from '../lib/ink';
import { StrokePackStudio } from '../components/handwriting/StrokePackStudio';
import {
  ACTION_LABELS,
  ARCHETYPE_HINTS,
  STATUS_LABELS,
  STYLE_GROUPS,
  STYLE_SLIDERS,
  type StyleGroupId,
} from '../lib/handwritingMeta';
import { polylineToPath, type PointMm } from '../lib/geometry';
import type { HandwritingProfile, StyleParamKey } from '../lib/types';
import { Slider } from '../components/ui/Slider';
import { Toggle } from '../components/ui/Toggle';
import { SegmentedControl } from '../components/ui/SegmentedControl';
import { cn } from '../lib/utils';

function formatDateRu(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString('ru-RU', {
    day: '2-digit',
    month: '2-digit',
    year: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
  });
}

function StatusChip({ profile }: { profile: HandwritingProfile }) {
  const isActive = useHandwritingStore((s) => s.state?.active_profile_id === profile.id);
  return (
    <span className="inline-flex shrink-0 items-center gap-1">
      <span
        className={cn(
          'inline-flex items-center gap-1 rounded-full px-1.5 py-[1px] text-[10px] font-medium',
          profile.status === 'draft' && 'bg-accent-soft text-accent',
          profile.status === 'committed' && 'bg-success/10 text-success',
          profile.status === 'archived' && 'bg-app text-secondary',
        )}
      >
        {profile.is_locked && <Lock size={9.5} strokeWidth={2.2} />}
        {STATUS_LABELS[profile.status]}
      </span>
      {isActive && (
        <span
          className="h-1.5 w-1.5 rounded-full bg-accent"
          title="Активный почерк текущего документа"
        />
      )}
    </span>
  );
}

function ProfileListItem({
  profile,
  selected,
  onSelect,
}: {
  profile: HandwritingProfile;
  selected: boolean;
  onSelect: () => void;
}) {
  const warn = profile.has_collision_warning;
  const sessionPen = useHandwritingStore((s) => s.state);
  const previewStyle = {
    '--preview-ink-color': sessionPen?.ink_color ?? '#2A469F',
    '--preview-ink-width': sessionPen?.pen_width_mm ?? 0.21,
    '--preview-ink-opacity': sessionPen?.ink_opacity ?? 0.88,
  } as CSSProperties;
  return (
    <button
      type="button"
      data-profile-id={profile.id}
      onClick={onSelect}
      className={cn(
        'w-full rounded-[11px] border p-2.5 text-left transition-all duration-150 ease-apple',
        selected
          ? 'border-accent/60 bg-accent-soft/35 shadow-[0_0_0_1px_var(--accent-soft)]'
          : 'border-hairline bg-surface hover:border-accent/30 hover:bg-[var(--bg-hover)]',
      )}
    >
      <div className="flex items-start justify-between gap-2">
        <span className="line-clamp-1 text-[12.5px] font-medium text-primary">{profile.name}</span>
        <StatusChip profile={profile} />
      </div>
      {profile.sample_preview_svg ? (
        <div
          aria-hidden
          style={previewStyle}
          className="profile-card-preview pointer-events-none mt-1.5 overflow-hidden rounded-[7px] border border-hairline/60 bg-white px-1.5 py-0.5 [&>svg]:block [&>svg]:h-[26px] [&>svg]:w-full"
          dangerouslySetInnerHTML={{ __html: profile.sample_preview_svg }}
        />
      ) : null}
      <div className="mt-1.5 flex items-center justify-between gap-2 text-[10.5px]">
        <span className="tnum text-secondary">
          x={profile.style.x_height_mm.toFixed(2)} мм · {profile.style.slant_deg.toFixed(0)}°
        </span>
        <span className={cn('tnum font-medium', warn ? 'text-warning' : 'text-success')}>
          {warn ? 'похож' : `${Math.round(profile.uniqueness_score)}%`}
        </span>
      </div>
    </button>
  );
}

function UniquenessPanel({ profile }: { profile: HandwritingProfile }) {
  const dirty = useHandwritingStore((s) => s.dirty);
  const saving = useHandwritingStore((s) => s.saving);
  const lastUniqueness = useHandwritingStore((s) => s.lastUniqueness);
  const warn = profile.has_collision_warning;
  const score = profile.uniqueness_score;
  const hasRefs = profile.nearest_profile_id !== null;

  return (
    <div
      className={cn(
        'rounded-[12px] border p-3.5',
        warn ? 'border-warning/35 bg-warning/[0.07]' : 'border-success/25 bg-success/[0.05]',
      )}
      data-testid="uniqueness-panel"
    >
      <div className="flex items-center justify-between gap-3">
        <div className="flex items-center gap-2.5">
          <div
            className={cn(
              'flex h-8 w-8 shrink-0 items-center justify-center rounded-[9px]',
              warn ? 'bg-warning/15 text-warning' : 'bg-success/15 text-success',
            )}
          >
            {warn ? (
              <AlertTriangle size={16} strokeWidth={1.9} />
            ) : (
              <ShieldCheck size={16} strokeWidth={1.9} />
            )}
          </div>
          <div>
            <p className="text-[12.5px] font-semibold text-primary">
              {warn ? 'Близкое совпадение с базой' : 'Уникален среди сохранённых'}
            </p>
            <p className="text-[11px] text-secondary">
              {saving || dirty
                ? 'Пересчёт близости после сохранения правок…'
                : !hasRefs
                  ? 'Первый профиль — станет первым эталоном Anti-Collision'
                  : `Ближайший: «${profile.nearest_profile_name ?? '—'}» · d = ${profile.nearest_distance?.toFixed(3)} (порог ${profile.min_uniqueness_distance.toFixed(2)})`}
            </p>
          </div>
        </div>
        <div className="text-right">
          <div className={cn('tnum text-[20px] font-semibold leading-none', warn ? 'text-warning' : 'text-success')}>
            {Math.round(score)}
            <span className="text-[12px] font-medium opacity-70">%</span>
          </div>
          {lastUniqueness && lastUniqueness.generation_ms > 0 && !dirty && (
            <p className="tnum mt-1 text-[10px] text-secondary">
              {lastUniqueness.compared_against} эталонов · {lastUniqueness.generation_ms.toFixed(0)} мс
            </p>
          )}
        </div>
      </div>
      <div className="mt-2.5 h-1.5 overflow-hidden rounded-full bg-black/[0.06] dark:bg-white/10">
        <div
          className={cn('h-full rounded-full transition-all duration-300', warn ? 'bg-warning' : 'bg-success')}
          style={{ width: `${Math.max(2, Math.min(100, score))}%` }}
        />
      </div>
      {warn && (
        <p className="mt-2 text-[11.5px] leading-snug text-warning">
          Не используйте этот вариант для другой работы в той же группе — нажмите «Новый уникальный» для дистанции
          ≥ {profile.min_uniqueness_distance.toFixed(2)}.
        </p>
      )}
    </div>
  );
}

function LivePreviewCard({ profile }: { profile: HandwritingProfile }) {
  const continuous = useWritingModeStore(s => s.continuous);
  const setContinuous = useWritingModeStore(s => s.setContinuous);
  const rerender = useHandwritingStore(s => s.renderLivePreview);
  const previewError = useHandwritingStore(s => s.previewError);
  const previewText = useHandwritingStore((s) => s.previewText);
  const setPreviewText = useHandwritingStore((s) => s.setPreviewText);
  const livePreview = useHandwritingStore((s) => s.livePreview);
  const previewLoading = useHandwritingStore((s) => s.previewLoading);
  const floatAbove = useAppStore((s) => s.settings.gravity.baseline_offset_mm);
  const applyToSheet = useHandwritingStore((s) => s.applyToSheet);
  const patchDemo = useHandwritingStore((s) => s.patchDemo);
  const inkPreset = useAppStore((s) => s.settings.ink_preset);
  const sessionInk = useHandwritingStore((s) => s.state);
  const sessionOpacity = sessionInk?.ink_opacity;
  const setActiveTab = useAppStore((s) => s.setActiveTab);
  const [showPenUp, setShowPenUp] = useState(false);
  const [applying, setApplying] = useState(false);
  const resolved = resolvePen(inkPreset, profile.pen_preset);
  const ink = {
    color: sessionInk?.ink_color || profile.ink_color || resolved.color,
    widthMm: sessionInk?.pen_width_mm ?? profile.pen_width_mm ?? resolved.widthMm,
  };
  const inkOpacity = sessionOpacity ?? resolved.opacity;

  const strokes = useMemo(() => livePreview?.strokes_mm ?? [], [livePreview]);
  const paths = useMemo(() => strokes.map((s) => polylineToPath(s)), [strokes]);
  const penUps = useMemo(() => {
    if (!showPenUp || strokes.length < 2) return [];
    const segs: PointMm[][] = [];
    for (let i = 1; i < strokes.length; i++) {
      const prev = strokes[i - 1];
      const next = strokes[i];
      if (prev.length && next.length) segs.push([prev[prev.length - 1], next[0]]);
    }
    return segs.map((s) => polylineToPath(s));
  }, [strokes, showPenUp]);

  const lines = livePreview?.lines ?? [];
  const svgHeight = Math.max(
    30,
    lines.length > 0 ? lines[lines.length - 1].bbox_mm[3] + 5.5 : 30,
  );
  const metrics = livePreview?.metrics;

  const handleApply = async (openEditor: boolean) => {
    setApplying(true);
    await applyToSheet();
    setApplying(false);
    if (openEditor) setActiveTab('editor');
  };

  return (
    <div className="rounded-card border border-hairline bg-surface p-4 shadow-card">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <h3 className="text-[13.5px] font-semibold text-primary">Живой просмотр штрихов</h3>
          {previewLoading && <Loader2 size={13} className="animate-spin-slow text-accent" />}
        </div>
        <label className="inline-flex cursor-pointer items-center gap-1.5 text-[11.5px] text-secondary">
          <input
            type="checkbox"
            checked={showPenUp}
            onChange={(e) => setShowPenUp(e.target.checked)}
            className="h-3.5 w-3.5 accent-[var(--accent)]"
          />
          Переходы Pen Up
        </label>
      </div>

      <div className="mt-2.5 overflow-x-auto rounded-[12px] border border-hairline bg-white shadow-inner">
        <svg
          data-testid="handwriting-live-preview"
          viewBox={`0 0 180 ${svgHeight.toFixed(2)}`}
          className="block h-auto w-full min-w-[380px]"
        >
          {lines.map((ln) => (
            <g key={ln.line_index}>
              <line
                x1={3}
                y1={ln.baseline_y_mm + floatAbove}
                x2={177}
                y2={ln.baseline_y_mm + floatAbove}
                stroke="#C7D3E6"
                strokeWidth={0.22}
              />
              <line
                x1={3}
                y1={ln.baseline_y_mm}
                x2={177}
                y2={ln.baseline_y_mm}
                stroke="#007AFF"
                strokeOpacity={0.18}
                strokeWidth={0.12}
                strokeDasharray="1 1.2"
              />
            </g>
          ))}
          <g
            fill="none"
            stroke={ink.color}
            strokeWidth={ink.widthMm}
            strokeLinecap="round"
            strokeLinejoin="round"
            opacity={inkOpacity}
          >
            {paths.map((d, i) => (
              <path key={i} d={d} />
            ))}
          </g>
          {showPenUp && (
            <g stroke="#8E8E93" strokeWidth={0.16} strokeDasharray="0.8 0.7" opacity={0.8}>
              {penUps.map((d, i) => (
                <path key={i} d={d} fill="none" />
              ))}
            </g>
          )}
        </svg>
      </div>

      <label className="mt-2 block text-xs"><input type="checkbox" checked={continuous} onChange={e => {setContinuous(e.target.checked); void rerender();}}/> Писать слитно</label>
      {continuous && <p className="mt-1 text-xs text-secondary">Если безопасно соединить части нельзя, генерация сообщит причину. Вторичные знаки могут писаться отдельно.</p>}
      {previewError && <p role="alert" className="mt-1 text-xs text-warning">{previewError}</p>}
      <textarea
        aria-label="Текст для проверки почерка"
        value={previewText}
        onChange={(e) => setPreviewText(e.target.value)}
        rows={2}
        className="mt-2.5 w-full resize-y rounded-[10px] border border-hairline bg-app/50 px-3 py-2 text-[12.5px] leading-relaxed text-primary placeholder:text-tertiary focus:border-accent/50 focus:outline-none"
        placeholder="Введите фразу с буквами л, м, я, ё, цифрами и повторами…"
      />

      {livePreview && livePreview.missing_chars.length > 0 && (
        <p className="mt-1.5 text-[11.5px] text-warning">
          Нет в библиотеке глифов: {livePreview.missing_chars.join(' ')}
        </p>
      )}

      <div className="mt-2 flex flex-wrap items-center justify-between gap-2">
        <p className="tnum text-[11px] text-secondary">
          {metrics
            ? `${metrics.char_count} зн. · ${metrics.stroke_count} штрихов · ↓ ${(metrics.pen_down_mm / 1000).toFixed(2)} м · ↑ ${(metrics.pen_up_mm / 1000).toFixed(2)} м · ${metrics.elapsed_ms.toFixed(1)} мс`
            : `38 параметров · seed ${profile.seed}`}
        </p>
        <div className="flex items-center gap-1.5">
          <button
            type="button"
            onClick={() => void patchDemo({ demo_enabled: true }).then(() => setActiveTab('editor'))}
            className="inline-flex h-[30px] items-center gap-1.5 rounded-control border border-hairline bg-surface px-2.5 text-[12px] font-medium text-primary transition-colors hover:bg-[var(--bg-hover)]"
          >
            <FilePenLine size={13} strokeWidth={1.8} />
            Лист КРН-2.1
          </button>
          <button
            type="button"
            data-testid="apply-to-sheet"
            onClick={() => void handleApply(false)}
            disabled={applying}
            className="inline-flex h-[30px] items-center gap-1.5 rounded-control bg-accent px-3 text-[12px] font-medium text-white shadow-sm transition-colors hover:bg-accent-hover disabled:opacity-70"
          >
            {applying ? <Loader2 size={13} className="animate-spin-slow" /> : <Check size={13} strokeWidth={2.2} />}
            Применить и зафиксировать
          </button>
        </div>
      </div>
    </div>
  );
}

function StyleControls({ profile }: { profile: HandwritingProfile }) {
  const state = useHandwritingStore((s) => s.state);
  const patchStyle = useHandwritingStore((s) => s.patchStyle);
  const setAllograph = useHandwritingStore((s) => s.setAllograph);
  const forkSelected = useHandwritingStore((s) => s.forkSelected);
  const toggleLockSelected = useHandwritingStore((s) => s.toggleLockSelected);
  const [group, setGroup] = useState<StyleGroupId>('kinematics');

  const locked = profile.is_locked;
  const specs = group === 'allographs' ? [] : STYLE_SLIDERS[group];

  const resetGroup = () => {
    if (!state || group === 'allographs') return;
    const patch: Partial<Record<StyleParamKey, number>> = {};
    for (const spec of STYLE_SLIDERS[group]) {
      patch[spec.key] = state.style_defaults[spec.key];
    }
    patchStyle(patch);
  };

  return (
    <div className="flex flex-col rounded-card border border-hairline bg-surface shadow-card">
      <div className="border-b border-hairline px-4 pb-3 pt-3.5">
        <div className="flex items-center justify-between gap-2">
          <h3 className="text-[13.5px] font-semibold text-primary">Параметры руки</h3>
          {group !== 'allographs' && (
            <button
              type="button"
              onClick={resetGroup}
              disabled={locked}
              className="inline-flex items-center gap-1 text-[11px] text-secondary transition-colors hover:text-accent disabled:opacity-40"
            >
              <RotateCcw size={11.5} strokeWidth={1.8} />
              Сбросить группу
            </button>
          )}
        </div>
        <div className="mt-2.5 flex flex-wrap gap-1">
          {STYLE_GROUPS.map((g) => (
            <button
              key={g.id}
              type="button"
              onClick={() => setGroup(g.id)}
              className={cn(
                'rounded-full px-2.5 py-1 text-[11.5px] font-medium transition-colors',
                group === g.id
                  ? 'bg-accent text-white shadow-sm'
                  : 'bg-app text-secondary hover:bg-[var(--bg-hover)] hover:text-primary',
              )}
            >
              {g.label}
            </button>
          ))}
        </div>
      </div>

      {(locked || profile.status !== 'draft') && (
        <div className="border-b border-hairline bg-app/60 px-4 py-2.5 text-[11.5px] leading-snug text-secondary">
          {locked ? (
            <div className="flex items-center justify-between gap-2">
              <span className="inline-flex items-center gap-1.5">
                <Lock size={12} className="shrink-0 text-warning" />
                Почерк под замком
              </span>
              <div className="flex shrink-0 gap-1.5">
                <button
                  type="button"
                  onClick={() => void forkSelected()}
                  className="rounded-[6px] border border-hairline bg-surface px-2 py-0.5 text-[11px] font-medium text-primary hover:bg-[var(--bg-hover)]"
                >
                  Создать вариант
                </button>
                <button
                  type="button"
                  onClick={() => void toggleLockSelected()}
                  className="rounded-[6px] px-1.5 py-0.5 text-[11px] text-accent hover:underline"
                >
                  Снять замок
                </button>
              </div>
            </div>
          ) : (
            <span>
              Правки использованного почерка автоматически создадут новый черновик — история прошлых работ не
              изменится.
            </span>
          )}
        </div>
      )}

      <div className={cn('max-h-[560px] overflow-y-auto px-4 py-2', locked && 'pointer-events-none opacity-55')}>
        {group !== 'allographs' && group !== 'kinematics' && profile.base_pack_id && specs.some((sp) => sp.legacyOnly) && (
          <p className="my-1.5 rounded-[8px] bg-app/70 px-2.5 py-1.5 text-[11px] leading-snug text-secondary">
            Пункты с пометкой <span className="font-medium text-tertiary">v1</span> работают только на
            процедурном движке Stage 3 — реальные контуры StrokePack берут форму из базы.
          </p>
        )}
        {group !== 'allographs' ? (
          specs.map((spec) => {
            const bounds = state?.style_bounds[spec.key] ?? [0, 1];
            const scale = spec.scale ?? 1;
            const raw = profile.style[spec.key];
            return (
              <Slider
                key={spec.key}
                label={
                  spec.legacyOnly && profile.base_pack_id ? `${spec.label} · v1` : spec.label
                }
                value={raw * scale}
                min={bounds[0] * scale}
                max={bounds[1] * scale}
                step={spec.step * scale}
                digits={scale === 1 ? spec.digits : 0}
                unit={spec.displayUnit ?? spec.unit}
                signed={spec.signed}
                hint={spec.hint}
                disabled={locked}
                onChange={(v) => patchStyle({ [spec.key]: Number((v / scale).toFixed(5)) })}
              />
            );
          })
        ) : (
          <div className="py-1">
            <p className="mb-2 text-[11.5px] leading-snug text-secondary">
              Основная форма 26 ключевых букв. Подряд идущие («нн», «мм», «111») автоматически получают другую
              форму с вероятностью 78% и собственную микро-геометрию.
            </p>
            <div className="grid grid-cols-1 gap-1.5">
              {(state?.signature_chars ?? []).map((ch) => {
                const opts = state?.allograph_options[ch] ?? [];
                const current = profile.allograph_signature[ch] ?? opts[0]?.id ?? '';
                return (
                  <label key={ch} className="flex items-center justify-between gap-2 rounded-[8px] bg-app/50 px-2 py-1">
                    <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-[6px] bg-surface font-serif text-[15px] font-semibold text-primary shadow-sm">
                      {ch}
                    </span>
                    <select
                      aria-label={`Аллограф буквы ${ch}`}
                      value={current}
                      disabled={locked || opts.length === 0}
                      onChange={(e) => setAllograph(ch, e.target.value)}
                      className="min-w-0 flex-1 truncate rounded-[6px] border border-hairline bg-surface px-1.5 py-1 text-[11.5px] text-primary focus:border-accent/50 focus:outline-none"
                    >
                      {opts.map((o) => (
                        <option key={o.id} value={o.id}>
                          {o.label} · {o.id}
                        </option>
                      ))}
                    </select>
                  </label>
                );
              })}
            </div>
          </div>
        )}
      </div>
    </div>
  );
}

function UsageHistory({ profileId }: { profileId: string }) {
  const usage = useHandwritingStore((s) => s.usage);
  if (usage.length === 0) return null;
  return (
    <div className="rounded-card border border-hairline bg-surface p-4 shadow-card">
      <h3 className="inline-flex items-center gap-1.5 text-[13px] font-semibold text-primary">
        <History size={14} strokeWidth={1.8} className="text-secondary" />
        История использования ({usage.length})
      </h3>
      <ul className="mt-2 divide-y divide-[var(--border-hairline)]" key={profileId}>
        {usage.slice(0, 8).map((u) => (
          <li key={u.id} className="flex items-center justify-between gap-3 py-1.5 text-[12px]">
            <div className="min-w-0">
              <p className="truncate font-medium text-primary">{u.project_name}</p>
              <p className="text-[11px] text-secondary">
                {ACTION_LABELS[u.action] ?? u.action}
                {u.pages_count > 0 ? ` · стр. ${u.pages_count}` : ''}
              </p>
            </div>
            <span className="tnum shrink-0 text-[11px] text-secondary">{formatDateRu(u.used_at)}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

function PhotoMatcherTeaser() {
  const pushToast = useAppStore((s) => s.pushToast);
  const inputRef = useRef<HTMLInputElement>(null);
  const [photoUrl, setPhotoUrl] = useState<string | null>(null);

  useEffect(
    () => () => {
      if (photoUrl) URL.revokeObjectURL(photoUrl);
    },
    [photoUrl],
  );

  return (
    <div className="rounded-card border border-hairline bg-surface p-4 shadow-card">
      <div className="flex items-start gap-3">
        <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-[9px] bg-[#AF52DE]/10 text-[#AF52DE]">
          <Camera size={16} strokeWidth={1.7} />
        </div>
        <div className="min-w-0 flex-1">
          <div className="flex items-center justify-between gap-2">
            <h3 className="text-[13px] font-semibold text-primary">Повторить почерк по фото</h3>
            <span className="rounded-full bg-app px-2 py-0.5 text-[10px] font-medium text-secondary">Этап 6</span>
          </div>
          <p className="mt-0.5 text-[11.5px] leading-snug text-secondary">
            PhotoStyleMatcher найдёт Топ-3 похожих профиля в этой базе или клонирует стиль по снимку.
          </p>
          <input
            ref={inputRef}
            type="file"
            accept="image/*"
            className="hidden"
            data-testid="photo-input"
            onChange={(e) => {
              const file = e.target.files?.[0];
              e.target.value = '';
              if (!file) return;
              if (!file.type.startsWith('image/')) {
                pushToast('Выберите изображение (JPG, PNG)', 'warning');
                return;
              }
              setPhotoUrl((prev) => {
                if (prev) URL.revokeObjectURL(prev);
                return URL.createObjectURL(file);
              });
            }}
          />
          {photoUrl ? (
            <div className="mt-2 flex items-center gap-2">
              <img src={photoUrl} alt="Фото почерка" className="h-14 flex-1 rounded-[8px] border border-hairline object-cover" />
              <button
                type="button"
                aria-label="Убрать фото"
                onClick={() => setPhotoUrl(null)}
                className="rounded-[7px] p-1.5 text-secondary hover:bg-danger/10 hover:text-danger"
              >
                <X size={14} />
              </button>
            </div>
          ) : (
            <button
              type="button"
              onClick={() => inputRef.current?.click()}
              className="mt-2 inline-flex items-center gap-1.5 rounded-control border border-dashed border-hairline px-2.5 py-1.5 text-[11.5px] text-secondary transition-colors hover:border-[#AF52DE]/50 hover:text-primary"
            >
              <Upload size={12.5} strokeWidth={1.8} />
              Выбрать снимок рукописи
            </button>
          )}
        </div>
      </div>
    </div>
  );
}

export function HandwritingView() {
  const state = useHandwritingStore((s) => s.state);
  const profiles = useHandwritingStore((s) => s.profiles);
  const totalProfiles = useHandwritingStore((s) => s.totalProfiles);
  const committedCount = useHandwritingStore((s) => s.committedCount);
  const filterStatus = useHandwritingStore((s) => s.filterStatus);
  const setFilterStatus = useHandwritingStore((s) => s.setFilterStatus);
  const search = useHandwritingStore((s) => s.search);
  const setSearch = useHandwritingStore((s) => s.setSearch);
  const draft = useHandwritingStore((s) => s.draft);
  const selectedProfileId = useHandwritingStore((s) => s.selectedProfileId);
  const dirty = useHandwritingStore((s) => s.dirty);
  const saving = useHandwritingStore((s) => s.saving);
  const generating = useHandwritingStore((s) => s.generating);
  const pendingArchetype = useHandwritingStore((s) => s.pendingArchetype);
  const setPendingArchetype = useHandwritingStore((s) => s.setPendingArchetype);

  const selectProfile = useHandwritingStore((s) => s.selectProfile);
  const generateNew = useHandwritingStore((s) => s.generateNew);
  const renderLivePreview = useHandwritingStore((s) => s.renderLivePreview);
  const renameSelected = useHandwritingStore((s) => s.renameSelected);
  const toggleLockSelected = useHandwritingStore((s) => s.toggleLockSelected);
  const deleteSelected = useHandwritingStore((s) => s.deleteSelected);
  const forkSelected = useHandwritingStore((s) => s.forkSelected);
  const downloadBackup = useHandwritingStore((s) => s.downloadBackup);
  const restoreBackup = useHandwritingStore((s) => s.restoreBackup);

  const demoEnabled = useHandwritingStore((s) => s.state?.demo_enabled ?? false);
  const patchDemo = useHandwritingStore((s) => s.patchDemo);
  const restoreInputRef = useRef<HTMLInputElement>(null);
  const restoreModeRef = useRef<'merge' | 'replace'>('merge');
  const [backupMenuOpen, setBackupMenuOpen] = useState(false);
  const autoCreatedRef = useRef(false);

  useEffect(() => {
    if (
      state &&
      !state.active_profile_id &&
      totalProfiles === 0 &&
      !draft &&
      !autoCreatedRef.current &&
      !generating
    ) {
      autoCreatedRef.current = true;
      void generateNew(null);
    } else if (draft && !useHandwritingStore.getState().livePreview) {
      void renderLivePreview();
    }
  }, [state, totalProfiles, draft, generating, generateNew, renderLivePreview]);

  const archHint = pendingArchetype
    ? (ARCHETYPE_HINTS[pendingArchetype] ?? '')
    : 'Движок перебирает все 5 архетипов (до 96 кандидатов LHS + Farthest-Point по SQLite) и выбирает максимально далёкий от прошлых работ.';

  return (
    <div className="h-full overflow-y-auto">
      <div className="mx-auto max-w-[1380px] px-6 py-6">
        {/* Header */}
        <div className="flex flex-wrap items-end justify-between gap-3">
          <div>
            <h1 className="text-[24px] font-semibold tracking-[-0.025em] text-primary">Мои почерки</h1>
            <p className="mt-1 text-[13px] text-secondary">
              Реальные базы почерка + гибриды · AR(1) кинематика · 101/101 знак КРН · ни одного повтора почерка
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2 text-[11.5px]">
            <span className="tnum inline-flex items-center gap-1.5 rounded-full border border-hairline bg-surface px-2.5 py-1 text-secondary">
              <Database size={12.5} strokeWidth={1.7} />
              SQLite · {committedCount} исп. / {totalProfiles} всего
            </span>
            <span className="inline-flex items-center gap-1.5 rounded-full border border-success/25 bg-success/10 px-2.5 py-1 text-success">
              <ShieldCheck size={12.5} strokeWidth={1.8} />
              Anti-Collision ≥ 0,55
            </span>
            <div className="relative">
              <button
                type="button"
                onClick={() => setBackupMenuOpen((v) => !v)}
                className="inline-flex items-center gap-1.5 rounded-full border border-hairline bg-surface px-2.5 py-1 text-secondary transition-colors hover:text-primary"
              >
                <Copy size={12} strokeWidth={1.8} />
                Бэкап БД
              </button>
              {backupMenuOpen && (
                <div className="absolute right-0 top-full z-30 mt-1.5 w-[224px] rounded-[12px] border border-hairline bg-surface p-1 shadow-card">
                  <button
                    type="button"
                    onClick={() => {
                      setBackupMenuOpen(false);
                      void downloadBackup();
                    }}
                    className="flex w-full items-center gap-2 rounded-[8px] px-2.5 py-1.5 text-left text-[12px] text-primary hover:bg-[var(--bg-hover)]"
                  >
                    <Download size={13} className="text-secondary" />
                    Скачать JSON-копию
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      setBackupMenuOpen(false);
                      restoreModeRef.current = 'merge';
                      restoreInputRef.current?.click();
                    }}
                    className="flex w-full items-center gap-2 rounded-[8px] px-2.5 py-1.5 text-left text-[12px] text-primary hover:bg-[var(--bg-hover)]"
                  >
                    <Upload size={13} className="text-secondary" />
                    Объединить из файла…
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      setBackupMenuOpen(false);
                      restoreModeRef.current = 'replace';
                      restoreInputRef.current?.click();
                    }}
                    className="flex w-full items-center gap-2 rounded-[8px] px-2.5 py-1.5 text-left text-[12px] text-danger hover:bg-danger/10"
                  >
                    <RotateCcw size={13} />
                    Заменить базу из файла…
                  </button>
                </div>
              )}
              <input
                ref={restoreInputRef}
                type="file"
                accept="application/json,.json"
                className="hidden"
                data-testid="restore-input"
                onChange={(e) => {
                  const file = e.target.files?.[0];
                  e.target.value = '';
                  if (file) void restoreBackup(file, restoreModeRef.current);
                }}
              />
            </div>
          </div>
        </div>

        {/* 3-column workspace */}
        <div className="mt-5 grid items-start gap-4 xl:grid-cols-[280px_minmax(0,1fr)_336px]">
          {/* Left: Generator + Library */}
          <div className="flex flex-col gap-4">
            <div className="rounded-card border border-hairline bg-surface p-3.5 shadow-card">
              <div className="flex items-center gap-2">
                <Sparkles size={15} strokeWidth={1.8} className="text-accent" />
                <h2 className="text-[13.5px] font-semibold text-primary">Новый уникальный почерк</h2>
              </div>
              <select
                aria-label="Архетип почерка"
                value={pendingArchetype ?? ''}
                onChange={(e) => setPendingArchetype(e.target.value || null)}
                className="mt-2.5 w-full rounded-control border border-hairline bg-app/60 px-2.5 py-1.5 text-[12.5px] text-primary focus:border-accent/50 focus:outline-none"
              >
                <option value="">Автовыбор из 5 архетипов</option>
                {(state?.archetypes ?? []).map((a) => (
                  <option key={a.id} value={a.id}>
                    {a.label}
                  </option>
                ))}
              </select>
              <p className="mt-1.5 min-h-[42px] text-[11px] leading-snug text-secondary">{archHint}</p>
              <button
                type="button"
                data-testid="generate-profile"
                onClick={() => void generateNew()}
                disabled={generating}
                className="mt-2 inline-flex h-[34px] w-full items-center justify-center gap-2 rounded-control bg-accent text-[12.5px] font-medium text-white shadow-sm transition-colors hover:bg-accent-hover disabled:opacity-70"
              >
                <RefreshCw size={14} strokeWidth={2} className={generating ? 'animate-spin-slow' : ''} />
                {generating ? 'Подбор максимально далёкого…' : 'Сгенерировать (↻)'}
              </button>
              <p className="mt-1.5 text-center text-[10.5px] text-tertiary">
                ↻×10 не засоряет историю — отклонённые черновики учитываются отдельно
              </p>
            </div>

            <div className="rounded-card border border-hairline bg-surface p-3 shadow-card">
              <div className="relative">
                <Search size={13.5} className="pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 text-tertiary" />
                <input
                  type="search"
                  aria-label="Поиск почерка"
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                  placeholder="Название, заметки, тег…"
                  className="h-[30px] w-full rounded-[8px] border border-hairline bg-app/60 pl-7 pr-2.5 text-[12px] text-primary placeholder:text-tertiary focus:border-accent/50 focus:outline-none"
                />
              </div>
              <SegmentedControl<ProfileFilter>
                size="sm"
                className="mt-2 w-full [&>button]:flex-1 [&>button]:px-1.5"
                ariaLabel="Фильтр статуса почерков"
                value={filterStatus}
                onChange={setFilterStatus}
                options={[
                  { value: 'all', label: 'Все' },
                  { value: 'committed', label: 'Исп.' },
                  { value: 'draft', label: 'Черн.' },
                  { value: 'archived', label: 'Архив' },
                ]}
              />
              <div className="mt-2.5 flex max-h-[430px] flex-col gap-2 overflow-y-auto pr-0.5" data-testid="profile-list">
                {profiles.map((p) => (
                  <ProfileListItem
                    key={p.id}
                    profile={p}
                    selected={p.id === selectedProfileId}
                    onSelect={() => void selectProfile(p.id)}
                  />
                ))}
                {profiles.length === 0 && (
                  <div className="rounded-[10px] border border-dashed border-hairline px-3 py-6 text-center text-[12px] text-secondary">
                    {search || filterStatus !== 'all'
                      ? 'Ничего не найдено по фильтру'
                      : 'Пока нет сохранённых почерков'}
                  </div>
                )}
              </div>
            </div>
          </div>

          {/* Center: Active profile + live preview + sheet + history */}
          <div className="flex min-w-0 flex-col gap-4">
            {draft ? (
              <>
                <div className="rounded-card border border-hairline bg-surface p-4 shadow-card">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex min-w-0 flex-1 items-center gap-2">
                      <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-[10px] bg-accent-soft text-accent">
                        <Fingerprint size={19} strokeWidth={1.7} />
                      </div>
                      <div className="min-w-0 flex-1">
                        <div className="flex items-center gap-2">
                          <input
                            aria-label="Название почерка"
                            value={draft.name}
                            onChange={(e) => renameSelected(e.target.value)}
                            className="min-w-0 flex-1 truncate rounded-[6px] border border-transparent bg-transparent px-1 py-0.5 text-[15px] font-semibold text-primary hover:border-hairline focus:border-accent/50 focus:bg-app/40 focus:outline-none"
                          />
                          <StatusChip profile={draft} />
                        </div>
                        <p className="tnum px-1 text-[11px] text-secondary">
                          {dirty ? (saving ? 'сохранение…' : 'есть правки · автосохранение') : `обновлён ${formatDateRu(draft.updated_at)}`}
                          {' · '}{draft.base_pack_id ? 'v2 · 38 параметров' : 'v1 · 34 параметра'} · seed {draft.seed}
                        </p>
                      </div>
                    </div>
                    <div className="flex shrink-0 items-center gap-1">
                      {draft.status !== 'draft' && (
                        <button
                          type="button"
                          onClick={() => void forkSelected()}
                          title="Создать редактируемый вариант, сохранив оригинал"
                          className="inline-flex h-[28px] items-center gap-1 rounded-[8px] border border-hairline px-2 text-[11.5px] text-primary hover:bg-[var(--bg-hover)]"
                        >
                          <GitBranch size={12.5} strokeWidth={1.8} />
                          Вариант
                        </button>
                      )}
                      <button
                        type="button"
                        onClick={() => void toggleLockSelected()}
                        aria-label={draft.is_locked ? 'Снять замок' : 'Защитить от изменений'}
                        title={draft.is_locked ? 'Снять замок' : 'Защитить от изменений и ↻'}
                        className={cn(
                          'rounded-[8px] p-1.5 transition-colors',
                          draft.is_locked
                            ? 'bg-warning/10 text-warning'
                            : 'text-secondary hover:bg-[var(--bg-hover)] hover:text-primary',
                        )}
                      >
                        {draft.is_locked ? <Lock size={14} strokeWidth={1.9} /> : <Unlock size={14} strokeWidth={1.9} />}
                      </button>
                      {!draft.is_locked && (
                        <button
                          type="button"
                          onClick={() => void deleteSelected(draft.status === 'archived')}
                          aria-label={draft.status === 'committed' ? 'В архив' : 'Удалить почерк'}
                          title={
                            draft.status === 'committed'
                              ? 'Перенести в архив (история сохранится)'
                              : draft.status === 'archived'
                                ? 'Удалить навсегда'
                                : 'Удалить черновик'
                          }
                          className="rounded-[8px] p-1.5 text-secondary transition-colors hover:bg-danger/10 hover:text-danger"
                        >
                          {draft.status === 'committed' ? (
                            <Archive size={14} strokeWidth={1.9} />
                          ) : (
                            <Trash2 size={14} strokeWidth={1.9} />
                          )}
                        </button>
                      )}
                    </div>
                  </div>
                  <div className="mt-3">
                    <UniquenessPanel profile={draft} />
                  </div>
                </div>

                <StrokePackStudio profile={draft} />

                <LivePreviewCard profile={draft} />

                <div className="rounded-card border border-hairline bg-surface px-4 py-3 shadow-card">
                  <Toggle
                    id="hw-demo-toggle"
                    label="Показать демо-заполнение «Косилка КРН-2.1» на листе"
                    description="11 строк бланка + таблица 2×2 на реальных координатах; слои Pen Down / Pen Up в редакторе"
                    checked={demoEnabled}
                    onChange={(v) => void patchDemo({ demo_enabled: v })}
                  />
                </div>

                <UsageHistory profileId={draft.id} />
                <PhotoMatcherTeaser />
              </>
            ) : (
              <div className="flex min-h-[380px] flex-col items-center justify-center rounded-card border border-hairline bg-surface p-8 text-center shadow-card">
                <div className="flex h-14 w-14 items-center justify-center rounded-[16px] bg-accent-soft text-accent">
                  {generating ? (
                    <Loader2 size={26} className="animate-spin-slow" />
                  ) : (
                    <Fingerprint size={28} strokeWidth={1.5} />
                  )}
                </div>
                <h2 className="mt-4 text-[16px] font-semibold text-primary">
                  {generating ? 'Подбираем уникальный почерк…' : 'Почерк не выбран'}
                </h2>
                <p className="mt-1.5 max-w-[340px] text-[12.5px] leading-relaxed text-secondary">
                  Синтезируем профиль с максимальным перцептивным расстоянием до всех ранее использованных
                  почерков в локальной базе.
                </p>
                {!generating && (
                  <button
                    type="button"
                    onClick={() => void generateNew()}
                    className="mt-5 rounded-control bg-accent px-4 py-1.5 text-[12.5px] font-medium text-white shadow-sm hover:bg-accent-hover"
                  >
                    Сгенерировать первый почерк
                  </button>
                )}
              </div>
            )}
          </div>

          {/* Right: Document gravity + Style sliders & allographs */}
          <div className="flex min-w-0 flex-col gap-4">
            <div data-testid="hw-gravity-card" className="rounded-card border border-hairline bg-surface p-4 shadow-card">
              <h3 className="mb-1 text-[13.5px] font-semibold text-primary">Посадка на документ</h3>
              <p className="mb-1 text-[11.5px] leading-snug text-secondary">
                Единая настройка с редактором: по умолчанию +0,15 мм над линейкой и автоподбор x-height.
              </p>
              <GravityInspector compact />
            </div>
            {draft ? <StyleControls profile={draft} /> : null}
          </div>
        </div>
      </div>
    </div>
  );
}
