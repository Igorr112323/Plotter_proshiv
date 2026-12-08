import { describe, it, expect, vi } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { PhotoMatcherStudio } from './PhotoMatcherStudio';
const { matchPhoto, selectPhotoReuse, select } = vi.hoisted(() => ({ matchPhoto: vi.fn(), selectPhotoReuse: vi.fn(), select: vi.fn() }));
vi.mock('../../lib/api', () => ({ api: { matchPhoto, selectPhotoReuse } }));
vi.mock('../../store/useHandwritingStore', () => ({ useHandwritingStore: (fn: (s: unknown) => unknown) => fn({ packs: [], selectProfile: select, loadProfiles: vi.fn() }) }));
describe('Поиск почерка по фото', () => {
  it('показывает совпадения и явно записывает повтор', async () => {
    matchPhoto.mockResolvedValue({ features: { slant_deg: 12, x_height_px: 20, aspect_ratio: 1, spacing_ratio: .2 }, warnings: ['Предупреждение'], candidates: [{ profile_id: 'p1', name: 'Почерк', confidence_pct: 80, status: 'possible_match', explanation: 'Сходство', preview_svg: '<svg></svg>' }] });
    selectPhotoReuse.mockResolvedValue({ explicit_reuse: true });
    select.mockResolvedValue(undefined);
    render(<PhotoMatcherStudio locked={false} />);
    fireEvent.drop(screen.getByRole('button', { name: 'Выбрать фото почерка' }), { dataTransfer: { files: [new File(['pdf'], 'file.pdf', { type: 'application/pdf' })] } });
    fireEvent.click(screen.getByRole('button', { name: 'Найти совпадения' }));
    expect(await screen.findByText('Почерк · 80%')).toBeInTheDocument();
    expect(screen.getByText('Предупреждение')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Использовать этот почерк' }));
    await waitFor(() => expect(selectPhotoReuse).toHaveBeenCalledWith('p1'));
    expect(await screen.findByText('Повтор по запросу')).toBeInTheDocument();
  });
});
