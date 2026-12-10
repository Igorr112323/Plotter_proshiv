import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { PdfPrint } from './PdfPrint';

const { mock } = vi.hoisted(() => ({mock:{plotterPdfInfo:vi.fn(), plotterPdfTrace:vi.fn(), plotterPdfPrepare:vi.fn()}}));
vi.mock('../lib/api', () => ({api:mock}));

describe('Печать по PDF', () => {
  it('требует загрузить и просмотреть каждую страницу перед подготовкой', async () => {
    mock.plotterPdfInfo.mockResolvedValue({pages:2});
    mock.plotterPdfTrace.mockResolvedValue({id:'reviewed-trace',page:1,pages:2,width_mm:210,height_mm:297,strokes:[[[10,10],[11,11]]],count:1,image:'AA==',mode:'vector',warning:'Проверьте страницу'});
    mock.plotterPdfPrepare.mockResolvedValue({prepared:true});
    const onPrepared = vi.fn();
    const view = render(<PdfPrint disabled={false} canPrepare onPrepared={onPrepared} onInvalidated={vi.fn()}/>);
    const file = new File(['pdf'], 'example.pdf', {type:'application/pdf'});
    const input = view.container.querySelector('input[type=file]')!;
    fireEvent.change(input, {target:{files:[file]}});
    await waitFor(() => expect(screen.getByText(/выбрано страниц: 2/)).toBeInTheDocument());
    fireEvent.click(screen.getByRole('button',{name:'Найти линии и показать превью'}));
    await waitFor(() => expect(screen.getByText(/Найдено линий: 1/)).toBeInTheDocument());
    const prepare = screen.getByRole('button',{name:'Подготовить эту страницу к печати'});
    expect(prepare).toBeDisabled();
    expect(mock.plotterPdfPrepare).not.toHaveBeenCalled();
    fireEvent.click(screen.getByLabelText(/Я просмотрел эту страницу/));
    fireEvent.click(prepare);
    await waitFor(() => expect(mock.plotterPdfPrepare).toHaveBeenCalledWith('reviewed-trace'));
    expect(onPrepared).toHaveBeenCalledTimes(1);
  });
});
