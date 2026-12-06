import { useMemo, useState } from 'react';
import {
  Activity,
  Bluetooth,
  CheckCircle2,
  Cpu,
  Loader2,
  PlugZap,
  Ruler,
  Usb,
} from 'lucide-react';
import { useAppStore } from '../store/useAppStore';
import { measureStrokeLengths } from '../lib/geometry';
import { resolvePen } from '../lib/ink';
import { formatMm } from '../lib/units';
import { cn } from '../lib/utils';

type DriverId = 'simulator' | 'grbl' | 'bluetooth' | 'custom';

const DRIVERS: Array<{
  id: DriverId;
  name: string;
  className: string;
  icon: typeof Cpu;
  status: string;
  detail: string;
  hardware: boolean;
}> = [
  {
    id: 'simulator',
    name: 'Симулятор',
    className: 'VirtualSimulatorDriver',
    icon: Activity,
    status: 'Работает автономно',
    detail:
      'Полностью виртуальный XY-стол A4: анимация Pen Up/Down, скорости 1×/5×/20×, расчёт времени, пауза и стоп. Плеер и оптимизатор маршрута подключаются на Этапе 7.',
    hardware: false,
  },
  {
    id: 'grbl',
    name: 'GRBL (USB)',
    className: 'GrblSerialDriver',
    icon: Usb,
    status: 'Готово к подключению драйвера плоттера',
    detail:
      'Каркас под стандартный GRBL 1.1 по COM-порту: разблокировка $X, Home $H, M3 S0 / M3 S40 для серво пера, построчное ожидание ok и возобновление с номера строки.',
    hardware: true,
  },
  {
    id: 'bluetooth',
    name: 'Bluetooth',
    className: 'BluetoothSerialDriver',
    icon: Bluetooth,
    status: 'Готово к подключению драйвера плоттера',
    detail:
      'Шаблон под Bluetooth SPP (виртуальный COM в Windows) и BLE GATT UART. Точные UUID характеристик уточнятся после получения плоттера.',
    hardware: true,
  },
  {
    id: 'custom',
    name: 'Кастомный',
    className: 'CustomProtocolDriver',
    icon: PlugZap,
    status: 'Готово к подключению драйвера плоттера',
    detail:
      'Адаптер под проприетарный китайский протокол: кадрирование пакетов, CRC, рукопожатие. Меняется один модуль — приложение не переписывается (docs/PLOTTER_INTEGRATION.md).',
    hardware: true,
  },
];

