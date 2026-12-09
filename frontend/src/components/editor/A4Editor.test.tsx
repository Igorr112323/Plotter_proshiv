import { describe, it, vi, expect, beforeEach } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { A4Editor } from './A4Editor';

const { renderText, reuse, loadProfiles } = vi.hoisted(() => ({ renderText: vi.fn(), reuse: vi.fn(), loadProfiles: vi.fn() }));
vi.mock('../../lib/api', () => ({ api: { renderHandwritingText: renderText, selectPhotoReuse: reuse } }));
vi.mock('../../store/useAppStore', () => ({ useAppStore: (selector: (v: unknown) => unknown) => selector({ blank: null, filled: null, activePage: 0, analysis: null }) }));
vi.mock('../../store/useHandwritingStore', () => ({ useHandwritingStore: (selector: (v: unknown) => unknown) => selector({ profiles: [{id:'saved',name:'Сохранённый'}], loadProfiles }) }));

describe('Предварительный редактор A4', () => {
  beforeEach(() => { vi.clearAllMocks(); loadProfiles.mockResolvedValue(undefined); reuse.mockResolvedValue({ explicit_reuse: true }); renderText.mockResolvedValue({strokes_mm: [[[0,0],[1,1]]], missing_chars: [], truncated: false}); });
  it('добавляет текст, явно выбирает профиль и обновляет только его рендер', async () => {
    render(<A4Editor />);
    fireEvent.click(screen.getByRole('button',{name:'+ Текст'}));
    fireEvent.change(screen.getByLabelText('Почерк'), {target:{value:'saved'}});
    await waitFor(() => expect(reuse).toHaveBeenCalledWith('saved'));
    await waitFor(() => expect(renderText).toHaveBeenCalledTimes(1));
    fireEvent.change(screen.getByLabelText('Интервал букв'), {target:{value:'.2'}});
    fireEvent.change(screen.getByLabelText('Интервал слов'), {target:{value:'1'}});
    fireEvent.change(screen.getByLabelText('Межстрочный интервал, мм'), {target:{value:'6'}});
    fireEvent.change(screen.getByLabelText('Выравнивание'), {target:{value:'center'}});
    await waitFor(() => expect(renderText).toHaveBeenCalledTimes(2));
    expect(renderText.mock.calls[1][0]).toMatchObject({line_pitch_mm:6,style_override:{letter_spacing:.2,word_spacing:1}});
    expect(renderText.mock.calls[0][0]).toMatchObject({profile_id:'saved',ink_color:'#28429C',pen_width_mm:.225,ink_opacity:.88});
    fireEvent.change(screen.getByLabelText('Текст'),{target:{value:'Новая фраза'}});
    await waitFor(() => expect(renderText).toHaveBeenCalledTimes(3));
    fireEvent.click(screen.getByRole('button',{name:'Дублировать'}));
    expect(screen.getAllByText(/Текст/).length).toBeGreaterThan(1);
    fireEvent.click(screen.getByRole('button',{name:'Удалить'}));
    fireEvent.click(screen.getByRole('button',{name:/Отменить/}));
    expect(screen.getByText('Текст — копия')).toBeInTheDocument();
  });
  it('создаёт ручную направляющую и прижимает к ней текст', () => {
    render(<A4Editor />);
    fireEvent.change(screen.getByLabelText('Направляющая, мм'), {target:{value:'80'}});
    fireEvent.click(screen.getByRole('button',{name:'Добавить'}));
    fireEvent.click(screen.getByRole('button',{name:'+ Текст'}));
    fireEvent.click(screen.getByRole('button',{name:'Прижать к ближайшей линии'}));
    expect(screen.getByText('Базовая линия: 80.00 мм')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button',{name:/Отменить/}));
    expect(screen.getByText('Базовая линия: 50.00 мм')).toBeInTheDocument();
  });
});
