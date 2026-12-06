import { useEffect, useRef, useState } from 'react';
import {
  CheckCircle2,
  Database,
  KeyRound,
  Loader2,
  PlugZap,
  ShieldAlert,
  Trash2,
  XCircle,
} from 'lucide-react';
import { usePipelineStore } from '../../store/usePipelineStore';
import type {
  OcrProviderKind,
  OcrSettingsPublic,
  OcrSettingsUpdate,
  ProtocolPreset,
  VisionProtocol,
} from '../../lib/types';
import { Toggle } from '../ui/Toggle';
import { Slider } from '../ui/Slider';
import { cn } from '../../lib/utils';

const inputCls =
  'w-full rounded-control border border-hairline bg-app/50 px-2.5 py-1.5 text-[12.5px] text-primary placeholder:text-tertiary focus:border-accent/50 focus:outline-none';

export function OcrSettingsPanel() {
  const settings = usePipelineStore((s) => s.ocrSettings);
  const presets = usePipelineStore((s) => s.ocrPresets);
  const testing = usePipelineStore((s) => s.testing);
  const lastTest = usePipelineStore((s) => s.lastTest);
  const refreshOcrMeta = usePipelineStore((s) => s.refreshOcrMeta);
  const saveOcrSettings = usePipelineStore((s) => s.saveOcrSettings);
  const testConnection = usePipelineStore((s) => s.testConnection);
  const clearCache = usePipelineStore((s) => s.clearCache);

  const [form, setFormState] = useState<OcrSettingsPublic | null>(settings);
  const formRef = useRef<OcrSettingsPublic | null>(settings);
  const setForm = (next: OcrSettingsPublic | null) => {
    formRef.current = next;
    setFormState(next);
  };
  // Plaintext key lives ONLY in this local input state and is wiped on save/test/unmount.
  const [apiKeyInput, setApiKeyInput] = useState('');
  const [keySaved, setKeySaved] = useState(false);

  useEffect(() => {
    void refreshOcrMeta();
    return () => setApiKeyInput('');
  }, [refreshOcrMeta]);

  useEffect(() => {
    if (settings) setForm(settings);
  }, [settings]);

  if (!form) {
    return (
      <div className="flex items-center justify-center py-8 text-[12.5px] text-secondary">
        <Loader2 size={15} className="mr-2 animate-spin-slow" />
        Загрузка настроек OCR…
      </div>
    );
  }

  const providers = presets?.providers ?? [];
  const presetList = presets?.presets ?? [];
  const currentPreset = presetList.find((p) => p.key === form.preset);
  const requiresKey = currentPreset?.requires_key ?? true;
  const isLocalHttp =
    form.base_url.startsWith('http://127.0.0.1') || form.base_url.startsWith('http://localhost');

  const persist = async (patch: OcrSettingsUpdate) => {
    const saved = await saveOcrSettings(patch);
    if (saved) setForm(saved);
    return saved;
  };

  const changePreset = (preset: ProtocolPreset) => {
    const info = presetList.find((p) => p.key === preset);
    const next: OcrSettingsPublic = {
      ...form,
      preset,
      ...(info && preset !== 'custom'
        ? { protocol: info.protocol, base_url: info.base_url, model: info.default_model }
        : {}),
    };
    setForm(next);
    void persist(
      info && preset !== 'custom'
        ? {
            preset,
            protocol: info.protocol,
            base_url: info.base_url,
            model: info.default_model,
          }
        : { preset },
    );
  };

  const commitField = (patch: OcrSettingsUpdate) => {
    void persist(patch);
  };

  const saveKey = async () => {
    const trimmed = apiKeyInput.trim();
    if (!trimmed) return;
    const saved = await persist({ api_key: trimmed });
    setApiKeyInput('');
    if (saved) setKeySaved(true);
  };

  const clearKey = async () => {
    setApiKeyInput('');
    setKeySaved(false);
    await persist({ api_key: '' });
  };

  const handleTest = async () => {
    const key = apiKeyInput.trim();
    await testConnection({
      protocol: form.protocol,
      base_url: form.base_url,
      model: form.model,
      timeout_s: form.timeout_s,
      ...(key ? { api_key: key } : {}),
    });
    setApiKeyInput('');
  };

  return (
    <div data-testid="ocr-settings-panel" className="space-y-4">
      <section>
        <h3 className="mb-2 text-[11.5px] font-semibold uppercase tracking-[0.05em] text-secondary">
          Способ распознавания
        </h3>
        <div className="grid grid-cols-1 gap-1.5">
          {providers.map((p) => {
            const active = form.provider === p.id;
            return (
              <button
                key={p.id}
                type="button"
                disabled={!p.available}
                onClick={() => void persist({ provider: p.id })}
                className={cn(
                  'flex items-start gap-2.5 rounded-[10px] border px-3 py-2 text-left transition-colors',
                  active
                    ? 'border-accent/50 bg-accent-soft/50'
                    : 'border-hairline hover:bg-[var(--bg-hover)]',
                  !p.available && 'cursor-not-allowed opacity-55',
                )}
              >
                <span
                  className={cn(
                    'mt-0.5 flex h-3.5 w-3.5 shrink-0 items-center justify-center rounded-full border',
                    active ? 'border-accent bg-accent' : 'border-secondary/50',
                  )}
                >
                  {active && <span className="h-1.5 w-1.5 rounded-full bg-white" />}
                </span>
                <span className="min-w-0 flex-1">
                  <span className="flex items-center gap-1.5 text-[12.5px] font-medium text-primary">
                    {p.label_ru}
                    <span className="rounded-full bg-app px-1.5 py-px text-[10px] text-secondary">
                      {p.available ? (p.offline ? 'офлайн' : 'сеть / локально') : 'не в .exe'}
                    </span>
                  </span>
                  <span className="mt-0.5 block text-[11.5px] leading-snug text-secondary">
                    {p.description_ru}
                  </span>
                </span>
              </button>
            );
          })}
        </div>
        {form.provider === ('local_htr' as OcrProviderKind) && (
          <p className="mt-1.5 text-[11.5px] text-warning">
            Локальная HTR-модель не входит в сборку (onnxruntime/torch добавили бы сотни МБ).
          </p>
        )}
      </section>

      {(form.provider === 'manual_edit' || form.provider === 'vision_api') && (
        <div className="rounded-[10px] border border-hairline bg-app/40 px-3 py-1.5">
          <Toggle
            id="ocr-auto-krn-preset"
            label="Подставлять эталон КРН-2.1 автоматически"
            description="Для бланка «Косилка КРН-2.1» (по SHA-256 / геометрии) — дословный эталон без сети"
            checked={form.auto_run_preset_for_krn}
            onChange={(v) => void persist({ auto_run_preset_for_krn: v })}
          />
        </div>
      )}

      {form.provider === 'vision_api' && (
        <section className="space-y-3 border-t border-hairline pt-3">
          <div className="grid grid-cols-2 gap-3">
            <label className="block">
              <span className="mb-1 block text-[12px] font-medium text-primary">Сервис</span>
              <select
                aria-label="Пресет Vision API"
                value={form.preset}
                onChange={(e) => changePreset(e.target.value as ProtocolPreset)}
                className={inputCls}
              >
                {presetList.map((p) => (
                  <option key={p.key} value={p.key}>
                    {p.label_ru}
                  </option>
                ))}
              </select>
            </label>
            <label className="block">
              <span className="mb-1 block text-[12px] font-medium text-primary">Протокол</span>
              <select
                aria-label="Протокол Vision API"
                value={form.protocol}
                onChange={(e) => {
                  const protocol = e.target.value as VisionProtocol;
                  setForm({ ...form, protocol, preset: 'custom' });
                  commitField({ protocol, preset: 'custom' });
                }}
                className={inputCls}
              >
                <option value="openai_compatible">OpenAI-совместимый</option>
                <option value="gemini">Google Gemini</option>
                <option value="anthropic">Anthropic Claude</option>
              </select>
            </label>
          </div>

          <label className="block">
            <span className="mb-1 block text-[12px] font-medium text-primary">Base URL</span>
            <input
              aria-label="Base URL"
              type="text"
              value={form.base_url}
              onChange={(e) => setForm({ ...form, base_url: e.target.value })}
              onBlur={() => commitField({ base_url: form.base_url.trim() })}
              placeholder="https://api.openai.com/v1"
              className={inputCls}
              spellCheck={false}
            />
          </label>

          <label className="block">
            <span className="mb-1 block text-[12px] font-medium text-primary">Модель (vision)</span>
            <input
              aria-label="Модель Vision API"
              type="text"
              value={form.model}
              onChange={(e) => setForm({ ...form, model: e.target.value })}
              onBlur={() => commitField({ model: form.model.trim() })}
              placeholder="gpt-4o-mini"
              className={inputCls}
              spellCheck={false}
            />
          </label>

          <div className="rounded-[10px] border border-hairline bg-app/40 p-3">
            <div className="mb-1.5 flex items-center justify-between gap-2">
              <span className="inline-flex items-center gap-1.5 text-[12px] font-medium text-primary">
                <KeyRound size={13} strokeWidth={1.8} className="text-accent" />
                API-ключ
              </span>
              <span className="tnum text-[11px] text-secondary">
                {form.has_api_key ? `Сохранён: ${form.masked_api_key ?? '••••'}` : 'Не задан'}
              </span>
            </div>
            <div className="flex gap-1.5">
              <input
                aria-label="Новый API-ключ"
                type="password"
                autoComplete="off"
                value={apiKeyInput}
                onChange={(e) => {
                  setApiKeyInput(e.target.value);
                  setKeySaved(false);
                }}
                placeholder={
                  form.has_api_key
                    ? 'Оставьте пустым, чтобы не менять ключ'
                    : requiresKey && !isLocalHttp
                      ? 'Вставьте ключ — сохранится только в системном хранилище'
                      : 'Для localhost ключ не обязателен'
                }
                className={inputCls}
                spellCheck={false}
              />
              <button
                type="button"
                disabled={!apiKeyInput.trim()}
                onClick={() => void saveKey()}
                className="shrink-0 rounded-control bg-accent px-3 text-[12px] font-medium text-white hover:bg-accent-hover disabled:opacity-40"
              >
                Сохранить
              </button>
              {form.has_api_key && (
                <button
                  type="button"
                  onClick={() => void clearKey()}
                  aria-label="Удалить сохранённый ключ"
                  title="Удалить ключ из хранилища"
                  className="shrink-0 rounded-control border border-hairline px-2 text-secondary hover:border-danger/30 hover:text-danger"
                >
                  <Trash2 size={14} strokeWidth={1.8} />
                </button>
              )}
            </div>
            {keySaved && (
              <p className="mt-1 text-[11px] text-success">
                Ключ сохранён в хранилище ОС. В настройки проекта и .inkflow он не записывается.
              </p>
            )}
            {form.vault_backend === 'dpapi' ? (
              <p className="mt-1.5 text-[11px] leading-snug text-secondary">
                Защита: Windows DPAPI (CryptProtectData) — ключ привязан к вашей учётной записи Windows.
              </p>
            ) : (
              <div className="mt-2 flex items-start gap-1.5 rounded-[8px] border border-warning/30 bg-warning/10 px-2 py-1.5 text-[11px] leading-snug text-warning">
                <ShieldAlert size={13} strokeWidth={1.8} className="mt-px shrink-0" />
                <span>
                  {presets?.vault_warning ??
                    'Windows DPAPI недоступен в этой ОС: используется резервное хранилище 0600 (не DPAPI).'}
                </span>
              </div>
            )}
          </div>

          <div className="grid grid-cols-3 gap-2">
            <Slider
              label="Таймаут"
              value={form.timeout_s}
              min={5}
              max={180}
              step={5}
              digits={0}
              unit="с"
              onChange={(v) => setForm({ ...form, timeout_s: v })}
              onDragEnd={() => commitField({ timeout_s: formRef.current?.timeout_s ?? form.timeout_s })}
            />
            <Slider
              label="Повторы"
              value={form.max_retries}
              min={0}
              max={6}
              step={1}
              digits={0}
              unit="раз"
              onChange={(v) => setForm({ ...form, max_retries: v })}
              onDragEnd={() => commitField({ max_retries: formRef.current?.max_retries ?? form.max_retries })}
            />
            <Slider
              label="Батч"
              value={form.batch_size}
              min={1}
              max={12}
              step={1}
              digits={0}
              unit="кроп."
              onChange={(v) => setForm({ ...form, batch_size: v })}
              onDragEnd={() => commitField({ batch_size: formRef.current?.batch_size ?? form.batch_size })}
            />
          </div>

          <div className="flex items-center gap-2">
            <button
              type="button"
              disabled={testing}
              onClick={() => void handleTest()}
              className="inline-flex items-center gap-1.5 rounded-control border border-hairline bg-surface px-3 py-1.5 text-[12px] font-medium text-primary hover:bg-[var(--bg-hover)] disabled:opacity-60"
            >
              {testing ? (
                <Loader2 size={13} className="animate-spin-slow" />
              ) : (
                <PlugZap size={13} strokeWidth={1.8} className="text-accent" />
              )}
              {testing ? 'Проверяем…' : 'Проверить подключение'}
            </button>
            {lastTest && (
              <span
                data-testid="ocr-test-result"
                className={cn(
                  'inline-flex min-w-0 flex-1 items-start gap-1 text-[11.5px] leading-snug',
                  lastTest.ok ? 'text-success' : 'text-danger',
                )}
              >
                {lastTest.ok ? (
                  <CheckCircle2 size={13} className="mt-px shrink-0" />
                ) : (
                  <XCircle size={13} className="mt-px shrink-0" />
                )}
                <span>
                  {lastTest.message}
                  {lastTest.ok && lastTest.latency_ms > 0 && (
                    <span className="tnum text-secondary"> · {Math.round(lastTest.latency_ms)} мс</span>
                  )}
                </span>
              </span>
            )}
          </div>
        </section>
      )}

      <section className="flex items-center justify-between gap-3 border-t border-hairline pt-3">
        <div className="inline-flex items-center gap-2 text-[12px] text-secondary">
          <Database size={14} strokeWidth={1.7} />
          <span>
            Кэш SHA-256: <span className="tnum font-medium text-primary">{form.cached_entries}</span> записей
          </span>
        </div>
        <button
          type="button"
          disabled={form.cached_entries === 0}
          onClick={() => void clearCache()}
          className="rounded-control border border-hairline px-2.5 py-1 text-[11.5px] text-secondary hover:bg-[var(--bg-hover)] hover:text-danger disabled:opacity-40"
        >
          Очистить кэш
        </button>
      </section>
    </div>
  );
}
