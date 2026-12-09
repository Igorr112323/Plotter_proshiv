import { beforeEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { SheetWizard } from './SheetWizard';

const {mock} = vi.hoisted(() => ({mock: {plotterSheet: vi.fn(), plotterSheetStart: vi.fn(), plotterSheetCapture: vi.fn(), plotterSheetJog: vi.fn(), plotterSheetFinish: vi.fn(), plotterSheetReset: vi.fn()}}));
vi.mock('../lib/api', () => ({api: mock}));
const draft = {width:210,height:297,port:'COM9',corners:{},errors:[],session_valid:true};
describe('Мастер листа', () => {
  beforeEach(() => { vi.clearAllMocks(); mock.plotterSheet.mockResolvedValue({saved:null,draft:null}); mock.plotterSheetStart.mockResolvedValue({saved:null,draft}); vi.spyOn(window,'confirm').mockReturnValue(true); });
  it('показывает порядок углов и не разрешает непроверенное движение', async () => {
    mock.plotterSheetCapture.mockResolvedValue({saved:null,draft:{...draft,corners:{bl:{x:0,y:0}}}});
    render(<SheetWizard connected ready penCalibrated={false} />);
    fireEvent.click(await screen.findByRole('button',{name:'Калибровать лист'}));
    await screen.findByText('Подведите перо к левому нижнему углу листа');
    expect(screen.getByText('Угол 1 из 4')).toBeInTheDocument();
    expect(screen.getByRole('button',{name:'Перемещение →'})).toBeDisabled();
    fireEvent.click(screen.getByRole('button',{name:'Это левый нижний угол'}));
    await waitFor(() => expect(mock.plotterSheetCapture).toHaveBeenCalledWith('bl'));
    expect(await screen.findByText('Подведите перо к правому нижнему углу листа')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button',{name:'Перезаписать BL'}));
    expect(screen.getByText('Угол 1 из 4')).toBeInTheDocument();
  });
  it('отправляет выбранный относительный шаг, если перо калибровано', async () => {
    mock.plotterSheet.mockResolvedValue({saved:null,draft});
    mock.plotterSheetJog.mockResolvedValue({saved:null,draft});
    render(<SheetWizard connected ready penCalibrated />);
    const right = await screen.findByRole('button',{name:'Перемещение →'});
    fireEvent.change(screen.getByLabelText('Шаг, мм'), {target:{value:'10'}});
    fireEvent.click(right);
    await waitFor(() => expect(mock.plotterSheetJog).toHaveBeenCalledWith(10,0));
  });
  it('блокирует отметку после смены подключения', async () => {
    mock.plotterSheet.mockResolvedValue({saved:null,draft:{...draft,session_valid:false}});
    render(<SheetWizard connected ready penCalibrated={false} />);
    expect(await screen.findByText('Подключение изменилось. Начните калибровку заново.')).toBeInTheDocument();
    expect(screen.getByRole('button',{name:'Это левый нижний угол'})).toBeDisabled();
  });
});
