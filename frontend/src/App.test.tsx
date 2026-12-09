import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen } from '@testing-library/react';
import App from './App';
import { useAppStore } from './store/useAppStore';

function jsonResponse(body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status: 200,
    headers: { 'Content-Type': 'application/json' },
  });
}

describe('App shell', () => {
  beforeEach(() => {
    document.documentElement.classList.remove('dark');
    useAppStore.setState({
      activeTab: 'import',
      resolvedTheme: 'light',
      settings: { ...useAppStore.getState().settings, theme: 'light' },
    });

    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.startsWith('/api/plotter/ports')) return jsonResponse([]);
      if (url.startsWith('/api/plotter/snapshot')) return jsonResponse({ connected: false, desynced: false, status: null, job: {state: 'idle', total: 0, acked: 0, error: null} });
      if (url.startsWith('/api/health')) {
        return jsonResponse({
          status: 'ok',
          app_name: 'InkFlow Studio',
          version: '0.1.0',
          platform: 'Windows',
          python_version: '3.11.9',
          frozen: false,
          timestamp: new Date().toISOString(),
          capabilities: { units: 'mm', ui_language: 'ru', virtual_simulator: true },
        });
      }
      if (url.startsWith('/api/documents/current')) {
        return jsonResponse({ blank: null, filled: null });
      }
      if (url.startsWith('/api/settings') && init?.method === 'PATCH') {
        return jsonResponse(useAppStore.getState().settings);
      }
      if (url.startsWith('/api/settings')) {
        return jsonResponse(useAppStore.getState().settings);
      }
      return jsonResponse({});
    });
    vi.stubGlobal('fetch', fetchMock);
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('renders Russian Import screen and navigates between tabs', () => {
    render(<App />);
    expect(screen.getByText('Подготовьте документ к письму')).toBeInTheDocument();
    expect(screen.getByTestId('dropcard-filled')).toBeInTheDocument();
    expect(screen.getByTestId('dropcard-blank')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('tab', { name: /Плоттер/ }));
    expect(screen.getByText('Плоттер · GRBL')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Подключить' })).toBeInTheDocument();

    fireEvent.click(screen.getByRole('tab', { name: /Редактор/ }));
    expect(screen.getByTestId('sheet-viewport')).toBeInTheDocument();
  });

  it('toggles macOS dark mode from toolbar', () => {
    render(<App />);
    fireEvent.click(screen.getByRole('button', { name: 'Тёмная тема' }));
    expect(document.documentElement.classList.contains('dark')).toBe(true);
    expect(screen.getByRole('button', { name: 'Светлая тема' })).toBeInTheDocument();
  });
});
