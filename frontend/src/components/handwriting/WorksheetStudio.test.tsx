import { beforeEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { WorksheetStudio } from './WorksheetStudio';

const { importWorksheet, loadPacks } = vi.hoisted(() => ({ importWorksheet: vi.fn(), loadPacks: vi.fn() }));
vi.mock('../../lib/api', () => ({ api: { importHandwritingWorksheet: importWorksheet } }));
vi.mock('../../store/useHandwritingStore', () => ({
  useHandwritingStore: (selector: (state: { loadPacks: typeof loadPacks }) => unknown) => selector({ loadPacks }),
}));

describe('Бланк A4', () => {
  beforeEach(() => { vi.clearAllMocks(); loadPacks.mockResolvedValue(undefined); });
  it('downloads the selected worksheet and imports photo with progress and summary', async () => {
    importWorksheet.mockResolvedValue({
      pack_id: 'user_test', extracted_chars: 87, total_variants: 120, cyrillic_coverage_pct: 100,
      missing_chars: [], rotated_pages: 1, warnings: ['Проверьте буквы'],
      preview: { svg: '<svg xmlns="http://www.w3.org/2000/svg"></svg>' },
    });
    render(<WorksheetStudio locked={false} />);
    fireEvent.change(screen.getByLabelText('Режим бланка'), { target: { value: 'full' } });
    expect(screen.getByRole('link', { name: /Скачать PDF-бланк/ }).getAttribute('href')).toContain('mode=full');
    const photo = new File(['image'], 'photo.jpg', { type: 'image/jpeg' });
    fireEvent.drop(screen.getByRole('button', { name: 'Выбрать фото или скан бланка' }), { dataTransfer: { files: [photo] } });
    fireEvent.click(screen.getByRole('button', { name: /Создать почерк/ }));
    await waitFor(() => expect(importWorksheet).toHaveBeenCalledWith([photo], 'Мой почерк', 'full', true));
    expect(await screen.findByText(/87 знаков/)).toBeInTheDocument();
    expect(screen.getByText('Проверьте буквы')).toBeInTheDocument();
    expect(loadPacks).toHaveBeenCalledWith(true);
  });
  it('позволяет отключить улучшение', async () => {
    importWorksheet.mockResolvedValue({ extracted_chars: 1, total_variants: 1, cyrillic_coverage_pct: 0, warnings: [], preview: { svg: '<svg></svg>' } });
    render(<WorksheetStudio locked={false} />);
    const option = screen.getByRole('checkbox', { name: /Улучшить качество/ });
    expect(option).toBeChecked();
    fireEvent.click(option);
    const photo = new File(['image'], 'photo.jpg', { type: 'image/jpeg' });
    fireEvent.drop(screen.getByRole('button', { name: 'Выбрать фото или скан бланка' }), { dataTransfer: { files: [photo] } });
    fireEvent.click(screen.getByRole('button', { name: /Создать почерк/ }));
    await waitFor(() => expect(importWorksheet).toHaveBeenCalledWith([photo], 'Мой почерк', 'compact', false));
  });
  it('rejects unsupported files', () => {
    render(<WorksheetStudio locked={false} />);
    fireEvent.drop(screen.getByRole('button', { name: 'Выбрать фото или скан бланка' }), {
      dataTransfer: { files: [new File(['x'], 'bad.exe')] },
    });
    expect(screen.getByRole('alert')).toHaveTextContent('JPG, PNG или PDF');
    expect(importWorksheet).not.toHaveBeenCalled();
  });
});
