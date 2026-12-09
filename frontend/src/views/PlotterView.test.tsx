import { beforeEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { PlotterView } from './PlotterView';

const { mock } = vi.hoisted(() => ({ mock: {
  plotterSheet: vi.fn(), plotterPorts: vi.fn(), plotterSnapshot: vi.fn(), plotterConnect: vi.fn(), plotterSettings: vi.fn(), plotterStatus: vi.fn(), plotterProfile: vi.fn(), plotterJog: vi.fn(), plotterCalibration: vi.fn(), plotterCalibrationStart: vi.fn(), plotterCalibrationTest: vi.fn(), plotterCalibrationObserve: vi.fn(), plotterTerminal: vi.fn(),
} }));
vi.mock('../lib/api', () => ({ api: mock }));
const empty = { connected: false, desynced: false, report_mm_verified: false, status: null, job: { state: 'idle', total: 0, acked: 0, error: null } };
const connected = { ...empty, connected: true, no_limit_switches: true, pen_calibrated: false, settings: {'13': 0, '21': 0, '22': 0}, pen_commands: null };
const ready = { ...connected, report_mm_verified: true };

describe('Панель GRBL', () => {
  beforeEach(() => { vi.clearAllMocks(); mock.plotterSheet.mockResolvedValue({saved:null,draft:null}); mock.plotterPorts.mockResolvedValue([{port: 'COM9', description: 'CH340'}]); mock.plotterSnapshot.mockResolvedValueOnce(empty).mockResolvedValue(ready); mock.plotterCalibration.mockResolvedValue({initial: null, next_index: 0, pending: null, candidates: [], observations: []}); mock.plotterConnect.mockResolvedValue(connected); mock.plotterSettings.mockResolvedValue({'13': 0}); mock.plotterStatus.mockResolvedValue({...connected, report_mm_verified: true}); mock.plotterProfile.mockResolvedValue({status: 'ok'}); mock.plotterJog.mockResolvedValue({status: 'ok'}); });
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
});
