import { beforeEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { PlotterView } from './PlotterView';
import { useEditorStore } from '../store/useEditorStore';

const { mock } = vi.hoisted(() => ({ mock: {
  plotterPdfInfo: vi.fn(), plotterPdfTrace: vi.fn(), plotterPdfPrepare: vi.fn(), plotterSheetPrepare: vi.fn(), plotterSheetConfirm: vi.fn(), plotterSheetCancel: vi.fn(), plotterSheetJob: vi.fn(), plotterSheetPause: vi.fn(), plotterSheetResume: vi.fn(), plotterSheet: vi.fn(), plotterPorts: vi.fn(), plotterSnapshot: vi.fn(), plotterConnect: vi.fn(), plotterSettings: vi.fn(), plotterStatus: vi.fn(), plotterProfile: vi.fn(), plotterJog: vi.fn(), plotterCalibration: vi.fn(), plotterCalibrationStart: vi.fn(), plotterCalibrationTest: vi.fn(), plotterCalibrationObserve: vi.fn(), plotterTerminal: vi.fn(),
} }));
vi.mock('../lib/api', () => ({ api: mock }));
const empty = { connected: false, desynced: false, report_mm_verified: false, status: null, job: { state: 'idle', total: 0, acked: 0, error: null } };
const connected = { ...empty, connected: true, no_limit_switches: true, pen_calibrated: false, settings: {'13': 0, '21': 0, '22': 0}, pen_commands: null };
const ready = { ...connected, report_mm_verified: true };

describe('Панель GRBL', () => {
  beforeEach(() => { useEditorStore.getState().loadDocument(null); vi.clearAllMocks(); mock.plotterSheetJob.mockResolvedValue({state:'idle', sent:0,total:0,stroke:0,strokes:0,error:null}); mock.plotterSheet.mockResolvedValue({saved:null,draft:null}); mock.plotterPorts.mockResolvedValue([{port: 'COM9', description: 'CH340'}]); mock.plotterSnapshot.mockResolvedValueOnce(empty).mockResolvedValue(ready); mock.plotterCalibration.mockResolvedValue({initial: null, next_index: 0, pending: null, candidates: [], observations: []}); mock.plotterConnect.mockResolvedValue(connected); mock.plotterSettings.mockResolvedValue({'13': 0}); mock.plotterStatus.mockResolvedValue({...connected, report_mm_verified: true}); mock.plotterProfile.mockResolvedValue({status: 'ok'}); mock.plotterJog.mockResolvedValue({status: 'ok'}); });
  it('предупреждает перед подключением и читает настройки только после открытия', async () => {
    const confirm = vi.spyOn(window, 'confirm').mockReturnValue(true);
    render(<PlotterView />);
    fireEvent.change(screen.getByLabelText('Порт'), {target: {value: 'COM9'}});
    fireEvent.click(screen.getByRole('button', {name: 'Подключить'}));
    await waitFor(() => expect(mock.plotterConnect).toHaveBeenCalledWith(expect.objectContaining({port: 'COM9', pen_raised_confirmed: true})));
    expect(confirm).toHaveBeenCalledWith(expect.stringContaining('Убедись, что перо поднято'));
    await waitFor(() => expect(mock.plotterSettings).toHaveBeenCalledTimes(1));
    expect(mock.plotterStatus).not.toHaveBeenCalled();
    expect(screen.getByRole('button', {name: /X\+ →/})).toBeDisabled();
    fireEvent.click(screen.getByRole('button', {name: 'Прочитать $$'}));
    await waitFor(() => expect(mock.plotterSettings).toHaveBeenCalled());
    await waitFor(() => expect(mock.plotterStatus).toHaveBeenCalled());
    expect(screen.getByRole('button', {name: /X\+ →/})).toBeDisabled();
    fireEvent.click(screen.getByRole('button', {name: 'Применить профиль'}));
    await waitFor(() => expect(screen.getByRole('button', {name: /X\+ →/})).toBeDisabled());
    expect(mock.plotterJog).not.toHaveBeenCalled();
    confirm.mockRestore();
  });
  it('показывает открытый порт отдельно от ответа Hold и не запускает калибровку', async () => {
    mock.plotterSnapshot.mockReset();
    mock.plotterSnapshot.mockResolvedValue({ ...ready, status: { state: 'Hold:0', mpos: [512.08, 1.2, 0], mpos_derived: false, wpos: null, feed: 0, spindle: 0, pins: 'XY' } });
    render(<PlotterView />);
    await waitFor(() => expect(screen.getByText(/COM\/транспорт открыт · получен ответ контроллера/)).toBeInTheDocument());
    expect(screen.getByText('Hold:0')).toBeInTheDocument();
    expect(screen.getAllByText(/В очереди могут оставаться движения/).length).toBeGreaterThan(0);
    expect(screen.getByText(/машинная позиция XY вне диапазона/)).toBeInTheDocument();
    expect(screen.getByRole('button', {name: 'Калибровать лист'})).toBeDisabled();
    expect(screen.getByRole('button', {name: 'Нет'})).toBeDisabled();
    expect(mock.plotterCalibrationStart).not.toHaveBeenCalled();
    expect(mock.plotterJog).not.toHaveBeenCalled();
    expect(mock.plotterStatus).not.toHaveBeenCalled();
  });
  it('не выдаёт открытие порта за подтверждённый ответ контроллера', async () => {
    mock.plotterSnapshot.mockReset(); mock.plotterSnapshot.mockResolvedValue(ready);
    render(<PlotterView />);
    await waitFor(() => expect(screen.getByText(/COM\/транспорт открыт · ответ состояния ещё не получен/)).toBeInTheDocument());
    expect(screen.getAllByText(/Состояние контроллера ещё не получено/).length).toBeGreaterThan(0);
  });
  it('проверяет кандидаты по одному и показывает ответ терминала', async () => {
    vi.spyOn(window, 'confirm').mockReturnValue(true);
    mock.plotterSnapshot.mockReset(); mock.plotterSnapshot.mockResolvedValue(ready);
    const start = {initial: 'down', next_index: 0, pending: null, candidates: ['G1 Z0 F8000', 'G1 Z5 F8000'], observations: []};
    mock.plotterCalibrationStart.mockResolvedValue(start);
    mock.plotterCalibrationTest.mockResolvedValue({...start, pending: 'G1 Z0 F8000'});
    mock.plotterCalibrationObserve.mockResolvedValue({...start, next_index: 1, observations: [{command:'G1 Z0 F8000', result:'up'}]});
    mock.plotterTerminal.mockResolvedValue({lines: ['[VER:1.3a]', 'ok']});
    render(<PlotterView />);
    await waitFor(() => expect(screen.getByRole('button', {name: 'Нет'})).toBeEnabled());
    fireEvent.click(screen.getByRole('button', {name:'Нет'}));
    await waitFor(() => expect(mock.plotterCalibrationStart).toHaveBeenCalledWith('down'));
    fireEvent.click(screen.getByRole('button', {name:'Проверить кандидат'}));
    await waitFor(() => expect(mock.plotterCalibrationTest).toHaveBeenCalledWith(0));
    fireEvent.click(screen.getByRole('button', {name:'Поднялось'}));
    await waitFor(() => expect(mock.plotterCalibrationObserve).toHaveBeenCalledWith('up'));
    expect(screen.getByText('G1 Z5 F8000')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', {name:'Сырой терминал'}));
    fireEvent.click(screen.getByRole('button', {name:'$I'}));
    fireEvent.click(screen.getByRole('button', {name:'Отправить'}));
    await waitFor(() => expect(screen.getByLabelText('История терминала')).toHaveTextContent('[VER:1.3a]'));
    vi.restoreAllMocks();
  });
  it('подготавливает страницу и отправляет подтверждение BL кнопкой Писать', async () => {
    vi.spyOn(window, 'confirm').mockReturnValue(true);
    useEditorStore.getState().loadDocument({activePageId:'p',pages:[{id:'p',name:'P',guides:[],layers:[{id:'t',name:'T',type:'text',visible:true,locked:false,x:1,baseline:20,width:100,text:'Привет',profileId:'p',xHeight:2,ascender:2,descender:1}]}]});
    mock.plotterSnapshot.mockReset(); mock.plotterSnapshot.mockResolvedValue({...ready, pen_calibrated:true, pen_z_bounds:{min:-10,max:10}});
    mock.plotterSheet.mockResolvedValue({saved:{sheetWidthMm:210,sheetHeightMm:297,createdAt:'2026-01-01',port:'COM9',corners:{}},draft:null});
    mock.plotterSheetPrepare.mockResolvedValue({prepared:true});
    mock.plotterSheetConfirm.mockResolvedValue({state:'running',sent:2,total:10,stroke:1,strokes:4,error:null});
    render(<PlotterView />);
    expect(screen.getByRole('button',{name:'Писать'})).toBeDisabled();
    await waitFor(() => expect(screen.getByRole('button',{name:'Подготовить · поднять перо'})).toBeEnabled());
    fireEvent.click(screen.getByRole('button',{name:'Подготовить · поднять перо'}));
    await waitFor(() => expect(screen.getByLabelText(/Подтверждаю: перо подведено/)).toBeInTheDocument());
    expect(screen.getByRole('button',{name:'Писать'})).toBeDisabled();
    fireEvent.click(screen.getByLabelText(/Подтверждаю: перо подведено/));
    await waitFor(() => expect(screen.getByRole('button',{name:'Писать'})).toBeEnabled());
    expect(mock.plotterSheetConfirm).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole('button',{name:'Писать'}));
    await waitFor(() => expect(mock.plotterSheetConfirm).toHaveBeenCalledTimes(1));
    expect(screen.getByText(/Штрих 1 из 4/)).toBeInTheDocument();
    expect(screen.getByRole('button',{name:'Остановить'})).toBeEnabled();
    vi.restoreAllMocks();
  });

  it('после просмотра PDF подготавливает трассировку и запускает общий шлюз', async () => {
    vi.spyOn(window, 'confirm').mockReturnValue(true);
    mock.plotterSnapshot.mockReset(); mock.plotterSnapshot.mockResolvedValue({...ready, pen_calibrated:true, pen_z_bounds:{min:-10,max:10}});
    mock.plotterSheet.mockResolvedValue({saved:{sheetWidthMm:210,sheetHeightMm:297,createdAt:'2026-01-01',port:'COM9',corners:{}},draft:null});
    mock.plotterPdfInfo.mockResolvedValue({pages:1});
    mock.plotterPdfTrace.mockResolvedValue({id:'pdf-token',page:1,pages:1,width_mm:210,height_mm:297,strokes:[[[1,1],[2,2]]],count:1,image:'AA==',mode:'vector',warning:'Проверьте страницу'});
    mock.plotterPdfPrepare.mockResolvedValue({prepared:true});
    mock.plotterSheetConfirm.mockResolvedValue({state:'running',sent:1,total:8,stroke:0,strokes:1,error:null});
    const view = render(<PlotterView />);
    await waitFor(() => expect(screen.getByText(/Калибровка: готова/)).toBeInTheDocument());
    fireEvent.change(view.container.querySelector('input[type=file]')!, {target:{files:[new File(['pdf'],'example.pdf',{type:'application/pdf'})]}});
    await waitFor(() => expect(screen.getByText(/выбрано страниц: 1/)).toBeInTheDocument());
    fireEvent.click(screen.getByRole('button',{name:'Найти линии и показать превью'}));
    await waitFor(() => expect(screen.getByText(/Найдено линий: 1/)).toBeInTheDocument());
    fireEvent.click(screen.getByLabelText(/Я просмотрел эту страницу/));
    fireEvent.click(screen.getByRole('button',{name:'Подготовить эту страницу к печати'}));
    await waitFor(() => expect(mock.plotterPdfPrepare).toHaveBeenCalledWith('pdf-token'));
    expect(mock.plotterSheetConfirm).not.toHaveBeenCalled();
    fireEvent.click(screen.getByLabelText(/Подтверждаю: перо подведено/));
    fireEvent.click(screen.getByRole('button',{name:'Писать'}));
    await waitFor(() => expect(mock.plotterSheetConfirm).toHaveBeenCalledTimes(1));
    vi.restoreAllMocks();
  });

});