export function PlotterView() {
  const [driverId, setDriverId] = useState<DriverId>('simulator');
  const settings = useAppStore((s) => s.settings);
  const strokes = useAppStore((s) => s.strokes);
  const activePage = useAppStore((s) => s.activePage);
  const blank = useAppStore((s) => s.blank);
  const filled = useAppStore((s) => s.filled);
  const lastPingMs = useAppStore((s) => s.lastPingMs);
  const pingInFlight = useAppStore((s) => s.pingInFlight);
  const backendStatus = useAppStore((s) => s.backendStatus);
  const pingBackend = useAppStore((s) => s.pingBackend);
  const pushToast = useAppStore((s) => s.pushToast);
  const analysis = useAppStore((s) => s.analysis);
  const showVectorCallouts = useAppStore((s) => s.showVectorCallouts);

  const driver = DRIVERS.find((d) => d.id === driverId) ?? DRIVERS[0];
  const analysisPage = analysis?.pages[activePage] ?? analysis?.pages[0];
  const sourcePage = (blank ?? filled)?.pages[activePage];
  const widthMm = sourcePage?.width_mm ?? analysisPage?.width_mm ?? settings.page.width_mm;
  const heightMm = sourcePage?.height_mm ?? analysisPage?.height_mm ?? settings.page.height_mm;

  const allStrokes = useMemo(() => {
    const vectorCallouts =
      showVectorCallouts && analysisPage
        ? analysisPage.blocks
            .filter((b) => b.kind === 'callout_drawing')
            .flatMap((b) =>
              b.strokes_mm.map((pts, i) => ({
                id: `${b.id}-${i}`,
                pageIndex: activePage,
                kind: 'callout' as const,
                points: pts,
              })),
            )
        : [];
    return [...vectorCallouts, ...strokes];
  }, [analysisPage, activePage, showVectorCallouts, strokes]);

  const lengths = useMemo(() => measureStrokeLengths(allStrokes, activePage), [allStrokes, activePage]);
  const ink = resolvePen(settings.ink_preset);

  return (
    <div className="h-full overflow-y-auto">
      <div className="mx-auto max-w-[1080px] px-8 py-8">
        <div className="flex flex-wrap items-end justify-between gap-3">
          <div>
            <h1 className="text-[24px] font-semibold tracking-[-0.025em] text-primary">Плоттер</h1>
            <p className="mt-1 text-[13px] text-secondary">
              Модульный драйвер PlotterDriver ABC · все координаты внутри документа — в мм от левого верхнего угла
            </p>
          </div>
          <span className="inline-flex items-center gap-1.5 rounded-full border border-success/25 bg-success/10 px-3 py-1 text-[12px] font-medium text-success">
            <CheckCircle2 size={13.5} strokeWidth={1.8} />
            Плоттер не требуется для работы
          </span>
        </div>

        <div className="mt-6 grid gap-5 lg:grid-cols-[1fr_340px]">
          <div className="space-y-5">
            {/* Driver picker */}
            <section className="rounded-card border border-hairline bg-surface p-5 shadow-card">
              <h2 className="text-[11px] font-semibold uppercase tracking-[0.06em] text-secondary">Драйвер устройства</h2>
              <div className="mt-3 grid grid-cols-2 gap-2 sm:grid-cols-4">
                {DRIVERS.map((d) => {
                  const Icon = d.icon;
                  const active = d.id === driverId;
                  return (
                    <button
                      key={d.id}
                      type="button"
                      onClick={() => setDriverId(d.id)}
                      className={cn(
                        'flex flex-col items-start gap-2 rounded-[12px] border p-3 text-left transition-all duration-150',
                        active ? 'border-accent bg-accent-soft/60 ring-2 ring-accent/15' : 'border-hairline hover:bg-[var(--bg-hover)]',
                      )}
                    >
                      <Icon size={18} strokeWidth={1.65} className={active ? 'text-accent' : 'text-secondary'} />
                      <span className="text-[12.5px] font-medium text-primary">{d.name}</span>
                    </button>
                  );
                })}
              </div>

              <div className="mt-4 rounded-[12px] border border-hairline bg-app/50 p-4">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <code className="rounded-[6px] bg-surface px-2 py-0.5 text-[12px] font-medium text-primary">
                    {driver.className}
                  </code>
                  <span
                    className={cn(
                      'inline-flex items-center gap-1.5 text-[11.5px] font-medium',
                      driver.hardware ? 'text-warning' : 'text-success',
                    )}
                  >
                    <span className={cn('h-1.5 w-1.5 rounded-full', driver.hardware ? 'bg-warning' : 'bg-success')} />
                    {driver.status}
                  </span>
                </div>
                <p className="mt-2.5 text-[12.5px] leading-relaxed text-secondary">{driver.detail}</p>
              </div>
            </section>

            {/* Diagnostics */}
            <section className="flex flex-wrap items-center justify-between gap-4 rounded-card border border-hairline bg-surface p-5 shadow-card">
              <div>
                <h2 className="text-[13.5px] font-semibold text-primary">Диагностика локального ядра</h2>
                <p className="mt-0.5 text-[12px] text-secondary">
                  Проверка FastAPI/Uvicorn перед подключением COM/BT-адаптеров
                </p>
              </div>
              <div className="flex items-center gap-3">
                {lastPingMs !== null && (
                  <span className="tnum text-[12px] text-success">{lastPingMs} мс</span>
                )}
                <button
                  type="button"
                  disabled={pingInFlight}
                  onClick={async () => {
                    const ms = await pingBackend();
                    if (ms !== null) pushToast(`Ядро отвечает за ${ms} мс`, 'success');
                    else pushToast('Ядро не отвечает — запустите backend', 'error');
                  }}
                  className="inline-flex items-center gap-1.5 rounded-control bg-accent px-3.5 py-1.5 text-[12.5px] font-medium text-white transition-colors hover:bg-accent-hover disabled:opacity-60"
                >
                  {pingInFlight ? (
                    <Loader2 size={14} strokeWidth={1.8} className="animate-spin-slow" />
                  ) : (
                    <Activity size={14} strokeWidth={1.8} />
                  )}
                  {backendStatus === 'online' ? 'Проверить связь с ядром' : 'Подключиться к ядру'}
                </button>
              </div>
            </section>
          </div>

          {/* Sheet & path summary */}
          <aside className="rounded-card border border-hairline bg-surface p-5 shadow-card">
            <div className="flex items-center justify-between">
              <h2 className="text-[11px] font-semibold uppercase tracking-[0.06em] text-secondary">Стол и задание</h2>
              <span className="tnum text-[11.5px] text-secondary">Стр. {activePage + 1}</span>
            </div>

            <div className="mt-3 flex justify-center rounded-[12px] bg-canvas p-4">
              <svg
                viewBox={`0 0 ${widthMm} ${heightMm}`}
                className="h-[250px] w-auto bg-white shadow-sheet"
                aria-label="Превью стола плоттера"
              >
                <rect x={0} y={0} width={widthMm} height={settings.clip_top_mm} className="clip-hatch" />
                <rect
                  x={settings.margin_left_mm}
                  y={settings.clip_top_mm}
                  width={Math.max(0, widthMm - settings.margin_left_mm - settings.margin_right_mm)}
                  height={Math.max(0, heightMm - settings.clip_top_mm - settings.margin_bottom_mm)}
                  fill="none"
                  stroke="#FF9500"
                  strokeWidth={0.35}
                  strokeDasharray="2 1.5"
                />
                <g fill="none" stroke={ink.color} strokeWidth={Math.max(0.25, ink.widthMm)} strokeLinecap="round" strokeLinejoin="round">
                  {allStrokes
                    .filter((s) => s.pageIndex === activePage)
                    .map((s) => (
                      <polyline
                        key={s.id}
                        points={s.points.map(([x, y]) => `${x},${y}`).join(' ')}
                      />
                    ))}
                </g>
              </svg>
            </div>

            <dl className="mt-4 space-y-2 text-[12px]">
              <div className="flex items-center justify-between">
                <dt className="flex items-center gap-1.5 text-secondary">
                  <Ruler size={13} strokeWidth={1.7} /> Размер стола
                </dt>
                <dd className="tnum text-primary">
                  {formatMm(widthMm, 1)} × {formatMm(heightMm, 1)} мм
                </dd>
              </div>
              <div className="flex items-center justify-between">
                <dt className="text-secondary">Отступ под клипсу</dt>
                <dd className="tnum text-warning">{formatMm(settings.clip_top_mm, 1)} мм</dd>
              </div>
              <div className="flex items-center justify-between">
                <dt className="text-secondary">Ход с опущенным пером</dt>
                <dd className="tnum text-primary">{formatMm(lengths.penDownMm, 1)} мм</dd>
              </div>
              <div className="flex items-center justify-between">
                <dt className="text-secondary">Холостые переезды Pen Up</dt>
                <dd className="tnum text-primary">{formatMm(lengths.penUpMm, 1)} мм</dd>
              </div>
            </dl>
            <p className="mt-4 border-t border-hairline pt-3 text-[11px] leading-snug text-tertiary">
              Нарисуйте выносные линии на холсте (клавиша «A»), чтобы увидеть расчёт длины пути Pen Down / Pen Up.
            </p>
          </aside>
        </div>
      </div>
    </div>
  );
}
