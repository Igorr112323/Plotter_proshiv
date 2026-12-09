import { beforeEach, describe, expect, it, vi } from 'vitest';
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { SheetPreview } from './SheetPreview';
import { useEditorStore } from '../store/useEditorStore';
import { createDocument, transact } from '../lib/editor/model';

const {mock} = vi.hoisted(() => ({mock:{plotterSheetPreview:vi.fn()}}));
vi.mock('../lib/api', () => ({api:mock}));
describe('Предпросмотр листа', () => {
  beforeEach(() => { vi.clearAllMocks(); useEditorStore.getState().loadDocument(createDocument('a')); mock.plotterSheetPreview.mockResolvedValue({page_id:'a',strokes:[[[20,30],[21,30]]],work_offsets:null}); });
  it('рисует координаты редактора и скрывает устаревший результат', async () => {
    render(<SheetPreview />);
    fireEvent.click(screen.getByRole('button',{name:'Обновить предпросмотр'}));
    await waitFor(() => expect(screen.getByRole('img',{name:'Предпросмотр страницы A4'}).querySelector('polyline')).toHaveAttribute('points','20,30 21,30'));
    act(() => useEditorStore.getState().setHistory(h => transact(h, d => {d.pages[0].name='Изменено';}))); 
    expect(await screen.findByText('Страница изменилась — обновите предпросмотр.')).toBeInTheDocument();
    expect(screen.getByRole('img',{name:'Предпросмотр страницы A4'}).querySelector('polyline')).toBeNull();
  });
});
