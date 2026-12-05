import { useRef, useState, type DragEvent } from 'react';
import {
  ArrowRight,
  Camera,
  CheckCircle2,
  FileArchive,
  FileCheck2,
  FileText,
  Loader2,
  RefreshCw,
  ScanLine,
  Sparkles,
  Trash2,
  UploadCloud,
  WifiOff,
} from 'lucide-react';
import { useAppStore } from '../store/useAppStore';
import type { DocumentInfo, DocumentRole } from '../lib/types';
import { cn, formatBytes } from '../lib/utils';

function describePage(doc: DocumentInfo): string {
  const page = doc.pages[0];
  if (!page) return 'Нет страниц';
  if (page.is_raster_scan) return 'Растровый скан · без текстового слоя';
  const parts: string[] = [];
  if (page.underscore_spans > 0) parts.push(`${page.underscore_spans} строк «___»`);
  if (page.drawing_count > 0) parts.push(`${page.drawing_count} векторных групп`);
  if (page.image_count > 0) parts.push(`${page.image_count} изобр.`);
  return parts.length ? parts.join(' · ') : 'Текстовый слой';
}

interface DropCardProps {
  role: DocumentRole;
  title: string;
  subtitle: string;
  recommended?: boolean;
  doc: DocumentInfo | null;
  uploading: boolean;
  onFile: (file: File) => void;
  onRemove: () => void;
}

function DropCard({ role, title, subtitle, recommended, doc, uploading, onFile, onRemove }: DropCardProps) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [dragOver, setDragOver] = useState(false);
  const pushToast = useAppStore((s) => s.pushToast);

  const handleFiles = (files: FileList | null) => {
    const file = files?.[0];
    if (!file) return;
    if (!file.name.toLowerCase().endsWith('.pdf')) {
      pushToast('Выберите файл в формате PDF', 'warning');
      return;
    }
    onFile(file);
  };

  const onDrop = (e: DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    setDragOver(false);
    handleFiles(e.dataTransfer.files);
  };

  return (
    <div
      data-testid={`dropcard-${role}`}
      onDragOver={(e) => {
        e.preventDefault();
        setDragOver(true);
      }}
      onDragLeave={() => setDragOver(false)}
      onDrop={onDrop}
      className={cn(
        'relative flex min-h-[268px] flex-col overflow-hidden rounded-card border bg-surface p-5 shadow-card transition-all duration-200 ease-apple',
        dragOver ? 'border-accent ring-4 ring-accent/10' : 'border-hairline hover:shadow-popover',
      )}
    >
      <input
        ref={inputRef}
        type="file"
        accept="application/pdf,.pdf"
        className="hidden"
        data-testid={`file-input-${role}`}
        onChange={(e) => {
          handleFiles(e.target.files);
          e.target.value = '';
        }}
      />

      <div className="flex items-start justify-between gap-2">
        <div className="flex items-center gap-2.5">
          <div
            className={cn(
              'flex h-9 w-9 items-center justify-center rounded-[10px]',
              role === 'blank' ? 'bg-success/10 text-success' : 'bg-accent-soft text-accent',
            )}
          >
            <FileText size={18} strokeWidth={1.65} />
          </div>
          <div>
            <h3 className="text-[14.5px] font-semibold tracking-[-0.01em] text-primary">{title}</h3>
            <p className="text-[12px] text-secondary">{subtitle}</p>
          </div>
        </div>
        {recommended && (
          <span className="rounded-full bg-success/10 px-2.5 py-0.5 text-[11px] font-medium text-success">
            Рекомендуется
          </span>
        )}
      </div>

      {uploading ? (
        <div className="flex flex-1 flex-col items-center justify-center gap-2.5 py-8 text-secondary">
          <Loader2 size={26} strokeWidth={1.6} className="animate-spin-slow text-accent" />
          <p className="text-[13px]">Анализ структуры PDF и рендер превью…</p>
        </div>
      ) : doc ? (
        <div className="mt-4 flex flex-1 items-center gap-4 rounded-[12px] border border-hairline bg-app/50 p-3">
          <div className="h-[132px] w-[94px] shrink-0 overflow-hidden rounded-[6px] border border-hairline bg-white shadow-sm">
            {doc.pages[0] && (
              <img
                src={doc.pages[0].preview_url}
                alt={`Превью ${doc.filename}`}
                className="h-full w-full object-cover object-top"
              />
            )}
          </div>
          <div className="min-w-0 flex-1 space-y-1.5">
            <div className="flex items-center gap-1.5 text-success">
              <FileCheck2 size={14} strokeWidth={1.8} />
              <span className="text-[12px] font-medium">Готов к анализу</span>
            </div>
            <p className="truncate text-[13px] font-medium text-primary" title={doc.filename}>
              {doc.filename}
            </p>
            <p className="tnum text-[12px] text-secondary">
              {doc.page_formats.join(', ')} · {doc.page_count} стр. · {formatBytes(doc.size_bytes)}
            </p>
            <p className="text-[11.5px] leading-snug text-secondary">{describePage(doc)}</p>
            <div className="flex items-center gap-2 pt-1.5">
              <button
                type="button"
                onClick={() => inputRef.current?.click()}
                className="rounded-[7px] border border-hairline bg-surface px-2.5 py-1 text-[11.5px] font-medium text-primary transition-colors hover:bg-[var(--bg-hover)]"
              >
                Заменить
              </button>
              <button
                type="button"
                onClick={onRemove}
                aria-label={`Удалить ${title}`}
                className="inline-flex items-center gap-1 rounded-[7px] px-2 py-1 text-[11.5px] text-secondary transition-colors hover:bg-danger/10 hover:text-danger"
              >
                <Trash2 size={13} strokeWidth={1.7} />
                Удалить
              </button>
            </div>
          </div>
        </div>
      ) : (
        <button
          type="button"
          onClick={() => inputRef.current?.click()}
          className="mt-4 flex flex-1 flex-col items-center justify-center rounded-[12px] border border-dashed border-hairline bg-app/35 px-4 py-6 text-center transition-colors duration-150 hover:border-accent/40 hover:bg-accent-soft/40"
        >
          <UploadCloud size={28} strokeWidth={1.4} className="mb-2 text-secondary" />
          <span className="text-[13px] font-medium text-primary">
            Перетащите PDF сюда или <span className="text-accent">выберите файл</span>
          </span>
          <span className="mt-1 text-[11.5px] text-secondary">A4 / A5 / B5 · до 50 страниц · до 120 МБ</span>
        </button>
      )}
    </div>
  );
}

