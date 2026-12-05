import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import {
  AlertTriangle,
  Columns2,
  Hand,
  Maximize2,
  Minus,
  MousePointer2,
  MoveUpRight,
  Plus,
  Redo2,
  Undo2,
} from 'lucide-react';
import { useAppStore } from '../../store/useAppStore';
import { CSS_PX_PER_MM, clamp, formatMm } from '../../lib/units';
import { INK_PRESETS } from '../../lib/ink';
import {
  applyHandLiveliness,
  arrowHeadSegments,
  findSafeZoneViolation,
  polylineToPath,
  type PointMm,
} from '../../lib/geometry';
import { IconButton } from '../ui/IconButton';
import { cn } from '../../lib/utils';

function CursorReadout({ widthMm, heightMm }: { widthMm: number; heightMm: number }) {
  const cursor = useAppStore((s) => s.cursorMm);
  return (
    <span className="tnum text-secondary">
      {cursor
        ? `X ${formatMm(cursor.x, 1)} · Y ${formatMm(cursor.y, 1)} мм`
        : `${formatMm(widthMm, 0)} × ${formatMm(heightMm, 0)} мм`}
    </span>
  );
}

export function SheetCanvas() {
  const viewportRef = useRef<HTMLDivElement>(null);
  const sheetRef = useRef<HTMLDivElement>(null);
  const [pan, setPan] = useState({ x: 0, y: 0 });
  const [draftPoints, setDraftPoints] = useState<PointMm[] | null>(null);
  const drawingRef = useRef<PointMm[] | null>(null);
  const panDragRef = useRef<{ startX: number; startY: number; panX: number; panY: number } | null>(null);

  const blank = useAppStore((s) => s.blank);
  const filled = useAppStore((s) => s.filled);
  const activePage = useAppStore((s) => s.activePage);
  const settings = useAppStore((s) => s.settings);
  const zoom = useAppStore((s) => s.zoom);
  const setZoom = useAppStore((s) => s.setZoom);
  const fitRequestId = useAppStore((s) => s.fitRequestId);
  const requestFit = useAppStore((s) => s.requestFit);
  const layers = useAppStore((s) => s.layers);
  const holdingOriginal = useAppStore((s) => s.holdingOriginal);
  const wipeEnabled = useAppStore((s) => s.wipeEnabled);
  const wipePercent = useAppStore((s) => s.wipePercent);
  const setWipeEnabled = useAppStore((s) => s.setWipeEnabled);
  const setWipePercent = useAppStore((s) => s.setWipePercent);
  const setCursorMm = useAppStore((s) => s.setCursorMm);
  const activeTool = useAppStore((s) => s.activeTool);
  const setActiveTool = useAppStore((s) => s.setActiveTool);
  const arrowLiveliness = useAppStore((s) => s.arrowLiveliness);
  const strokes = useAppStore((s) => s.strokes);
  const addStroke = useAppStore((s) => s.addStroke);
  const undo = useAppStore((s) => s.undo);
  const redo = useAppStore((s) => s.redo);
  const canUndo = useAppStore((s) => s.past.length > 0);
  const canRedo = useAppStore((s) => s.future.length > 0);
  const pushToast = useAppStore((s) => s.pushToast);

  const sourceDoc = blank ?? filled;
  const sourcePage = sourceDoc?.pages[activePage] ?? sourceDoc?.pages[0];
  const widthMm = sourcePage?.width_mm ?? settings.page.width_mm;
  const heightMm = sourcePage?.height_mm ?? settings.page.height_mm;
  const sheetW = widthMm * CSS_PX_PER_MM * zoom;
  const sheetH = heightMm * CSS_PX_PER_MM * zoom;

  const blankPage = blank?.pages[activePage] ?? blank?.pages[0];
  const filledPage = filled?.pages[activePage] ?? filled?.pages[0];

  const fitToViewport = useCallback(() => {
    const el = viewportRef.current;
    if (!el) return;
    const rect = el.getBoundingClientRect();
    if (rect.width < 40 || rect.height < 40) return;
    const fit = Math.min(
      (rect.width - 96) / (widthMm * CSS_PX_PER_MM),
      (rect.height - 120) / (heightMm * CSS_PX_PER_MM),
    );
    setZoom(clamp(fit, 0.25, 2));
    setPan({ x: 0, y: 0 });
  }, [widthMm, heightMm, setZoom]);

  useLayoutEffect(() => {
    fitToViewport();
  }, [fitToViewport, fitRequestId]);

  // Non-passive wheel listener: Ctrl/Cmd+wheel = smooth zoom, wheel = pan.
  useEffect(() => {
    const el = viewportRef.current;
    if (!el) return;
    const onWheel = (e: WheelEvent) => {
      e.preventDefault();
      if (e.ctrlKey || e.metaKey) {
        const factor = Math.exp(-e.deltaY * 0.0016);
        setZoom(useAppStore.getState().zoom * factor);
      } else {
        setPan((p) => ({ x: p.x - e.deltaX, y: p.y - e.deltaY }));
      }
    };
    el.addEventListener('wheel', onWheel, { passive: false });
    return () => el.removeEventListener('wheel', onWheel);
  }, [setZoom]);

  const toSheetMm = (clientX: number, clientY: number): PointMm | null => {
    const rect = sheetRef.current?.getBoundingClientRect();
    if (!rect) return null;
    return [
      ((clientX - rect.left) / rect.width) * widthMm,
      ((clientY - rect.top) / rect.height) * heightMm,
    ];
  };

  const safeZone = {
    leftMm: settings.margin_left_mm,
    topMm: settings.clip_top_mm,
    rightMm: widthMm - settings.margin_right_mm,
    bottomMm: heightMm - settings.margin_bottom_mm,
  };
  const clipViolation = useMemo(
    () => findSafeZoneViolation(strokes, activePage, safeZone),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [strokes, activePage, widthMm, heightMm, settings],
  );

  const ink = INK_PRESETS[settings.ink_preset];
  const pageStrokes = useMemo(
    () => strokes.filter((s) => s.pageIndex === activePage),
    [strokes, activePage],
  );

  const hairlineMm = 1 / (CSS_PX_PER_MM * zoom);
  const showOriginalOverlay = Boolean(filledPage) && (holdingOriginal || wipeEnabled);

  const handleSheetPointerDown = (e: React.PointerEvent<HTMLDivElement>) => {
    if (e.button === 1 || activeTool === 'pan') {
      e.preventDefault();
      (e.currentTarget as HTMLDivElement).setPointerCapture(e.pointerId);
      panDragRef.current = { startX: e.clientX, startY: e.clientY, panX: pan.x, panY: pan.y };
      return;
    }
    if (activeTool === 'arrow' && e.button === 0) {
      const pt = toSheetMm(e.clientX, e.clientY);
      if (!pt) return;
      (e.currentTarget as HTMLDivElement).setPointerCapture(e.pointerId);
      drawingRef.current = [pt];
      setDraftPoints([pt]);
    }
  };

  const handleSheetPointerMove = (e: React.PointerEvent<HTMLDivElement>) => {
    if (panDragRef.current) {
      const d = panDragRef.current;
      setPan({ x: d.panX + (e.clientX - d.startX), y: d.panY + (e.clientY - d.startY) });
      return;
    }
    const pt = toSheetMm(e.clientX, e.clientY);
    if (pt) setCursorMm({ x: pt[0], y: pt[1] });
    if (drawingRef.current && pt) {
      const last = drawingRef.current[drawingRef.current.length - 1];
      if (Math.hypot(pt[0] - last[0], pt[1] - last[1]) >= 0.35) {
        drawingRef.current.push(pt);
        setDraftPoints([...drawingRef.current]);
      }
    }
  };

  const handleSheetPointerUp = (e: React.PointerEvent<HTMLDivElement>) => {
    if (panDragRef.current) {
      panDragRef.current = null;
      return;
    }
    if (drawingRef.current) {
      const end = toSheetMm(e.clientX, e.clientY);
      const pts = [...drawingRef.current];
      if (end && pts.length >= 1) {
        const last = pts[pts.length - 1];
        if (Math.hypot(end[0] - last[0], end[1] - last[1]) > 0.2) pts.push(end);
      }
      drawingRef.current = null;
      setDraftPoints(null);
      if (pts.length >= 2) {
        addStroke(activePage, pts);
        if (
          pts.some(
            ([x, y]) =>
              y < settings.clip_top_mm ||
              x < settings.margin_left_mm ||
              x > widthMm - settings.margin_right_mm ||
              y > heightMm - settings.margin_bottom_mm,
          )
        ) {
          pushToast('Линия заходит за безопасную зону плоттера', 'warning');
        }
      }
    }
  };

  const liveDraft = draftPoints ? applyHandLiveliness(draftPoints, arrowLiveliness) : null;
  const liveHeads = liveDraft ? arrowHeadSegments(liveDraft) : [];

  return (
    <div
      ref={viewportRef}
      data-testid="sheet-viewport"
      className="relative h-full w-full overflow-hidden bg-canvas"
      onPointerLeave={() => setCursorMm(null)}
    >
      {/* Top-left HUD */}
      <div className="pointer-events-none absolute left-4 top-3.5 z-20 flex items-center gap-2">
        <div className="glass pointer-events-auto flex h-7 items-center gap-2 rounded-full border border-hairline px-3 text-[11.5px] shadow-sm">
          <span className="font-medium text-primary">{sourceDoc?.page_formats[0] ?? settings.page.name}</span>
          <span className="h-3 w-px bg-hairline" />
          <CursorReadout widthMm={widthMm} heightMm={heightMm} />
        </div>
        {clipViolation && layers.safeZone.visible && (
          <div className="glass pointer-events-auto flex h-7 items-center gap-1.5 rounded-full border border-warning/30 px-2.5 text-[11.5px] text-warning shadow-sm">
            <AlertTriangle size={13} strokeWidth={1.9} />
            <span>Штрих заходит под клипсу / поля</span>
          </div>
        )}
      </div>

      {/* Top-center tool pill */}
      <div className="glass absolute left-1/2 top-3 z-20 flex -translate-x-1/2 items-center gap-0.5 rounded-[12px] border border-hairline p-1 shadow-card">
        <IconButton
          size="sm"
          icon={MousePointer2}
          label="Выделение (V)"
          active={activeTool === 'select'}
          onClick={() => setActiveTool('select')}
        />
        <IconButton
          size="sm"
          icon={MoveUpRight}
          label="Выносная линия-стрелка (A)"
          active={activeTool === 'arrow'}
          onClick={() => setActiveTool('arrow')}
        />
        <IconButton
          size="sm"
          icon={Hand}
          label="Панорамирование (H)"
          active={activeTool === 'pan'}
          onClick={() => setActiveTool('pan')}
        />
        <div className="mx-1 h-4 w-px bg-hairline" />
        <IconButton size="sm" icon={Undo2} label="Отменить (Ctrl+Z)" disabled={!canUndo} onClick={undo} />
        <IconButton size="sm" icon={Redo2} label="Повторить (Ctrl+Shift+Z)" disabled={!canRedo} onClick={redo} />
      </div>

      {/* Centered A4 sheet in real mm */}
      <div
        ref={sheetRef}
        onPointerDown={handleSheetPointerDown}
        onPointerMove={handleSheetPointerMove}
        onPointerUp={handleSheetPointerUp}
        onPointerCancel={handleSheetPointerUp}
        className={cn(
          'absolute left-1/2 top-1/2 select-none overflow-hidden bg-white shadow-sheet',
          activeTool === 'arrow' ? 'cursor-crosshair' : activeTool === 'pan' ? 'cursor-grab active:cursor-grabbing' : 'cursor-default',
        )}
        style={{
          width: `${sheetW}px`,
          height: `${sheetH}px`,
          transform: `translate(calc(-50% + ${pan.x}px), calc(-50% + ${pan.y}px))`,
          touchAction: 'none',
        }}
      >
        {/* Layer 1: Blank PDF underlay */}
        {blankPage && layers.blank.visible && !holdingOriginal && (
          <img
            src={blankPage.preview_url}
            alt="Пустой бланк"
            draggable={false}
            className="pointer-events-none absolute inset-0 h-full w-full"
            style={{ opacity: layers.blank.opacity }}
          />
        )}

        {/* Layer 2: Original filled PDF (adjustable opacity) */}
        {filledPage && layers.original.visible && !holdingOriginal && (
          <img
            src={filledPage.preview_url}
            alt="Исходный заполненный PDF"
            draggable={false}
            className="pointer-events-none absolute inset-0 h-full w-full"
            style={{ opacity: layers.original.opacity }}
          />
        )}

        {/* Empty-sheet subtle watermark */}
        {!blankPage && !filledPage && (
          <div className="pointer-events-none absolute inset-0 flex items-center justify-center">
            <div className="text-center text-[#C7C7CC]">
              <p className="text-[15px] font-medium">Чистый лист {settings.page.name}</p>
              <p className="mt-1 text-[12px]">Загрузите бланк во вкладке «Импорт» или начните с выносной линии</p>
            </div>
          </div>
        )}

        {/* SVG vector stack in millimetres */}
        <svg
          viewBox={`0 0 ${widthMm} ${heightMm}`}
          width={sheetW}
          height={sheetH}
          className="pointer-events-none absolute inset-0 overflow-visible"
        >
          {/* Layer 3: Detected writing guides (populated by Stage 2 analyzer) */}
          {layers.guides.visible && (
            <g id="layer-guides" opacity={layers.guides.opacity} />
          )}

          {/* Layer 4: Plotter safe zone & top clip */}
          {layers.safeZone.visible && (
            <g id="layer-safe-zone" opacity={layers.safeZone.opacity}>
              {settings.clip_top_mm > 0 && (
                <>
                  <rect
                    x={0}
                    y={0}
                    width={widthMm}
                    height={settings.clip_top_mm}
                    className="clip-hatch"
                  />
                  <line
                    x1={0}
                    y1={settings.clip_top_mm}
                    x2={widthMm}
                    y2={settings.clip_top_mm}
                    stroke="#FF9500"
                    strokeWidth={hairlineMm * 1.2}
                    strokeDasharray={`${2.2 / zoom} ${1.4 / zoom}`}
                  />
                  {zoom > 0.45 && (
                    <text
                      x={widthMm / 2}
                      y={Math.max(3.2, settings.clip_top_mm - 2.2)}
                      textAnchor="middle"
                      fill="#D67D00"
                      fontSize={2.9}
                      fontFamily="-apple-system, 'Segoe UI', sans-serif"
                    >
                      {`Зона металлической клипсы · ${settings.clip_top_mm.toFixed(1)} мм`}
                    </text>
                  )}
                </>
              )}
              <rect
                x={safeZone.leftMm}
                y={safeZone.topMm}
                width={Math.max(0, safeZone.rightMm - safeZone.leftMm)}
                height={Math.max(0, safeZone.bottomMm - safeZone.topMm)}
                fill="none"
                stroke={clipViolation ? '#FF3B30' : '#FF9500'}
                strokeOpacity={0.65}
                strokeWidth={hairlineMm}
                strokeDasharray={`${1.8 / zoom} ${1.4 / zoom}`}
              />
            </g>
          )}

          {/* Layer 5: Handwriting / callout strokes */}
          {layers.handwriting.visible && !holdingOriginal && (
            <g
              id="layer-handwriting"
              opacity={layers.handwriting.opacity}
              fill="none"
              stroke={ink.color}
              strokeWidth={ink.widthMm}
              strokeLinecap="round"
              strokeLinejoin="round"
            >
              {pageStrokes.map((stroke) => {
                const lively = applyHandLiveliness(stroke.points, arrowLiveliness);
                const heads = arrowHeadSegments(lively);
                return (
                  <g key={stroke.id}>
                    <path d={polylineToPath(lively)} />
                    {heads.map(([a, b], idx) => (
                      <path key={idx} d={polylineToPath([a, b])} />
                    ))}
                  </g>
                );
              })}
              {liveDraft && (
                <g opacity={0.85}>
                  <path d={polylineToPath(liveDraft)} />
                  {liveHeads.map(([a, b], idx) => (
                    <path key={idx} d={polylineToPath([a, b])} />
                  ))}
                </g>
              )}
            </g>
          )}

          {/* Layer 6: Plotter trajectory (Pen Up dashed grey + start/finish markers) */}
          {layers.trajectory.visible && !holdingOriginal && pageStrokes.length > 0 && (
            <g id="layer-trajectory" opacity={layers.trajectory.opacity}>
              {pageStrokes.slice(1).map((stroke, i) => {
                const prev = pageStrokes[i].points[pageStrokes[i].points.length - 1];
                const next = stroke.points[0];
                return (
                  <line
                    key={stroke.id}
                    x1={prev[0]}
                    y1={prev[1]}
                    x2={next[0]}
                    y2={next[1]}
                    stroke="#8E8E93"
                    strokeWidth={hairlineMm}
                    strokeDasharray={`${1.2 / zoom} ${0.9 / zoom}`}
                  />
                );
              })}
              <circle
                cx={pageStrokes[0].points[0][0]}
                cy={pageStrokes[0].points[0][1]}
                r={1.1}
                fill="#34C759"
                stroke="#FFFFFF"
                strokeWidth={hairlineMm}
              />
              <circle
                cx={pageStrokes[pageStrokes.length - 1].points.at(-1)![0]}
                cy={pageStrokes[pageStrokes.length - 1].points.at(-1)![1]}
                r={1.1}
                fill="#FF3B30"
                stroke="#FFFFFF"
                strokeWidth={hairlineMm}
              />
            </g>
          )}
        </svg>

        {/* Before/After original overlay (hold Space/Tab or wipe curtain) */}
        {showOriginalOverlay && filledPage && (
          <div
            className="pointer-events-none absolute inset-0 overflow-hidden"
            style={
              wipeEnabled && !holdingOriginal
                ? { clipPath: `inset(0 ${100 - wipePercent}% 0 0)` }
                : undefined
            }
          >
            <img
              src={filledPage.preview_url}
              alt="Оригинал для сравнения"
              draggable={false}
              className="h-full w-full"
            />
            <span className="absolute left-3 top-3 rounded-full bg-black/65 px-2.5 py-0.5 text-[11px] font-medium text-white backdrop-blur-sm">
              Оригинал
            </span>
          </div>
        )}
        {wipeEnabled && !holdingOriginal && filledPage && (
          <div
            className="pointer-events-none absolute inset-y-0 z-10 w-[2px] bg-accent shadow-[0_0_0_1px_rgba(255,255,255,0.6)]"
            style={{ left: `${wipePercent}%` }}
          />
        )}
      </div>

      {/* Wipe slider */}
      {wipeEnabled && filledPage && !holdingOriginal && (
        <div className="glass absolute bottom-[68px] left-1/2 z-20 flex w-[240px] -translate-x-1/2 items-center gap-2 rounded-full border border-hairline px-3 py-1.5 shadow-card">
          <span className="text-[11px] text-secondary">До</span>
          <input
            type="range"
            aria-label="Шторка До / После"
            min={0}
            max={100}
            value={wipePercent}
            onChange={(e) => setWipePercent(Number(e.target.value))}
            className="mac-slider"
            style={{ '--fill': `${wipePercent}%` } as React.CSSProperties}
          />
          <span className="text-[11px] text-secondary">После</span>
        </div>
      )}

      {/* Bottom floating pill: zoom & Before/After */}
      <div className="glass absolute bottom-4 left-1/2 z-20 flex -translate-x-1/2 items-center gap-1 rounded-full border border-hairline p-1 shadow-card">
        <IconButton size="sm" icon={Minus} label="Уменьшить" onClick={() => setZoom(zoom / 1.15)} />
        <button
          type="button"
          title="Масштаб 100%"
          onClick={() => setZoom(1)}
          className="tnum h-7 min-w-[50px] rounded-[7px] px-1 text-[12px] font-medium text-primary transition-colors hover:bg-[var(--bg-hover)]"
        >
          {Math.round(zoom * 100)}%
        </button>
        <IconButton size="sm" icon={Plus} label="Увеличить" onClick={() => setZoom(zoom * 1.15)} />
        <IconButton size="sm" icon={Maximize2} label="Вписать лист в окно" onClick={requestFit} />
        {filledPage && (
          <>
            <div className="mx-1 h-4 w-px bg-hairline" />
            <button
              type="button"
              title="Сравнение До / После (или удерживайте Space)"
              onClick={() => setWipeEnabled(!wipeEnabled)}
              className={cn(
                'inline-flex h-7 items-center gap-1.5 rounded-full px-2.5 text-[12px] font-medium transition-colors',
                wipeEnabled ? 'bg-accent text-white' : 'text-secondary hover:bg-[var(--bg-hover)] hover:text-primary',
              )}
            >
              <Columns2 size={13.5} strokeWidth={1.8} />
              <span>До / После</span>
            </button>
          </>
        )}
      </div>
    </div>
  );
}
