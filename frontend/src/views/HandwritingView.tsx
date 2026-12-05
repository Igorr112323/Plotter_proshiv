import { useEffect, useRef, useState } from 'react';
import { Camera, Database, Fingerprint, ShieldCheck, Sparkles, Trash2, Upload } from 'lucide-react';
import { useAppStore } from '../store/useAppStore';

export function HandwritingView() {
  const [photoUrl, setPhotoUrl] = useState<string | null>(null);
  const [photoMeta, setPhotoMeta] = useState<{ name: string; width: number; height: number } | null>(null);
  const inputRef = useRef<HTMLInputElement>(null);
  const pushToast = useAppStore((s) => s.pushToast);
  const setActiveTab = useAppStore((s) => s.setActiveTab);

  useEffect(() => {
    return () => {
      if (photoUrl) URL.revokeObjectURL(photoUrl);
    };
  }, [photoUrl]);

  const handlePhoto = (file: File | undefined) => {
    if (!file) return;
    if (!file.type.startsWith('image/')) {
      pushToast('Выберите изображение (JPG, PNG, HEIC после конвертации)', 'warning');
      return;
    }
    const url = URL.createObjectURL(file);
    const img = new Image();
    img.onload = () => {
      setPhotoMeta({ name: file.name, width: img.naturalWidth, height: img.naturalHeight });
    };
    setPhotoUrl((prev) => {
      if (prev) URL.revokeObjectURL(prev);
      return url;
    });
  };

  const clearPhoto = () => {
    if (photoUrl) URL.revokeObjectURL(photoUrl);
    setPhotoUrl(null);
    setPhotoMeta(null);
  };

  return (
    <div className="h-full overflow-y-auto">
      <div className="mx-auto max-w-[1040px] px-8 py-8">
        <div className="flex flex-wrap items-end justify-between gap-4">
          <div>
            <h1 className="text-[24px] font-semibold tracking-[-0.025em] text-primary">Мои почерки</h1>
            <p className="mt-1 text-[13px] text-secondary">
              Каждый новый документ получает профиль, которого ещё не было в локальной базе
            </p>
          </div>
          <div className="flex items-center gap-2 text-[11.5px] text-secondary">
            <span className="inline-flex items-center gap-1.5 rounded-full border border-hairline bg-surface px-2.5 py-1">
              <Database size={12.5} strokeWidth={1.7} />
              SQLite · 0 профилей
            </span>
            <span className="inline-flex items-center gap-1.5 rounded-full border border-success/25 bg-success/10 px-2.5 py-1 text-success">
              <ShieldCheck size={12.5} strokeWidth={1.8} />
              Anti-Collision активен
            </span>
          </div>
        </div>

        <div className="mt-6 grid gap-5 lg:grid-cols-[1.1fr_1fr]">
          {/* Empty library state */}
          <div className="flex min-h-[360px] flex-col items-center justify-center rounded-card border border-hairline bg-surface p-8 text-center shadow-card">
            <div className="flex h-14 w-14 items-center justify-center rounded-[16px] bg-accent-soft text-accent">
              <Fingerprint size={28} strokeWidth={1.5} />
            </div>
            <h2 className="mt-4 text-[16px] font-semibold text-primary">Пока ни одного сохранённого почерка</h2>
            <p className="mt-1.5 max-w-[330px] text-[12.5px] leading-relaxed text-secondary">
              Первый профиль будет синтезирован автоматически при подготовке документа: 25+ параметров стиля,
              карта аллографов и Farthest-Point проверка по всей истории.
            </p>
            <div className="mt-5 inline-flex items-center gap-2 rounded-full bg-app px-3 py-1 text-[11.5px] text-secondary">
              <Sparkles size={13} strokeWidth={1.7} className="text-accent" />
              Однолинейный движок и реестр SQLite — Этап 3
            </div>
            <button
              type="button"
              onClick={() => setActiveTab('editor')}
              className="mt-5 rounded-control border border-hairline bg-surface px-4 py-1.5 text-[12.5px] font-medium text-primary shadow-sm transition-colors hover:bg-[var(--bg-hover)]"
            >
              Вернуться к документу
            </button>
          </div>

          {/* Photo style matcher card */}
          <div className="flex min-h-[360px] flex-col rounded-card border border-hairline bg-surface p-5 shadow-card">
            <div className="flex items-start gap-3">
              <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-[10px] bg-[#AF52DE]/10 text-[#AF52DE]">
                <Camera size={18} strokeWidth={1.65} />
              </div>
              <div>
                <h2 className="text-[15px] font-semibold text-primary">Повторить почерк по фото</h2>
                <p className="mt-0.5 text-[12px] leading-snug text-secondary">
                  Снимок прошлой работы → Топ-3 совпадений из базы или клонирование стиля
                </p>
              </div>
            </div>

            <input
              ref={inputRef}
              type="file"
              accept="image/*"
              className="hidden"
              data-testid="photo-input"
              onChange={(e) => {
                handlePhoto(e.target.files?.[0]);
                e.target.value = '';
              }}
            />

            {photoUrl ? (
              <div className="mt-4 flex flex-1 flex-col">
                <div className="relative flex-1 overflow-hidden rounded-[12px] border border-hairline bg-app">
                  <img src={photoUrl} alt="Фото почерка" className="max-h-[250px] w-full object-contain" />
                </div>
                <div className="mt-3 flex items-center justify-between gap-2">
                  <div className="min-w-0">
                    <p className="truncate text-[12.5px] font-medium text-primary">{photoMeta?.name ?? 'Фото'}</p>
                    {photoMeta && (
                      <p className="tnum text-[11.5px] text-secondary">
                        {photoMeta.width} × {photoMeta.height} px
                      </p>
                    )}
                  </div>
                  <div className="flex shrink-0 gap-2">
                    <button
                      type="button"
                      onClick={() => inputRef.current?.click()}
                      className="rounded-[8px] border border-hairline px-2.5 py-1 text-[12px] text-primary hover:bg-[var(--bg-hover)]"
                    >
                      Заменить
                    </button>
                    <button
                      type="button"
                      onClick={clearPhoto}
                      aria-label="Убрать фото"
                      className="rounded-[8px] p-1.5 text-secondary hover:bg-danger/10 hover:text-danger"
                    >
                      <Trash2 size={14} strokeWidth={1.7} />
                    </button>
                  </div>
                </div>
                <p className="mt-3 rounded-[10px] bg-app px-3 py-2 text-[11.5px] leading-snug text-secondary">
                  Фото готово к обработке. Модуль <span className="font-medium text-primary">PhotoStyleMatcher</span>{' '}
                  (выравнивание перспективы, компенсация теней, Топ-3 и клонирование) подключается на Этапе 6.
                </p>
              </div>
            ) : (
              <button
                type="button"
                onClick={() => inputRef.current?.click()}
                onDragOver={(e) => e.preventDefault()}
                onDrop={(e) => {
                  e.preventDefault();
                  handlePhoto(e.dataTransfer.files?.[0]);
                }}
                className="mt-4 flex flex-1 flex-col items-center justify-center rounded-[12px] border border-dashed border-hairline bg-app/40 px-4 py-8 transition-colors hover:border-accent/40 hover:bg-accent-soft/30"
              >
                <Upload size={24} strokeWidth={1.5} className="mb-2 text-secondary" />
                <span className="text-[13px] font-medium text-primary">Загрузить фото рукописной страницы</span>
                <span className="mt-1 text-[11.5px] text-secondary">Перетащите снимок с телефона или скан</span>
              </button>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
