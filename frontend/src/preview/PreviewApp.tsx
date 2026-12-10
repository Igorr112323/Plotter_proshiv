import React, { useEffect, useRef, useState } from 'react';

interface PreviewStatus {
  available: boolean;
  status: string;
  message: string;
  profile_name: string | null;
  pen_width_mm: number;
  ink_color: string;
  ink_opacity: number;
}

interface PreviewRenderResponse {
  available: boolean;
  status: string;
  message: string;
  strokes_mm: [number, number][][];
  missing_chars: string[];
  truncated: boolean;
  lines: number;
  pen_width_mm?: number;
  ink_color?: string;
  ink_opacity?: number;
  page_width_mm: number;
  page_height_mm: number;
}

export const PreviewApp: React.FC = () => {
  const [text, setText] = useState('');
  const [status, setStatus] = useState<PreviewStatus | null>(null);
  const [render, setRender] = useState<PreviewRenderResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const abortRef = useRef<AbortController | null>(null);

  useEffect(() => {
    fetch('/api/preview/status')
      .then((res) => res.json())
      .then((data: PreviewStatus) => setStatus(data))
      .catch(() => setError('Не удалось проверить профиль почерка.'));
  }, []);

  useEffect(() => {
    if (!status?.available) {
      setRender(null);
      return;
    }

    const timer = window.setTimeout(() => {
      if (abortRef.current) {
        abortRef.current.abort();
      }
      const controller = new AbortController();
      abortRef.current = controller;
      setLoading(true);
      setError(null);

      fetch('/api/preview/render', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ text }),
        signal: controller.signal,
      })
        .then((res) => res.json())
        .then((data: PreviewRenderResponse) => {
          setRender(data);
          setLoading(false);
        })
        .catch((err) => {
          if (err?.name === 'AbortError') return;
          setError('Не удалось построить предпросмотр.');
          setLoading(false);
        });
    }, 120);

    return () => window.clearTimeout(timer);
  }, [text, status?.available]);

  const pageWidth = render?.page_width_mm ?? 170;
  const pageHeight = render?.page_height_mm ?? 60;
  const strokeWidth = render?.pen_width_mm ?? status?.pen_width_mm ?? 0.27;
  const strokeColor = render?.ink_color ?? status?.ink_color ?? '#1D3C96';
  const strokeOpacity = render?.ink_opacity ?? status?.ink_opacity ?? 0.92;
  const strokes = render?.strokes_mm ?? [];

  return (
    <div
      style={{
        minHeight: '100vh',
        background: '#F5F5F7',
        fontFamily: '-apple-system, BlinkMacSystemFont, "SF Pro Text", "Segoe UI", Roboto, sans-serif',
        color: '#1D1D1F',
        padding: '32px 24px',
        boxSizing: 'border-box',
      }}
    >
      <div
        style={{
          maxWidth: 820,
          margin: '0 auto',
          display: 'flex',
          flexDirection: 'column',
          gap: 20,
        }}
      >
        <header
          style={{
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            flexWrap: 'wrap',
            gap: 12,
          }}
        >
          <div>
            <h1
              style={{
                margin: 0,
                fontSize: 24,
                fontWeight: 600,
                letterSpacing: '-0.02em',
              }}
            >
              InkFlow — Предпросмотр
            </h1>
            <p
              style={{
                margin: '4px 0 0',
                fontSize: 13,
                color: '#6E6E73',
              }}
            >
              {status === null
                ? 'Загрузка почерка…'
                : status.available
                  ? `Почерк: «${status.profile_name ?? 'Живой почерк'}»`
                  : status.message}
            </p>
          </div>

          <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'flex-end', gap: 4 }}>
            <button
              type="button"
              disabled
              aria-disabled="true"
              style={{
                padding: '8px 18px',
                borderRadius: 980,
                border: '1px solid rgba(0, 0, 0, 0.08)',
                background: '#E5E5EA',
                color: '#8E8E93',
                fontSize: 14,
                fontWeight: 500,
                cursor: 'not-allowed',
              }}
            >
              Подключить
            </button>
            <span style={{ fontSize: 12, color: '#86868B' }}>Подключение добавим позже</span>
          </div>
        </header>

        <section
          style={{
            background: '#FFFFFF',
            borderRadius: 18,
            border: '1px solid rgba(0, 0, 0, 0.06)',
            padding: 20,
            boxShadow: '0 2px 12px rgba(0, 0, 0, 0.03)',
          }}
        >
          <label
            htmlFor="preview-text-input"
            style={{
              display: 'block',
              fontSize: 13,
              fontWeight: 600,
              color: '#1D1D1F',
              marginBottom: 8,
            }}
          >
            Введите текст
          </label>
          <textarea
            id="preview-text-input"
            value={text}
            onChange={(e) => setText(e.target.value)}
            placeholder="Введите текст"
            rows={4}
            style={{
              width: '100%',
              boxSizing: 'border-box',
              resize: 'vertical',
              borderRadius: 12,
              border: '1px solid rgba(0, 0, 0, 0.12)',
              padding: '12px 14px',
              fontSize: 15,
              lineHeight: 1.45,
              fontFamily: 'inherit',
              color: '#1D1D1F',
              background: '#FAFAFC',
              outline: 'none',
            }}
          />
        </section>

        <section
          style={{
            background: '#FFFFFF',
            borderRadius: 18,
            border: '1px solid rgba(0, 0, 0, 0.06)',
            padding: 20,
            boxShadow: '0 2px 12px rgba(0, 0, 0, 0.03)',
          }}
        >
          <div
            style={{
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'space-between',
              marginBottom: 12,
            }}
          >
            <span style={{ fontSize: 13, fontWeight: 600, color: '#1D1D1F' }}>Предпросмотр</span>
            {loading && <span style={{ fontSize: 12, color: '#86868B' }}>Обновление…</span>}
          </div>

          {error && (
            <div
              role="alert"
              style={{
                marginBottom: 12,
                padding: '10px 14px',
                borderRadius: 10,
                background: '#FFF2F2',
                color: '#C9342C',
                fontSize: 13,
              }}
            >
              {error}
            </div>
          )}

          {status && !status.available && (
            <div
              style={{
                padding: '28px 16px',
                borderRadius: 12,
                background: '#FAFAFC',
                border: '1px dashed rgba(0, 0, 0, 0.12)',
                textAlign: 'center',
                color: '#6E6E73',
                fontSize: 14,
              }}
            >
              {status.message}
            </div>
          )}

          {status?.available && (
            <>
              {render && render.missing_chars.length > 0 && (
                <div
                  role="alert"
                  style={{
                    marginBottom: 12,
                    padding: '10px 14px',
                    borderRadius: 10,
                    background: '#FFF8EC',
                    border: '1px solid rgba(255, 149, 0, 0.25)',
                    color: '#9A5B00',
                    fontSize: 13,
                  }}
                >
                  Неподдерживаемые символы: {render.missing_chars.map((c) => `«${c}»`).join(', ')}
                </div>
              )}

              {render && render.truncated && (
                <div
                  role="alert"
                  style={{
                    marginBottom: 12,
                    padding: '10px 14px',
                    borderRadius: 10,
                    background: '#FFF8EC',
                    border: '1px solid rgba(255, 149, 0, 0.25)',
                    color: '#9A5B00',
                    fontSize: 13,
                  }}
                >
                  Текст не поместился в область предпросмотра и был обрезан.
                </div>
              )}

              <div
                style={{
                  borderRadius: 12,
                  border: '1px solid rgba(0, 0, 0, 0.08)',
                  background: '#FFFFFF',
                  overflow: 'hidden',
                  minHeight: 180,
                }}
              >
                {strokes.length === 0 ? (
                  <div
                    style={{
                      height: 180,
                      display: 'flex',
                      alignItems: 'center',
                      justifyContent: 'center',
                      color: '#86868B',
                      fontSize: 14,
                    }}
                  >
                    {text.trim() ? 'Нет векторных траекторий для отображения.' : 'Начните ввод текста выше.'}
                  </div>
                ) : (
                  <svg
                    viewBox={`0 0 ${pageWidth} ${pageHeight}`}
                    style={{ width: '100%', height: 'auto', display: 'block' }}
                    aria-label="Предпросмотр почерка"
                  >
                    {strokes.map((pts, idx) => (
                      <polyline
                        key={idx}
                        fill="none"
                        stroke={strokeColor}
                        strokeWidth={strokeWidth}
                        strokeOpacity={strokeOpacity}
                        strokeLinecap="round"
                        strokeLinejoin="round"
                        points={pts.map(([x, y]) => `${x.toFixed(2)},${y.toFixed(2)}`).join(' ')}
                      />
                    ))}
                  </svg>
                )}
              </div>
            </>
          )}
        </section>
      </div>
    </div>
  );
};
