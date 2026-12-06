import { useState } from 'react';
import { Monitor, Moon, RotateCcw, ScanText, SlidersHorizontal, Sun } from 'lucide-react';
import { useAppStore } from '../../store/useAppStore';
import type { ThemeMode } from '../../lib/types';
import { Modal } from '../ui/Modal';
import { SegmentedControl } from '../ui/SegmentedControl';
import { Slider } from '../ui/Slider';
import { OcrSettingsPanel } from './OcrSettingsPanel';

export function SettingsModal() {
  const [tab, setTab] = useState<'general' | 'ocr'>('general');
  const open = useAppStore((s) => s.settingsOpen);
  const setOpen = useAppStore((s) => s.setSettingsOpen);
  const settings = useAppStore((s) => s.settings);
  const setTheme = useAppStore((s) => s.setTheme);
  const patchSettings = useAppStore((s) => s.patchSettings);
  const beginTransient = useAppStore((s) => s.beginTransient);
  const endTransient = useAppStore((s) => s.endTransient);
  const resetSettings = useAppStore((s) => s.resetSettings);
  const systemInfo = useAppStore((s) => s.systemInfo);
  const health = useAppStore((s) => s.health);
  const backendStatus = useAppStore((s) => s.backendStatus);

  return (
    <Modal
      open={open}
      onClose={() => setOpen(false)}
      title="Настройки"
      subtitle="Внешний вид, безопасная зона стола, распознавание рукописи и сведения о ядре"
      widthClass="max-w-[600px]"
      footer={
        <>
          {tab === 'general' ? (
            <button
              type="button"
              onClick={() => void resetSettings()}
              className="inline-flex items-center gap-1.5 rounded-control px-2.5 py-1.5 text-[12.5px] text-secondary transition-colors hover:bg-[var(--bg-hover)] hover:text-primary"
            >
              <RotateCcw size={14} strokeWidth={1.7} />
              Сбросить настройки
            </button>
          ) : (
            <span className="text-[11.5px] text-secondary">
              Ручные правки блоков не перезаписываются OCR без подтверждения
            </span>
          )}
          <button
            type="button"
            onClick={() => setOpen(false)}
            className="rounded-control bg-accent px-4 py-1.5 text-[12.5px] font-medium text-white transition-colors hover:bg-accent-hover"
          >
            Готово
          </button>
        </>
      }
    >
      <SegmentedControl
        size="sm"
        ariaLabel="Раздел настроек"
        className="mb-4 w-full [&>button]:flex-1"
        value={tab}
        onChange={setTab}
        options={[
          { value: 'general', label: 'Общие', icon: SlidersHorizontal },
          { value: 'ocr', label: 'Распознавание (OCR)', icon: ScanText },
        ]}
      />
      {tab === 'ocr' ? (
        <OcrSettingsPanel />
      ) : (
        <>
      <section className="space-y-3">
        <div className="flex items-center justify-between gap-4">
          <div>
            <p className="text-[13px] font-medium text-primary">Тема оформления</p>
            <p className="text-[12px] text-secondary">Светлая тема по умолчанию, как в macOS</p>
          </div>
          <SegmentedControl<ThemeMode>
            size="sm"
            value={settings.theme}
            onChange={setTheme}
            options={[
              { value: 'light', label: 'Светлая', icon: Sun },
              { value: 'dark', label: 'Тёмная', icon: Moon },
              { value: 'system', label: 'Авто', icon: Monitor },
            ]}
          />
        </div>
      </section>

      <div className="my-4 h-px bg-hairline" />

      <section>
        <h3 className="mb-1 text-[11.5px] font-semibold uppercase tracking-[0.05em] text-secondary">
          Поля плоттера по умолчанию
        </h3>
        <Slider
          label="Отступ сверху под клипсу"
          value={settings.clip_top_mm}
          min={0}
          max={40}
          step={0.5}
          digits={1}
          onDragStart={beginTransient}
          onDragEnd={endTransient}
          onChange={(v) => patchSettings({ clip_top_mm: v }, { history: false })}
          hint="Металлический прижим у верхнего края листа (обычно 15–25 мм)"
        />
        <div className="grid grid-cols-2 gap-x-4">
          <Slider
            label="Левое поле"
            value={settings.margin_left_mm}
            min={0}
            max={30}
            step={0.5}
            digits={1}
            onDragStart={beginTransient}
            onDragEnd={endTransient}
            onChange={(v) => patchSettings({ margin_left_mm: v }, { history: false })}
          />
          <Slider
            label="Правое поле"
            value={settings.margin_right_mm}
            min={0}
            max={30}
            step={0.5}
            digits={1}
            onDragStart={beginTransient}
            onDragEnd={endTransient}
            onChange={(v) => patchSettings({ margin_right_mm: v }, { history: false })}
          />
        </div>
      </section>

      <div className="my-4 h-px bg-hairline" />

      <section className="space-y-1.5">
        <h3 className="text-[11.5px] font-semibold uppercase tracking-[0.05em] text-secondary">О программе</h3>
        <div className="rounded-[12px] border border-hairline bg-app/60 p-3 text-[12px]">
          <div className="flex justify-between py-0.5">
            <span className="text-secondary">Версия</span>
            <span className="tnum text-primary">InkFlow Studio {health?.version ?? '0.1.0'}</span>
          </div>
          <div className="flex justify-between py-0.5">
            <span className="text-secondary">Локальное ядро</span>
            <span className={backendStatus === 'online' ? 'text-success' : 'text-warning'}>
              {backendStatus === 'online' ? 'Подключено' : 'Не подключено'}
            </span>
          </div>
          {systemInfo && (
            <>
              <div className="flex justify-between py-0.5">
                <span className="text-secondary">PyMuPDF / OpenCV</span>
                <span className="tnum text-primary">
                  {systemInfo.libraries.pymupdf} / {systemInfo.libraries.opencv}
                </span>
              </div>
              <div className="mt-1.5 break-all border-t border-hairline pt-1.5 text-[11px] text-secondary">
                Данные: {systemInfo.data_dir}
              </div>
            </>
          )}
        </div>
      </section>
        </>
      )}
    </Modal>
  );
}
