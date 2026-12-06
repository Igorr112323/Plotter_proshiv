import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import {
  AlertTriangle,
  Columns2,
  FilePenLine,
  Hand,
  Loader2,
  Maximize2,
  Minus,
  MousePointer2,
  MoveUpRight,
  PenLine,
  Plus,
  Redo2,
  RefreshCw,
  SquareDashed,
  Undo2,
  X,
} from 'lucide-react';
import { useAppStore } from '../../store/useAppStore';
import { useHandwritingStore } from '../../store/useHandwritingStore';
import { blockNeedsReview, usePipelineStore } from '../../store/usePipelineStore';
import { CSS_PX_PER_MM, clamp, formatMm } from '../../lib/units';
import { resolvePen } from '../../lib/ink';
import { BLOCK_KIND_META } from '../../lib/blockMeta';
import {
  applyHandLiveliness,
  arrowHeadSegments,
  findSafeZoneViolation,
  polylineToPath,
  type PointMm,
} from '../../lib/geometry';
import type { RectMm } from '../../lib/types';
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
  const [excludeDraft, setExcludeDraft] = useState<RectMm | null>(null);
  const drawingRef = useRef<PointMm[] | null>(null);
  const excludeStartRef = useRef<PointMm | null>(null);
  const panDragRef = useRef<{ startX: number; startY: number; panX: number; panY: number } | null>(null);

  const blank = useAppStore((s) => s.blank);
  const filled = useAppStore((s) => s.filled);
  const activePage = useAppStore((s) => s.activePage);
  const settings = useAppStore((s) => s.settings);
  const analysis = useAppStore((s) => s.analysis);
  const analyzing = useAppStore((s) => s.analyzing);
  const selectedBlockId = useAppStore((s) => s.selectedBlockId);
  const selectBlock = useAppStore((s) => s.selectBlock);
  const exclusions = useAppStore((s) => s.exclusions);
  const addExclusion = useAppStore((s) => s.addExclusion);
  const clearExclusions = useAppStore((s) => s.clearExclusions);
  const showVectorCallouts = useAppStore((s) => s.showVectorCallouts);
  const runAnalysis = useAppStore((s) => s.runAnalysis);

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
  const setActiveTab = useAppStore((s) => s.setActiveTab);

  const demoEnabled = useHandwritingStore((s) => s.state?.demo_enabled ?? false);
  const includeTable = useHandwritingStore((s) => s.state?.include_table ?? true);
  const gravityOffset = useAppStore((s) => s.settings.gravity.baseline_offset_mm);
  const gravityEnabled = useAppStore((s) => s.settings.gravity.enabled);
  const pipelinePage = usePipelineStore((s) => s.page);
  const pipelineLoading = usePipelineStore((s) => s.loading);
  const pipelineRebuilding = usePipelineStore((s) => s.rebuilding);
  const setProofreadOpen = usePipelineStore((s) => s.setProofreadOpen);
  const rebuildPipeline = usePipelineStore((s) => s.rebuild);
  const usePipelineFlag = useHandwritingStore((s) => s.state?.use_pipeline ?? false);
  const hwActiveProfile = useHandwritingStore((s) => s.state?.active_profile ?? null);
  const sheetPreview = useHandwritingStore((s) => s.sheetPreview);
  const sheetLoading = useHandwritingStore((s) => s.sheetLoading);
  const patchDemo = useHandwritingStore((s) => s.patchDemo);
  const rerollSheet = useHandwritingStore((s) => s.rerollSheet);

  const analysisPage = analysis?.pages[activePage] ?? analysis?.pages[0] ?? null;
  const sourceDoc = blank ?? filled;
  const sourcePage = sourceDoc?.pages[activePage] ?? sourceDoc?.pages[0];
  const widthMm = sourcePage?.width_mm ?? analysisPage?.width_mm ?? settings.page.width_mm;
  const heightMm = sourcePage?.height_mm ?? analysisPage?.height_mm ?? settings.page.height_mm;
  const sheetW = widthMm * CSS_PX_PER_MM * zoom;
  const sheetH = heightMm * CSS_PX_PER_MM * zoom;

  const blankPage = blank?.pages[activePage] ?? blank?.pages[0];
  const filledPage = filled?.pages[activePage] ?? filled?.pages[0];
  const filledImageUrl = analysisPage?.artifacts.aligned ?? filledPage?.preview_url;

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
      clamp(((clientX - rect.left) / rect.width) * widthMm, 0, widthMm),
      clamp(((clientY - rect.top) / rect.height) * heightMm, 0, heightMm),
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

  const hwPenPreset = useHandwritingStore((s) => s.state?.pen_preset ?? s.state?.active_profile?.pen_preset);
  const hwPenWidth = useHandwritingStore((s) => s.state?.pen_width_mm);
  const hwInkColor = useHandwritingStore((s) => s.state?.ink_color);
  const hwInkOpacity = useHandwritingStore((s) => s.state?.ink_opacity);
  const resolvedPen = resolvePen(settings.ink_preset, hwPenPreset);
  const ink = {
    color: hwInkColor || resolvedPen.color,
    widthMm: hwPenWidth ?? resolvedPen.widthMm,
    opacity: hwInkOpacity ?? resolvedPen.opacity,
  };
  const pageStrokes = useMemo(
    () => strokes.filter((s) => s.pageIndex === activePage),
    [strokes, activePage],
  );
  const calloutBlocks = useMemo(
    () => analysisPage?.blocks.filter((b) => b.kind === 'callout_drawing' && b.strokes_mm.length > 0) ?? [],
    [analysisPage],
  );
  const activePipeline =
    usePipelineFlag && !demoEnabled && pipelinePage && pipelinePage.page_index === activePage
      ? pipelinePage
      : null;
  const pipelineBlocks = useMemo(() => activePipeline?.blocks ?? [], [activePipeline]);
  const pipelineChains = useMemo(
    () =>
      pipelineBlocks
        .filter((b) => b.source_mode !== 'skip')
        .flatMap((b) => b.strokes_mm),
    [pipelineBlocks],
  );
  const pipelinePaths = useMemo(
    () => pipelineChains.map((pts) => polylineToPath(pts)),
    [pipelineChains],
  );
  const selectedPipelineBlock = useMemo(
    () => pipelineBlocks.find((b) => b.id === selectedBlockId) ?? null,
    [pipelineBlocks, selectedBlockId],
  );
  const selectedStage2Block = useMemo(
    () => analysisPage?.blocks.find((b) => b.id === selectedBlockId) ?? null,
    [analysisPage, selectedBlockId],
  );
  const selectedBlock = selectedPipelineBlock ?? selectedStage2Block;
  const activeSheetPreview =
    demoEnabled && sheetPreview && sheetPreview.page_index === activePage ? sheetPreview : null;
  const demoChains = useMemo(() => activeSheetPreview?.strokes_mm ?? [], [activeSheetPreview]);
  const demoPaths = useMemo(() => demoChains.map((pts) => polylineToPath(pts)), [demoChains]);
  const showInkLayer = layers.handwriting.visible;
  const trajectoryChains = useMemo(
    () => {
      if (!showInkLayer) return [];
      const callouts = activePipeline || !showVectorCallouts ? [] : calloutBlocks;
      return [
        ...pipelineChains,
        ...demoChains,
        ...callouts.flatMap((b) => b.strokes_mm),
        ...pageStrokes.map((s) => s.points),
      ];
    },
    [showInkLayer, activePipeline, showVectorCallouts, calloutBlocks, pipelineChains, demoChains, pageStrokes],
  );
  const penUpSegments = useMemo(
    () =>
      trajectoryChains.slice(1).map((pts, i) => {
        const prev = trajectoryChains[i][trajectoryChains[i].length - 1];
        return [prev, pts[0]] as const;
      }),
    [trajectoryChains],
  );

  const hairlineMm = 1 / (CSS_PX_PER_MM * zoom);
  const labelFontMm = 9.5 / (CSS_PX_PER_MM * zoom);
  const showOriginalOverlay = Boolean(filledImageUrl) && (holdingOriginal || wipeEnabled);

  const handleSheetPointerDown = (e: React.PointerEvent<HTMLDivElement>) => {
    if (e.button === 1 || activeTool === 'pan') {
      e.preventDefault();
      e.currentTarget.setPointerCapture(e.pointerId);
      panDragRef.current = { startX: e.clientX, startY: e.clientY, panX: pan.x, panY: pan.y };
      return;
    }
    const pt = toSheetMm(e.clientX, e.clientY);
    if (!pt) return;

    if (activeTool === 'exclude' && e.button === 0) {
      e.currentTarget.setPointerCapture(e.pointerId);
      excludeStartRef.current = pt;
      setExcludeDraft({ x0: pt[0], y0: pt[1], x1: pt[0], y1: pt[1] });
      return;
    }
    if (activeTool === 'arrow' && e.button === 0) {
      e.currentTarget.setPointerCapture(e.pointerId);
      drawingRef.current = [pt];
      setDraftPoints([pt]);
      return;
    }
    if (activeTool === 'select' && e.button === 0) {
      selectBlock(null);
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
    if (excludeStartRef.current && pt) {
      const s = excludeStartRef.current;
      setExcludeDraft({
        x0: Math.min(s[0], pt[0]),
        y0: Math.min(s[1], pt[1]),
        x1: Math.max(s[0], pt[0]),
        y1: Math.max(s[1], pt[1]),
      });
      return;
    }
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
    if (excludeStartRef.current) {
      excludeStartRef.current = null;
      const rect = excludeDraft;
      setExcludeDraft(null);
      if (rect && rect.x1 - rect.x0 >= 1 && rect.y1 - rect.y0 >= 1) {
        void addExclusion(rect);
      }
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
  const cursorClass =
    activeTool === 'arrow' || activeTool === 'exclude'
      ? 'cursor-crosshair'
      : activeTool === 'pan'
        ? 'cursor-grab active:cursor-grabbing'
        : 'cursor-default';

  return (
    <div
      ref={viewportRef}
      data-testid="sheet-viewport"
      className="relative h-full w-full overflow-hidden bg-canvas"
      onPointerLeave={() => setCursorMm(null)}
    >
      {/* Top-left HUD */}
      <div className="pointer-events-none absolute left-4 top-3.5 z-20 flex flex-wrap items-center gap-2">
        <div className="glass pointer-events-auto flex h-7 items-center gap-2 rounded-full border border-hairline px-3 text-[11.5px] shadow-sm">
          <span className="font-medium text-primary">{sourceDoc?.page_formats[0] ?? settings.page.name}</span>
          <span className="h-3 w-px bg-hairline" />
          <CursorReadout widthMm={widthMm} heightMm={heightMm} />
        </div>
        {analyzing && (
          <div className="glass flex h-7 items-center gap-1.5 rounded-full border border-accent/25 px-2.5 text-[11.5px] text-accent shadow-sm">
            <Loader2 size={12.5} strokeWidth={1.9} className="animate-spin-slow" />
            <span>Анализ PDF…</span>
          </div>
        )}
        {clipViolation && layers.safeZone.visible && (
          <div className="glass pointer-events-auto flex h-7 items-center gap-1.5 rounded-full border border-warning/30 px-2.5 text-[11.5px] text-warning shadow-sm">
            <AlertTriangle size={13} strokeWidth={1.9} />
            <span>Штрих заходит под клипсу / поля</span>
          </div>
        )}
        {exclusions.length > 0 && (
          <button
            type="button"
            onClick={() => void clearExclusions()}
            className="glass pointer-events-auto flex h-7 items-center gap-1.5 rounded-full border border-danger/25 px-2.5 text-[11.5px] text-danger shadow-sm transition-colors hover:bg-danger/10"
            title="Сбросить все исключённые зоны"
          >
            <SquareDashed size={12.5} strokeWidth={1.8} />
            <span className="tnum">Исключено: {exclusions.length}</span>
            <X size={12} strokeWidth={2} />
          </button>
        )}
        {demoEnabled && (
          <div className="glass pointer-events-auto flex h-7 items-center gap-1.5 rounded-full border border-accent/25 px-2.5 text-[11.5px] text-accent shadow-sm">
            {sheetLoading ? (
              <Loader2 size={12.5} strokeWidth={1.9} className="animate-spin-slow" />
            ) : (
              <PenLine size={12.5} strokeWidth={1.9} />
            )}
            <span>Синтез КРН-2.1{activeSheetPreview ? ` · ${activeSheetPreview.lines.length} строк` : ''}</span>
          </div>
        )}
      </div>

      {/* Top-center tool pill */}
      <div className="glass absolute left-1/2 top-3 z-20 flex -translate-x-1/2 items-center gap-0.5 rounded-[12px] border border-hairline p-1 shadow-card">
        <IconButton
          size="sm"
          icon={MousePointer2}
          label="Выделение блоков (V)"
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
        <IconButton
          size="sm"
          icon={SquareDashed}
          label="Исключить зону из рукописи рамкой (E)"
          active={activeTool === 'exclude'}
          disabled={!filled}
          onClick={() => setActiveTool('exclude')}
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
          cursorClass,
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

        {/* Layer 1b: Extracted ink mask RGBA overlay */}
        {analysisPage?.artifacts.mask && layers.inkMask.visible && !holdingOriginal && (
          <img
            src={analysisPage.artifacts.mask}
            alt="Выделенная маска чернил"
            draggable={false}
            className="pointer-events-none absolute inset-0 h-full w-full"
            style={{ opacity: layers.inkMask.opacity }}
          />
        )}

        {/* Layer 2: Aligned original filled PDF */}
        {filledImageUrl && layers.original.visible && !holdingOriginal && (
          <img
            src={filledImageUrl}
            alt="Исходный заполненный PDF (выровненный)"
            draggable={false}
            className="pointer-events-none absolute inset-0 h-full w-full"
            style={{ opacity: layers.original.opacity }}
          />
        )}

        {!blankPage && !filledPage && (
          <div className="pointer-events-none absolute inset-0 flex items-center justify-center px-6">
            <div className="text-center text-[#AEAEB2]">
              <p className="text-[15px] font-medium">Чистый лист {settings.page.name}</p>
              <p className="mt-1.5 text-[12px] leading-relaxed">
                Загрузите ваши PDF во вкладке «Импорт» или нажмите
                <button
                  type="button"
                  onClick={(e) => {
                    e.stopPropagation();
                    const hasDocs = Boolean(useAppStore.getState().blank || useAppStore.getState().filled);
                    if (hasDocs) void runAnalysis();
                    else useAppStore.getState().setActiveTab('import');
                  }}
                  className="pointer-events-auto mx-1 text-accent hover:underline"
                >
                  «Демо «Косилка КРН-2.1»»
                </button>
                для мгновенной проверки на реальном бланке
              </p>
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
          <defs>
            <pattern id="exclude-hatch" width="2" height="2" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
              <line x1="0" y1="0" x2="0" y2="2" stroke="#FF3B30" strokeWidth="0.35" strokeOpacity="0.35" />
            </pattern>
          </defs>

          {/* Layer 3: Real detected writing lines & table cells */}
          {analysisPage && layers.guides.visible && !holdingOriginal && (
            <g id="layer-guides" opacity={layers.guides.opacity}>
              {analysisPage.tables.map((tbl) =>
                tbl.cells.map((cell) => {
                  const [x0, y0, x1, y1] = cell.bbox_mm;
                  return (
                    <g key={cell.id}>
                      {cell.is_header ? (
                        <rect x={x0} y={y0} width={x1 - x0} height={y1 - y0} fill="#007AFF" fillOpacity={0.05} />
                      ) : (
                        <>
                          <rect
                            x={x0}
                            y={y0}
                            width={x1 - x0}
                            height={y1 - y0}
                            fill="#AF52DE"
                            fillOpacity={0.025}
                            stroke="#AF52DE"
                            strokeOpacity={0.45}
                            strokeWidth={hairlineMm}
                            strokeDasharray={`${1.6 / zoom} ${1.2 / zoom}`}
                          />
                          {cell.virtual_lines.map((vl) => (
                            <line
                              key={vl.row_index}
                              x1={vl.x0_mm}
                              y1={vl.y_bottom_mm}
                              x2={vl.x1_mm}
                              y2={vl.y_bottom_mm}
                              stroke="#AF52DE"
                              strokeOpacity={0.28}
                              strokeWidth={hairlineMm}
                              strokeDasharray={`${0.5 / zoom} ${1.1 / zoom}`}
                            />
                          ))}
                        </>
                      )}
                    </g>
                  );
                }),
              )}
              {analysisPage.lines.map((ln) => {
                const isTargetOfSelected = selectedBlock?.line_id === ln.id;
                return (
                  <g key={ln.id}>
                    <line
                      x1={ln.x0_mm}
                      y1={ln.y_bottom_mm}
                      x2={ln.x1_mm}
                      y2={ln.y_bottom_mm}
                      stroke={isTargetOfSelected ? '#28A745' : '#007AFF'}
                      strokeOpacity={isTargetOfSelected ? 0.95 : 0.55}
                      strokeWidth={hairlineMm * (isTargetOfSelected ? 1.8 : 1)}
                      strokeDasharray={`${1.8 / zoom} ${1.1 / zoom}`}
                    />
                    <text
                      x={Math.max(1.5, ln.x0_mm - 1.8)}
                      y={ln.y_bottom_mm + labelFontMm * 0.32}
                      textAnchor="end"
                      fill={isTargetOfSelected ? '#28A745' : '#007AFF'}
                      fillOpacity={0.8}
                      fontSize={labelFontMm}
                      fontFamily="-apple-system, 'Segoe UI', sans-serif"
                    >
                      {ln.row_in_section + 1}
                    </text>
                  </g>
                );
              })}
            </g>
          )}

          {/* Excluded zones */}
          {exclusions.map((rect, i) => (
            <g key={`${rect.x0}-${rect.y0}-${i}`}>
              <rect
                x={rect.x0}
                y={rect.y0}
                width={rect.x1 - rect.x0}
                height={rect.y1 - rect.y0}
                fill="url(#exclude-hatch)"
                stroke="#FF3B30"
                strokeOpacity={0.55}
                strokeWidth={hairlineMm}
                strokeDasharray={`${1.5 / zoom} ${1 / zoom}`}
              />
            </g>
          ))}
          {excludeDraft && (
            <rect
              x={excludeDraft.x0}
              y={excludeDraft.y0}
              width={excludeDraft.x1 - excludeDraft.x0}
              height={excludeDraft.y1 - excludeDraft.y0}
              fill="#FF3B30"
              fillOpacity={0.12}
              stroke="#FF3B30"
              strokeWidth={hairlineMm * 1.5}
            />
          )}

          {/* Layer 4: Plotter safe zone & top clip */}
          {layers.safeZone.visible && (
            <g id="layer-safe-zone" opacity={layers.safeZone.opacity}>
              {settings.clip_top_mm > 0 && (
                <>
                  <rect x={0} y={0} width={widthMm} height={settings.clip_top_mm} className="clip-hatch" />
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

          {/* Layer 5: Single-line handwriting (vectorized callouts + user arrows) */}
          {layers.handwriting.visible && !holdingOriginal && (
            <g
              id="layer-handwriting"
              opacity={layers.handwriting.opacity * ink.opacity}
              fill="none"
              stroke={ink.color}
              strokeWidth={ink.widthMm}
              strokeLinecap="round"
              strokeLinejoin="round"
            >
              {pipelinePaths.map((d, i) => (
                <path key={`pipe-${i}`} d={d} data-pipeline-stroke={i} />
              ))}
              {demoPaths.map((d, i) => (
                <path key={`demo-${i}`} d={d} data-demo-stroke={i} />
              ))}
              {!activePipeline && showVectorCallouts &&
                calloutBlocks.map((blk) =>
                  blk.strokes_mm.map((poly, i) => (
                    <path
                      key={`${blk.id}-${i}`}
                      d={polylineToPath(poly)}
                      opacity={selectedBlockId && selectedBlockId !== blk.id ? 0.75 : 1}
                    />
                  )),
                )}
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
          {layers.trajectory.visible && !holdingOriginal && trajectoryChains.length > 0 && (
            <g id="layer-trajectory" opacity={layers.trajectory.opacity}>
              {penUpSegments.map(([prev, next], i) => (
                <line
                  key={i}
                  x1={prev[0]}
                  y1={prev[1]}
                  x2={next[0]}
                  y2={next[1]}
                  stroke="#8E8E93"
                  strokeWidth={hairlineMm}
                  strokeDasharray={`${1.2 / zoom} ${0.9 / zoom}`}
                />
              ))}
              <circle
                cx={trajectoryChains[0][0][0]}
                cy={trajectoryChains[0][0][1]}
                r={1.1}
                fill="#34C759"
                stroke="#FFFFFF"
                strokeWidth={hairlineMm}
              />
              <circle
                cx={trajectoryChains[trajectoryChains.length - 1].at(-1)![0]}
                cy={trajectoryChains[trajectoryChains.length - 1].at(-1)![1]}
                r={1.1}
                fill="#FF3B30"
                stroke="#FFFFFF"
                strokeWidth={hairlineMm}
              />
            </g>
          )}

          {/* Layer 7: Interactive classified block frames (Stage 4 pipeline or Stage 2 fallback) */}
          {(activePipeline || analysisPage) && layers.blocks.visible && !holdingOriginal && activeTool !== 'exclude' && (
            <g id="layer-blocks" opacity={layers.blocks.opacity}>
              {(activePipeline ? pipelineBlocks : (analysisPage?.blocks ?? [])).map((blk) => {
                const [x0, y0, x1, y1] = blk.bbox_mm;
                const meta = BLOCK_KIND_META[blk.kind];
                const selected = blk.id === selectedBlockId;
                const dimOthers = selectedBlockId !== null && !selected;
                const pipeWarn =
                  'overflow_warning' in blk && (blk.overflow_warning || blk.collision_warning);
                const frameColor = pipeWarn ? '#FF9500' : meta.color;
                const dashed = 'source_mode' in blk && blk.source_mode === 'skip';
                return (
                  <rect
                    key={blk.id}
                    data-block-id={blk.id}
                    x={x0 - 0.3}
                    y={y0 - 0.3}
                    width={x1 - x0 + 0.6}
                    height={y1 - y0 + 0.6}
                    rx={0.45}
                    fill={frameColor}
                    fillOpacity={selected ? 0.14 : pipeWarn ? 0.08 : 0.04}
                    stroke={frameColor}
                    strokeOpacity={dimOthers ? 0.25 : selected ? 1 : pipeWarn ? 0.95 : 0.65}
                    strokeDasharray={dashed ? `${1.2 / zoom} ${0.8 / zoom}` : undefined}
                    strokeWidth={hairlineMm * (selected || pipeWarn ? 2 : 1.1)}
                    style={{
                      pointerEvents: activeTool === 'select' ? 'all' : 'none',
                      cursor: activeTool === 'select' ? 'pointer' : 'inherit',
                    }}
                    onPointerDown={(e) => {
                      if (activeTool !== 'select') return;
                      e.stopPropagation();
                      selectBlock(blk.id);
                    }}
                  >
                    <title>{`${meta.label} · ${(x1 - x0).toFixed(1)} × ${(y1 - y0).toFixed(1)} мм`}</title>
                  </rect>
                );
              })}
            </g>
          )}
        </svg>

        {/* Selected block floating tag */}
        {selectedBlock && !holdingOriginal && (
          <div
            className="absolute z-20 flex -translate-y-full items-center gap-1.5 whitespace-nowrap rounded-full px-2.5 py-1 text-[11px] font-medium text-white shadow-md"
            style={{
              ...{
                left: `${(selectedBlock.bbox_mm[0] / widthMm) * 100}%`,
                top: `${Math.max(0, (selectedBlock.bbox_mm[1] - 0.8) / heightMm) * 100}%`,
                transform: selectedBlock.bbox_mm[1] < 9 ? 'translateY(10%)' : 'translateY(-100%)',
              },
              background:
                selectedPipelineBlock &&
                (selectedPipelineBlock.overflow_warning || selectedPipelineBlock.collision_warning)
                  ? '#FF9500'
                  : BLOCK_KIND_META[selectedBlock.kind].color,
            }}
            onPointerDown={(e) => e.stopPropagation()}
          >
            <span>{BLOCK_KIND_META[selectedBlock.kind].label}</span>
            {selectedPipelineBlock
              ? selectedPipelineBlock.target_baseline_mm !== null &&
                selectedPipelineBlock.rule_y_mm !== null && (
                  <span className="tnum opacity-95">
                    {selectedPipelineBlock.rule_y_mm - selectedPipelineBlock.target_baseline_mm >= 0 ? '+' : ''}
                    {(selectedPipelineBlock.rule_y_mm - selectedPipelineBlock.target_baseline_mm).toFixed(2)} мм ·{' '}
                    {selectedPipelineBlock.source_mode === 'vectorize'
                      ? 'оригинал'
                      : selectedPipelineBlock.source_mode === 'skip'
                        ? 'скрыт'
                        : 'синтез'}
                  </span>
                )
              : 'float_above_baseline_mm' in selectedBlock &&
                selectedBlock.float_above_baseline_mm !== null &&
                selectedBlock.kind === 'lined_text' && (
                  <span className="tnum opacity-90">
                    +{selectedBlock.float_above_baseline_mm.toFixed(2)} мм над линией
                  </span>
                )}
            <button
              type="button"
              aria-label="Снять выделение блока"
              onClick={() => selectBlock(null)}
              className="rounded-full p-0.5 hover:bg-white/20"
            >
              <X size={11} strokeWidth={2.2} />
            </button>
          </div>
        )}

        {/* Before/After original overlay */}
        {showOriginalOverlay && filledImageUrl && (
          <div
            className="pointer-events-none absolute inset-0 overflow-hidden"
            style={
              wipeEnabled && !holdingOriginal
                ? { clipPath: `inset(0 ${100 - wipePercent}% 0 0)` }
                : undefined
            }
          >
            <img src={filledImageUrl} alt="Оригинал для сравнения" draggable={false} className="h-full w-full" />
            <span className="absolute left-3 top-3 rounded-full bg-black/65 px-2.5 py-0.5 text-[11px] font-medium text-white backdrop-blur-sm">
              Оригинал
            </span>
          </div>
        )}
        {wipeEnabled && !holdingOriginal && filledImageUrl && (
          <div
            className="pointer-events-none absolute inset-y-0 z-10 w-[2px] bg-accent shadow-[0_0_0_1px_rgba(255,255,255,0.6)]"
            style={{ left: `${wipePercent}%` }}
          />
        )}
      </div>

      {wipeEnabled && filledImageUrl && !holdingOriginal && (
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

      {/* Bottom-left: Stage 4 document pipeline status & proofreading entry */}
      {activePipeline && (
        <div
          data-testid="pipeline-canvas-panel"
          className="glass absolute bottom-4 left-4 z-20 w-[244px] rounded-[14px] border border-hairline p-3 shadow-card"
        >
          <div className="flex items-center justify-between gap-2">
            <div className="min-w-0">
              <p className="text-[11px] font-medium uppercase tracking-[0.04em] text-secondary">
                Конвейер документа
              </p>
              <p className="tnum mt-0.5 text-[12px] font-semibold text-primary">
                {activePipeline.blocks.length} блок. · отступ{' '}
                {gravityEnabled ? `+${gravityOffset.toFixed(2)}` : 'исх.'} мм
              </p>
            </div>
            {(pipelineLoading || pipelineRebuilding) && (
              <Loader2 size={14} className="shrink-0 animate-spin-slow text-accent" />
            )}
          </div>
          {(() => {
            const review = activePipeline.blocks.filter(blockNeedsReview).length;
            const warns = activePipeline.blocks.filter((b) => b.overflow_warning || b.collision_warning).length;
            return (
              <p className={cn('tnum mt-1 text-[11px]', warns > 0 ? 'text-warning' : 'text-secondary')}>
                {review > 0 ? `Проверить: ${review} · ` : 'Вычитано · '}
                {warns > 0 ? `⚠ предупреждений: ${warns}` : 'без коллизий'}
              </p>
            );
          })()}
          <div className="mt-2 flex gap-1.5">
            <button
              type="button"
              onClick={() => setProofreadOpen(true)}
              className="inline-flex h-7 flex-1 items-center justify-center gap-1.5 rounded-[8px] bg-accent px-2 text-[11.5px] font-medium text-white transition-colors hover:bg-accent-hover"
            >
              <FilePenLine size={12} strokeWidth={1.9} />
              Вычитка и OCR
            </button>
            <button
              type="button"
              disabled={pipelineRebuilding}
              onClick={() => void rebuildPipeline()}
              aria-label="Пересобрать страницу"
              title="Пересчитать штрихи активным почерком"
              className="inline-flex h-7 items-center justify-center rounded-[8px] border border-hairline bg-surface px-2 text-primary hover:bg-[var(--bg-hover)] disabled:opacity-60"
            >
              <RefreshCw size={12} className={pipelineRebuilding ? 'animate-spin-slow' : ''} />
            </button>
          </div>
        </div>
      )}

      {/* Bottom-left: synthesized KRN demo sheet controls */}
      {demoEnabled && (
        <div
          data-testid="demo-sheet-panel"
          className="glass absolute bottom-4 left-4 z-20 w-[252px] rounded-[14px] border border-hairline p-3 shadow-card"
        >
          <div className="flex items-center justify-between gap-2">
            <div className="min-w-0">
              <p className="text-[11px] font-medium uppercase tracking-[0.04em] text-secondary">Демо-заполнение</p>
              <button
                type="button"
                onClick={() => setActiveTab('handwriting')}
                className="mt-0.5 block max-w-[170px] truncate text-left text-[12.5px] font-semibold text-primary hover:text-accent"
                title="Открыть редактор почерка"
              >
                {activeSheetPreview?.profile_name ?? hwActiveProfile?.name ?? 'Почерк'}
              </button>
            </div>
            <button
              type="button"
              onClick={() => void patchDemo({ demo_enabled: false })}
              aria-label="Скрыть демо-заполнение"
              title="Скрыть синтезированный текст с листа"
              className="rounded-[7px] p-1 text-secondary transition-colors hover:bg-[var(--bg-hover)] hover:text-primary"
            >
              <X size={14} strokeWidth={1.9} />
            </button>
          </div>
          <button
            type="button"
            onClick={() => {
              if (!useAppStore.getState().inspectorOpen) useAppStore.getState().toggleInspector();
            }}
            className="mt-2 flex w-full items-center justify-between gap-2 rounded-[8px] border border-hairline bg-surface px-2 py-1 text-[11.5px] transition-colors hover:bg-[var(--bg-hover)]"
            title="Отступ задаётся в едином инспекторе «Посадка на строку»"
          >
            <span className="text-secondary">Отступ от линейки</span>
            <span className="tnum font-medium text-accent">
              {gravityEnabled ? `${gravityOffset >= 0 ? '+' : ''}${gravityOffset.toFixed(2)} мм` : 'выкл.'}
            </span>
          </button>
          <div className="mt-2 flex items-center gap-1.5">
            <button
              type="button"
              onClick={() => void rerollSheet()}
              disabled={sheetLoading}
              className="inline-flex h-7 flex-1 items-center justify-center gap-1.5 rounded-[8px] border border-hairline bg-surface px-2 text-[11.5px] font-medium text-primary transition-colors hover:bg-[var(--bg-hover)] disabled:opacity-60"
              title="Пересчитать вариативность штрихов тем же почерком (seed_salt)"
            >
              <RefreshCw size={12} strokeWidth={1.9} className={sheetLoading ? 'animate-spin-slow' : ''} />
              Другой разброс
            </button>
            <button
              type="button"
              onClick={() => void patchDemo({ include_table: !includeTable })}
              aria-pressed={includeTable}
              className={cn(
                'h-7 rounded-[8px] border px-2 text-[11.5px] font-medium transition-colors',
                includeTable
                  ? 'border-accent/40 bg-accent-soft/60 text-accent'
                  : 'border-hairline bg-surface text-secondary hover:text-primary',
              )}
            >
              Таблица
            </button>
          </div>
          {activeSheetPreview && (
            <p className="tnum mt-2 text-[10.5px] leading-snug text-secondary">
              {activeSheetPreview.metrics.stroke_count} штрихов · перо вниз{' '}
              {(activeSheetPreview.metrics.pen_down_mm / 1000).toFixed(2)} м · вверх{' '}
              {(activeSheetPreview.metrics.pen_up_mm / 1000).toFixed(2)} м
            </p>
          )}
        </div>
      )}

      {/* Bottom floating pill */}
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
        {filledImageUrl && (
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