export function ImportView() {
  const blank = useAppStore((s) => s.blank);
  const filled = useAppStore((s) => s.filled);
  const uploadingRole = useAppStore((s) => s.uploadingRole);
  const uploadPdf = useAppStore((s) => s.uploadPdf);
  const removeDocument = useAppStore((s) => s.removeDocument);
  const loadDemoAndAnalyze = useAppStore((s) => s.loadDemoAndAnalyze);
  const runAnalysis = useAppStore((s) => s.runAnalysis);
  const analyzing = useAppStore((s) => s.analyzing);
  const analysis = useAppStore((s) => s.analysis);
  const openProjectFile = useAppStore((s) => s.openProjectFile);
  const setActiveTab = useAppStore((s) => s.setActiveTab);
  const backendStatus = useAppStore((s) => s.backendStatus);
  const bootstrap = useAppStore((s) => s.bootstrap);
  const projectInputRef = useRef<HTMLInputElement>(null);

  const hasAny = Boolean(blank || filled);
  const mode = blank && filled
    ? {
        title: 'Точный режим: вычитание шаблона (filled − blank)',
        detail: 'Печатный фон и синие детали иллюстраций будут исключены автоматически при автовыравнивании.',
        tone: 'text-success bg-success/10 border-success/20',
      }
    : filled
      ? {
          title: 'Режим одного заполненного PDF',
          detail: 'Выделение чернил по цвету HSV/Lab. Зоны иллюстраций можно будет исключить кистью или рамкой.',
          tone: 'text-warning bg-warning/10 border-warning/20',
        }
      : blank
        ? {
            title: 'Режим «Чистый бланк»',
            detail: 'Распознаем строки «___», векторные линии и ячейки таблиц — вы сможете сразу вводить текст.',
            tone: 'text-accent bg-accent-soft border-accent/20',
          }
        : null;

  return (
    <div className="h-full overflow-y-auto">
      <div className="mx-auto flex max-w-[980px] flex-col px-8 py-9">
        {backendStatus === 'offline' && (
          <div className="mb-5 flex items-center justify-between gap-3 rounded-[12px] border border-warning/25 bg-warning/10 px-4 py-3">
            <div className="flex items-center gap-2.5">
              <WifiOff size={17} strokeWidth={1.7} className="shrink-0 text-warning" />
              <p className="text-[12.5px] text-primary">
                Локальное Python-ядро не отвечает. Запустите backend, чтобы загружать PDF и сохранять проекты.
              </p>
            </div>
            <button
              type="button"
              onClick={() => void bootstrap()}
              className="inline-flex shrink-0 items-center gap-1.5 rounded-control bg-surface px-3 py-1.5 text-[12px] font-medium text-primary shadow-sm hover:bg-[var(--bg-hover)]"
            >
              <RefreshCw size={13} strokeWidth={1.8} />
              Переподключить
            </button>
          </div>
        )}

        <div className="mb-7 text-center">
          <h1 className="text-[26px] font-semibold tracking-[-0.025em] text-primary">
            Подготовьте документ к письму
          </h1>
          <p className="mx-auto mt-1.5 max-w-[620px] text-[13.5px] leading-relaxed text-secondary">
            Загрузите заполненный образец и пустой бланк. InkFlow вычтет печатный фон,
            найдёт строки и ячейки и сохранит рукописные выносные линии в векторе.
          </p>
        </div>

        <div className="grid gap-5 md:grid-cols-2">
          <DropCard
            role="filled"
            title="Заполненный PDF"
            subtitle="Скан или фото с рукописным текстом"
            doc={filled}
            uploading={uploadingRole === 'filled'}
            onFile={(f) => void uploadPdf('filled', f)}
            onRemove={() => void removeDocument('filled')}
          />
          <DropCard
            role="blank"
            title="Пустой шаблон PDF"
            subtitle="Исходный бланк без рукописи"
            recommended
            doc={blank}
            uploading={uploadingRole === 'blank'}
            onFile={(f) => void uploadPdf('blank', f)}
            onRemove={() => void removeDocument('blank')}
          />
        </div>

        {mode && (
          <div className={cn('mt-5 flex items-start gap-3 rounded-[12px] border px-4 py-3', mode.tone)}>
            <CheckCircle2 size={17} strokeWidth={1.75} className="mt-0.5 shrink-0" />
            <div className="flex-1">
              <p className="text-[13px] font-medium">{mode.title}</p>
              <p className="mt-0.5 text-[12px] text-secondary">{mode.detail}</p>
            </div>
          </div>
        )}

        {analysis && (
          <div
            data-testid="analysis-summary"
            className="mt-4 flex flex-wrap items-center justify-center gap-2 rounded-[12px] border border-hairline bg-surface px-4 py-3 text-[12px] shadow-card"
          >
            <span className="font-medium text-primary">Последний анализ:</span>
            <span className="tnum rounded-full bg-app px-2.5 py-0.5 text-secondary">
              {analysis.summary.writing_lines} строк · шаг {analysis.summary.dominant_line_step_mm?.toFixed(2) ?? '—'} мм
            </span>
            <span className="tnum rounded-full bg-app px-2.5 py-0.5 text-secondary">
              таблиц {analysis.summary.tables}
            </span>
            <span className="tnum rounded-full bg-accent-soft px-2.5 py-0.5 text-accent">
              {analysis.summary.lined_text} на линейках · {analysis.summary.table_text} в таблице ·{' '}
              {analysis.summary.short_label} меток · {analysis.summary.callout_drawing} выноски
            </span>
          </div>
        )}

        <div className="mt-6 flex flex-wrap items-center justify-center gap-3">
          {hasAny ? (
            <>
              <button
                type="button"
                disabled={analyzing || uploadingRole !== null}
                onClick={() => void runAnalysis()}
                className="inline-flex h-[38px] items-center gap-2 rounded-[10px] bg-accent px-5 text-[13.5px] font-medium text-white shadow-sm transition-colors hover:bg-accent-hover disabled:opacity-70"
              >
                {analyzing ? (
                  <Loader2 size={15} strokeWidth={1.9} className="animate-spin-slow" />
                ) : (
                  <ScanLine size={15} strokeWidth={1.9} />
                )}
                <span>{analyzing ? 'Анализируем строки и рукопись…' : 'Анализировать и открыть в редакторе'}</span>
              </button>
              <button
                type="button"
                disabled={analyzing}
                onClick={() => setActiveTab('editor')}
                className="inline-flex h-[38px] items-center gap-2 rounded-[10px] border border-hairline bg-surface px-4 text-[13px] font-medium text-primary transition-colors hover:bg-[var(--bg-hover)]"
              >
                <span>Открыть без анализа</span>
                <ArrowRight size={14} strokeWidth={1.8} />
              </button>
            </>
          ) : (
            <button
              type="button"
              onClick={() => setActiveTab('editor')}
              className="inline-flex h-[38px] items-center gap-2 rounded-[10px] bg-accent px-5 text-[13.5px] font-medium text-white shadow-sm transition-colors hover:bg-accent-hover"
            >
              <span>Открыть чистый лист A4</span>
              <ArrowRight size={15} strokeWidth={1.9} />
            </button>
          )}
        </div>

        <div className="my-8 flex items-center gap-4">
          <div className="h-px flex-1 bg-hairline" />
          <span className="text-[11.5px] font-medium uppercase tracking-[0.06em] text-tertiary">Быстрый старт</span>
          <div className="h-px flex-1 bg-hairline" />
        </div>

        <input
          ref={projectInputRef}
          type="file"
          accept=".inkflow,application/zip"
          className="hidden"
          onChange={(e) => {
            const file = e.target.files?.[0];
            if (file) void openProjectFile(file);
            e.target.value = '';
          }}
        />

        <div className="grid gap-3 sm:grid-cols-3">
          <button
            type="button"
            onClick={() => setActiveTab('handwriting')}
            className="group flex items-center gap-3 rounded-[14px] border border-hairline bg-surface p-3.5 text-left shadow-card transition-all duration-200 ease-apple hover:-translate-y-[1px] hover:shadow-popover"
          >
            <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-[10px] bg-[#AF52DE]/10 text-[#AF52DE]">
              <Camera size={18} strokeWidth={1.65} />
            </div>
            <div>
              <p className="text-[13px] font-medium text-primary group-hover:text-accent">Повторить почерк по фото</p>
              <p className="text-[11.5px] text-secondary">Найти профиль или клонировать стиль</p>
            </div>
          </button>

          <button
            type="button"
            disabled={uploadingRole === 'project'}
            onClick={() => projectInputRef.current?.click()}
            className="group flex items-center gap-3 rounded-[14px] border border-hairline bg-surface p-3.5 text-left shadow-card transition-all duration-200 ease-apple hover:-translate-y-[1px] hover:shadow-popover disabled:opacity-60"
          >
            <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-[10px] bg-[var(--bg-active)] text-primary">
              {uploadingRole === 'project' ? (
                <Loader2 size={18} strokeWidth={1.65} className="animate-spin-slow" />
              ) : (
                <FileArchive size={18} strokeWidth={1.65} />
              )}
            </div>
            <div>
              <p className="text-[13px] font-medium text-primary group-hover:text-accent">Открыть проект</p>
              <p className="text-[11.5px] text-secondary">Файл .inkflow с PDF и настройками</p>
            </div>
          </button>

          <button
            type="button"
            disabled={uploadingRole !== null || analyzing}
            onClick={() => void loadDemoAndAnalyze()}
            className="group flex items-center gap-3 rounded-[14px] border border-hairline bg-surface p-3.5 text-left shadow-card transition-all duration-200 ease-apple hover:-translate-y-[1px] hover:shadow-popover disabled:opacity-60"
          >
            <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-[10px] bg-accent-soft text-accent">
              {uploadingRole === 'demo' || analyzing ? (
                <Loader2 size={18} strokeWidth={1.65} className="animate-spin-slow" />
              ) : (
                <Sparkles size={18} strokeWidth={1.65} />
              )}
            </div>
            <div>
              <p className="text-[13px] font-medium text-primary group-hover:text-accent">Демо «Косилка КРН-2.1»</p>
              <p className="text-[11.5px] text-secondary">Реальный бланк + скан 324 DPI + анализ</p>
            </div>
          </button>
        </div>
      </div>
    </div>
  );
}
