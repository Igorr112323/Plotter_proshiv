import {
  ArrowUpFromLine,
  FilePenLine,
  Fingerprint,
  Loader2,
  Moon,
  PanelLeft,
  PanelRight,
  PenTool,
  Settings2,
  Sun,
  Upload,
} from 'lucide-react';
import { useEffect, useRef } from 'react';
import { useAppStore } from '../../store/useAppStore';
import { useHandwritingStore } from '../../store/useHandwritingStore';
import type { AppTab } from '../../lib/types';
import { SegmentedControl } from '../ui/SegmentedControl';
import { IconButton } from '../ui/IconButton';
import { ExportMenu } from './ExportMenu';
import { cn } from '../../lib/utils';

const TABS = [
  { value: 'import' as const, label: 'Импорт', icon: Upload },
  { value: 'editor' as const, label: 'Редактор', icon: FilePenLine },
  { value: 'handwriting' as const, label: 'Почерки', icon: Fingerprint },
  { value: 'plotter' as const, label: 'Плоттер', icon: PenTool },
];

export function TopToolbar() {
  const activeTab = useAppStore((s) => s.activeTab);
  const setActiveTab = useAppStore((s) => s.setActiveTab);
  const projectName = useAppStore((s) => s.projectName);
  const setProjectName = useAppStore((s) => s.setProjectName);
  const leftSidebarOpen = useAppStore((s) => s.leftSidebarOpen);
  const toggleLeftSidebar = useAppStore((s) => s.toggleLeftSidebar);
  const inspectorOpen = useAppStore((s) => s.inspectorOpen);
  const toggleInspector = useAppStore((s) => s.toggleInspector);
  const resolvedTheme = useAppStore((s) => s.resolvedTheme);
  const setTheme = useAppStore((s) => s.setTheme);
  const setSettingsOpen = useAppStore((s) => s.setSettingsOpen);
  const exportMenuOpen = useAppStore((s) => s.exportMenuOpen);
  const setExportMenuOpen = useAppStore((s) => s.setExportMenuOpen);
  const exporting = useAppStore((s) => s.exporting);
  const backendStatus = useAppStore((s) => s.backendStatus);
  const appVersion = useAppStore((s) => s.health?.version);
  const blankId = useAppStore((s) => s.blank?.document_id ?? null);
  const filledId = useAppStore((s) => s.filled?.document_id ?? null);

  const hwInit = useHandwritingStore((s) => s.init);
  const activeProfile = useHandwritingStore((s) => s.state?.active_profile ?? null);
  const committedCount = useHandwritingStore((s) => s.committedCount);
  const saving = useHandwritingStore((s) => s.saving);
  const dirty = useHandwritingStore((s) => s.dirty);
  const wasExporting = useRef(false);

  useEffect(() => {
    if (backendStatus === 'online') void hwInit();
  }, [backendStatus, hwInit]);

  useEffect(() => {
    if (backendStatus !== 'online') return;
    const justExported = wasExporting.current && !exporting;
    wasExporting.current = exporting;
    if (blankId || filledId || justExported) {
      const hw = useHandwritingStore.getState();
      if (hw.initialized) {
        void hw.refreshState(false);
        void hw.loadProfiles();
      }
    }
  }, [backendStatus, blankId, filledId, exporting]);

  const collision = activeProfile?.has_collision_warning ?? false;
  const score = activeProfile ? Math.round(activeProfile.uniqueness_score) : null;
  const uniquenessTitle = activeProfile
    ? `${activeProfile.name} · ${activeProfile.status === 'draft' ? 'черновик' : 'зафиксирован'}\n` +
      (activeProfile.nearest_profile_name && activeProfile.nearest_distance !== null
        ? `Ближайший в БД: «${activeProfile.nearest_profile_name}», расстояние ${activeProfile.nearest_distance.toFixed(3)} (порог ${activeProfile.min_uniqueness_distance.toFixed(2)})`
        : 'Первый профиль — эталонов для сравнения пока нет') +
      `\nИспользованных почерков в SQLite: ${committedCount}`
    : 'Профиль создастся автоматически при загрузке документа или во вкладке «Почерки»';

  return (
    <header className="glass relative z-30 flex h-[52px] shrink-0 items-center justify-between gap-3 border-b border-hairline px-3">
      {/* Left: sidebar toggle + project title */}
      <div className="flex min-w-0 flex-1 items-center gap-1.5">
        <IconButton
          icon={PanelLeft}
          label={leftSidebarOpen ? 'Скрыть левую панель' : 'Показать левую панель'}
          active={leftSidebarOpen && activeTab === 'editor'}
          onClick={() => {
            if (activeTab !== 'editor' && !leftSidebarOpen) setActiveTab('editor');
            toggleLeftSidebar();
          }}
        />
        <div className="flex min-w-0 items-center gap-2">
          <input
            aria-label="Название проекта"
            value={projectName}
            onChange={(e) => setProjectName(e.target.value)}
            onBlur={() => {
              if (!projectName.trim()) setProjectName('Без названия');
            }}
            className="w-[168px] truncate rounded-[6px] border border-transparent bg-transparent px-1.5 py-0.5 text-[13px] font-semibold tracking-[-0.01em] text-primary transition-colors hover:border-hairline focus:border-accent/50 focus:bg-surface focus:outline-none"
          />
          <span
            title={
              backendStatus === 'online'
                ? `Ядро подключено · v${appVersion ?? ''}`
                : backendStatus === 'connecting'
                  ? 'Подключение к локальному ядру…'
                  : 'Локальное ядро недоступно (интерфейс работает автономно)'
            }
            className={cn(
              'h-2 w-2 shrink-0 rounded-full',
              backendStatus === 'online' && 'bg-success',
              backendStatus === 'connecting' && 'bg-warning animate-pulse',
              backendStatus === 'offline' && 'bg-danger',
            )}
          />
        </div>
      </div>

      {/* Center: Apple Segmented Control */}
      <div className="flex shrink-0 justify-center">
        <SegmentedControl<AppTab>
          ariaLabel="Разделы приложения"
          value={activeTab}
          options={TABS}
          onChange={setActiveTab}
        />
      </div>

      {/* Right: uniqueness pill, theme, settings, export */}
      <div className="flex flex-1 items-center justify-end gap-1">
        <button
          type="button"
          data-testid="uniqueness-badge"
          onClick={() => setActiveTab('handwriting')}
          title={uniquenessTitle}
          className={cn(
            'mr-1 hidden items-center gap-1.5 rounded-full border px-2.5 py-1 text-[11.5px] transition-colors lg:inline-flex',
            !activeProfile && 'border-hairline bg-surface/70 text-secondary hover:border-accent/40 hover:text-primary',
            activeProfile &&
              !collision &&
              'border-success/25 bg-success/[0.08] text-success hover:border-success/50',
            activeProfile &&
              collision &&
              'border-warning/35 bg-warning/10 text-warning hover:border-warning/60',
          )}
        >
          <span
            className={cn(
              'h-1.5 w-1.5 shrink-0 rounded-full',
              !activeProfile && 'bg-tertiary',
              activeProfile && !collision && 'bg-success',
              activeProfile && collision && 'bg-warning',
              (saving || dirty) && 'animate-pulse',
            )}
          />
          {activeProfile && score !== null ? (
            <>
              <span className="tnum font-medium">{collision ? 'Похож' : `${score}%`}</span>
              <span className="max-w-[110px] truncate opacity-90">{activeProfile.name.split('·')[0].trim()}</span>
              <span className="tnum opacity-70">· {committedCount}</span>
            </>
          ) : (
            <span>Новый документ · без повтора</span>
          )}
        </button>

        <IconButton
          icon={resolvedTheme === 'dark' ? Sun : Moon}
          label={resolvedTheme === 'dark' ? 'Светлая тема' : 'Тёмная тема'}
          onClick={() => setTheme(resolvedTheme === 'dark' ? 'light' : 'dark')}
        />
        <IconButton
          icon={Settings2}
          label="Настройки"
          onClick={() => setSettingsOpen(true)}
        />
        <IconButton
          icon={PanelRight}
          label={inspectorOpen ? 'Скрыть инспектор' : 'Показать инспектор'}
          active={inspectorOpen && activeTab === 'editor'}
          onClick={() => {
            if (activeTab !== 'editor') setActiveTab('editor');
            toggleInspector();
          }}
        />

        <div className="relative ml-1">
          <button
            type="button"
            onClick={() => setExportMenuOpen(!exportMenuOpen)}
            disabled={exporting}
            className="inline-flex h-[30px] items-center gap-1.5 rounded-control bg-accent px-3 text-[12.5px] font-medium text-white shadow-sm transition-colors duration-150 ease-apple hover:bg-accent-hover focus:outline-none focus-visible:ring-2 focus-visible:ring-accent/40 disabled:opacity-70"
          >
            {exporting ? (
              <Loader2 size={14} strokeWidth={1.9} className="animate-spin-slow" />
            ) : (
              <ArrowUpFromLine size={14} strokeWidth={1.9} />
            )}
            <span>Экспорт</span>
          </button>
          <ExportMenu />
        </div>
      </div>
    </header>
  );
}
