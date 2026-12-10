import { useCallback, useEffect, useRef, useState } from 'react';
import { useEditorStore } from '../store/useEditorStore';
import { useWritingModeStore } from '../store/useWritingModeStore';
import { SheetPreview } from './SheetPreview';
import { SheetWizard } from './SheetWizard';
import { PdfPrint } from './PdfPrint';
import { api, type CalibrationState, type PlotterSnapshot, type SheetState, type SheetJobStatus } from '../lib/api';

type Snapshot = PlotterSnapshot;
type Port = { port: string; description: string };
type Profile = { min_x: number; min_y: number; max_x: number; max_y: number; max_feed: number; pen_mode: 'disabled' | 'servo' | 'z'; pen_up: number; pen_down: number; up_command: 'm3' | 'm5'; z_min: number; z_max: number; homing_enabled: boolean; no_limit_switches: boolean };
const INITIAL: Profile = { min_x: 0, min_y: 0, max_x: 210, max_y: 297, max_feed: 5000, pen_mode: 'disabled', pen_up: 0, pen_down: 0, up_command: 'm3', z_min: -10, z_max: 10, homing_enabled: false, no_limit_switches: true };
const button = 'rounded-lg border border-hairline bg-surface px-3 py-2 text-xs hover:bg-app disabled:opacity-40';
const input = 'w-full rounded-lg border border-hairline bg-surface px-2 py-1.5 text-xs';
const card = 'rounded-card border border-hairline bg-surface p-5 shadow-card';
const coord = (value: number | null | undefined) => value == null ? '—' : value.toFixed(2);

export function PlotterView() {
  const continuous = useWritingModeStore(s => s.continuous);
  const [tab, setTab] = useState<'control' | 'terminal'>('control');
  const [sheet, setSheet] = useState<SheetState | null>(null);
  const [sheetJob, setSheetJob] = useState<SheetJobStatus | null>(null);
  const [prepared, setPrepared] = useState(false);
  const [preparedKind, setPreparedKind] = useState<'editor' | 'pdf' | null>(null);
  const [blConfirmed, setBlConfirmed] = useState(false);
  const editor = useEditorStore(s => s.history.present);
  const preparedEditor = useRef<typeof editor | null>(null);
  const preparedContinuous = useRef(continuous);
  const [wizard, setWizard] = useState<CalibrationState | null>(null);
  const [upCommand, setUpCommand] = useState('');
  const [downCommand, setDownCommand] = useState('');
  const [terminal, setTerminal] = useState('');
  const [history, setHistory] = useState<string[]>([]);
  const [ports, setPorts] = useState<Port[]>([]);
  const [transport, setTransport] = useState<'serial' | 'bluetooth'>('serial');
  const [port, setPort] = useState('');
  const [baud, setBaud] = useState(115200);
  const [channel, setChannel] = useState(1);
  const [profile, setProfile] = useState<Profile>(INITIAL);
  const [profileDirty, setProfileDirty] = useState(true);
  const [snapshot, setSnapshot] = useState<Snapshot | null>(null);
  const [step, setStep] = useState(1);
  const [feed, setFeed] = useState(500);
  const [settings, setSettings] = useState<Record<string, number> | null>(null);
  const [settingNumber, setSettingNumber] = useState(20);
  const [settingValue, setSettingValue] = useState(0);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const running = ['running', 'paused', 'pausing', 'stopping', 'resuming', 'raising'].includes(sheetJob?.state ?? '') || snapshot?.job.state === 'running' || snapshot?.job.state === 'paused';
  const connected = snapshot?.connected ?? false;
  const activePage = editor.pages.find(p => p.id === editor.activePageId);
  const hasText = !!activePage?.layers.some(layer => layer.type === 'text' && layer.visible && layer.text.trim());
  const printReasons = [
    !connected && 'подключите плоттер',
    !sheet?.saved && 'выполните калибровку листа',
    !snapshot?.pen_calibrated && 'выполните калибровку пера',
    !hasText && preparedKind !== 'pdf' && 'добавьте текст на активную страницу редактора',
    !prepared && 'подготовьте задание',
    !blConfirmed && 'подтвердите левый нижний угол BL',
  ].filter(Boolean);
  const update = useCallback((p: Partial<Profile>) => { setProfile(v => ({ ...v, ...p })); setProfileDirty(true); }, []);
  const refresh = useCallback(async () => { setSnapshot(await api.plotterStatus()); }, []);
  const action = async (fn: () => Promise<unknown>, refreshAfter = false) => {
    setBusy(true); setError('');
    try { await fn(); if (refreshAfter) await refresh(); }
    catch (e) { setError(e instanceof Error ? e.message : 'Ошибка плоттера'); }
    finally { setBusy(false); }
  };
  const refreshPorts = () => action(async () => setPorts(await api.plotterPorts()));
  const connectPort = () => action(async () => { setSettings(null); const connectedSnapshot = await api.plotterConnect({ port, baud, transport, channel, pen_raised_confirmed: true }); setSnapshot(connectedSnapshot); setProfile(p => ({...p, no_limit_switches: connectedSnapshot.no_limit_switches})); setSettings(await api.plotterSettings()); setSnapshot(await api.plotterSnapshot()); });
  useEffect(() => { void api.plotterPorts().then(setPorts).catch(() => undefined); void api.plotterSnapshot().then(s => { setSnapshot(s); if (s.connected) setProfile(p => ({ ...p, no_limit_switches: s.no_limit_switches })); }).catch(() => undefined); void api.plotterCalibration().then(setWizard).catch(() => undefined); }, []);
  useEffect(() => { if (!connected) setPrepared(false); }, [connected]);
  useEffect(() => { if (preparedEditor.current && (preparedEditor.current !== editor || preparedContinuous.current !== continuous)) { preparedEditor.current = null; setPrepared(false); setPreparedKind(null); setBlConfirmed(false); void api.plotterSheetCancel().catch(() => undefined); } }, [editor, continuous]);
  useEffect(() => {
    if (!connected) return;
    const timer = window.setInterval(() => { void api.plotterSnapshot().then(setSnapshot).catch(() => undefined); void api.plotterSheetJob().then(setSheetJob).catch(() => undefined); }, 700);
    return () => window.clearInterval(timer);
  }, [connected]);
  const profileSave = async () => { await api.plotterProfile(profile); setSnapshot(await api.plotterSnapshot()); setProfileDirty(false); };
  const current = snapshot?.status;
  const controllerState = current?.state.toLowerCase() ?? '';
  const controllerIdle = controllerState === 'idle';
  const controllerReason = !connected ? 'Подключите плоттер.'
    : snapshot?.desynced ? 'Связь рассинхронизирована: переподключите плоттер и проверьте ноль.'
    : !snapshot?.report_mm_verified ? 'Не подтверждены миллиметры: прочитайте настройки $$ и проверьте $13.'
    : !controllerState ? 'Состояние контроллера ещё не получено. Нажмите «Обновить состояние».'
    : controllerState.startsWith('hold') ? 'Контроллер удерживается (Hold). В очереди могут оставаться движения; не продолжайте и не сбрасывайте его наугад.'
    : controllerState !== 'idle' ? `Контроллер сообщает ${current?.state}. Для калибровки требуется Idle.`
    : '';
  const outsideJogBounds = !!snapshot?.report_mm_verified && current?.mpos != null && current.mpos.slice(0, 2).some(v => v != null && (v < 1 || v > 299));
  const manualDisabled = true;
  const penDisabled = !connected || !!running || busy || !!snapshot?.desynced || !snapshot?.report_mm_verified || profileDirty || !snapshot?.pen_calibrated;
  const calibrationDisabled = !connected || !!running || busy || !!snapshot?.desynced || !snapshot?.report_mm_verified || (!!controllerState && !controllerIdle);
  const move = (x: number, y: number) => action(() => api.plotterJog({ x, y, feed }), true);
  return <div className="h-full overflow-y-auto"><div className="mx-auto max-w-[1100px] space-y-5 px-8 py-8">
    <div><h1 className="text-2xl font-semibold">Плоттер · GRBL</h1><p className="mt-1 text-xs text-secondary">Рабочие координаты в мм. Перед движением проверьте механические пределы и калибровку пера.</p></div>
    {error && <div role="alert" className="rounded-lg border border-warning/40 bg-warning/10 p-3 text-sm text-warning">{error}{error.includes('занят другим приложением') && <div className="mt-2 flex gap-2"><button className={button} disabled={busy} onClick={() => void connectPort()}>Повторить</button><button className={button} onClick={() => setError('')}>Отмена</button></div>}</div>}
    <div className="flex gap-2"><button className={button} onClick={() => setTab('control')}>Управление</button><button className={button} onClick={() => setTab('terminal')}>Сырой терминал</button></div>
    {tab === 'terminal' && <section className={card}><h2 className="font-semibold">Сырой терминал · ограниченный режим</h2><p className="mt-2 text-xs text-warning">Для сохранения мягких границ поддерживаются диагностические команды ?, $$, $I, $G, $#, $N. Произвольные команды и модальные изменения не отправляются.</p><div className="mt-3 flex flex-wrap gap-2">{['?', '$$', '$I'].map(v => <button className={button} key={v} onClick={() => setTerminal(v)}>{v}</button>)}</div><label className="mt-3 block text-xs">Команда<input className={input} value={terminal} onChange={e => setTerminal(e.target.value)} /></label><button className={`${button} mt-3`} disabled={!connected || busy || !!running || !terminal.trim()} onClick={() => { const line = terminal; if (!window.confirm(`Отправить ${line}?`)) return; void action(async () => { try { const response = await api.plotterTerminal(line); setHistory(h => [...h, `> ${line}`, ...response.lines]); } catch (e) { setHistory(h => [...h, `> ${line}`, e instanceof Error ? e.message : 'Ошибка']); throw e; } }); }}>Отправить</button><pre aria-label="История терминала" className="mt-3 max-h-80 overflow-auto whitespace-pre-wrap text-xs">{history.join('\n')}</pre></section>}
    {tab === 'control' && <div className="grid gap-5 lg:grid-cols-2">
      <section className={card}><h2 className="font-semibold">Подключение</h2>
        <div className="mt-3 grid grid-cols-2 gap-3 text-xs">
          <label>Транспорт<select className={input} value={transport} disabled={connected} onChange={e => setTransport(e.target.value as 'serial' | 'bluetooth')}><option value="serial">USB / COM / /dev/rfcomm</option><option value="bluetooth">Bluetooth RFCOMM · MAC</option></select></label>
          <label>{transport === 'serial' ? 'Порт' : 'MAC-адрес'}<input className={input} list="plotter-ports" value={port} disabled={connected} onChange={e => setPort(e.target.value)} placeholder={transport === 'serial' ? 'COM9 или /dev/rfcomm0' : 'AA:BB:CC:DD:EE:FF'} /><datalist id="plotter-ports">{ports.map(p => <option key={p.port} value={p.port}>{p.description}</option>)}</datalist></label>
          <label>Скорость<input className={input} type="number" value={baud} disabled={connected} onChange={e => setBaud(Number(e.target.value))}/></label>
          {transport === 'bluetooth' && <label>Канал RFCOMM<input className={input} type="number" min="1" max="30" value={channel} onChange={e => setChannel(Number(e.target.value))}/></label>}
        </div>
        <div className="mt-3 flex flex-wrap gap-2"><button className={button} onClick={refreshPorts}>Обновить порты</button><button className={button} disabled={connected || busy || !port} onClick={() => { if (!window.confirm('Убедись, что перо поднято. При открытии USB устройство может перезапуститься. Подключиться?')) return; void connectPort(); }}>Подключить</button><button className={button} disabled={!connected || busy} onClick={() => { if (running && !window.confirm('Остановить задание и отключить плоттер?')) return; void action(async () => { setSnapshot(await api.plotterDisconnect()); setSettings(null); }); }}>Отключить</button><button className={button} disabled={!connected || busy || !!snapshot?.desynced} onClick={() => void action(async () => { setSettings(await api.plotterSettings()); await refresh(); })}>Обновить состояние</button></div>
        <p className="mt-3 text-xs text-secondary">Открытие порта не отправляет команды. После подключения автоматически выполняется только чтение $$; настройки не меняются. Нажмите «Обновить состояние», чтобы запросить ответ контроллера. Если рабочие координаты неизвестны, установите ноль.</p>
      </section>
      <section className={card}><h2 className="font-semibold">Состояние</h2><p className="mt-3 text-sm">{connected ? 'COM/транспорт открыт' : 'Порт не открыт'} · {current ? 'получен ответ контроллера' : 'ответ состояния ещё не получен'}</p><p className="mt-2 text-sm">{connected ? current?.state ?? 'Подключено · состояние ещё не запрошено' : 'Не подключено'}</p>{connected && !snapshot?.report_mm_verified && <p className="mt-2 text-xs text-warning">Движение заблокировано: проверьте $13=0 в настройках.</p>}
        {connected && controllerReason && <p className="mt-2 text-xs text-warning">{controllerReason}</p>}
        {connected && outsideJogBounds && <p className="mt-2 text-xs text-warning">По последнему отчёту машинная позиция XY вне диапазона [1, 299] мм, принятого для jog. Движение мастера будет заблокировано: проверьте систему координат и фактическое положение; не устанавливайте ноль наугад.</p>}
        <p className="mt-2 text-xs">Перо: {snapshot?.pen_state === 'up' ? 'поднято' : snapshot?.pen_state === 'down' ? 'опущено' : 'неизвестно'} <span className="text-secondary">· по последней команде и Idle, без датчика положения</span></p>
        <p className="mt-2 text-xs">Рабочие {snapshot?.report_mm_verified ? '(мм)' : '(единицы не проверены)'} X {coord(current?.wpos?.[0])} · Y {coord(current?.wpos?.[1])} · Z {coord(current?.wpos?.[2])}</p>
        <p className="mt-2 text-xs text-secondary">Машинные {current?.mpos_derived ? '(расчёт WPos + WCO)' : ''} X {coord(current?.mpos?.[0])} · Y {coord(current?.mpos?.[1])} · Z {coord(current?.mpos?.[2])} {snapshot?.report_mm_verified ? 'мм' : '(единицы не проверены)'} · FS {coord(current?.feed)}, {coord(current?.spindle)} · Pn {current?.pins || '—'}</p>
        {current?.pins && /[XYZ]/.test(current.pins) && !snapshot?.no_limit_switches && snapshot?.settings?.['21'] === 1 && <p className="mt-2 text-xs text-warning">Активны входы концевиков ({current.pins}). Движение заблокировано: проверьте проводку и состояние датчиков.</p>}
        {snapshot?.desynced && <p className="mt-2 text-xs text-warning">После остановки или ошибки переподключите устройство и проверьте ноль.</p>}
        <details className="mt-3 text-xs"><summary>Лог обмена</summary><pre aria-label="Лог обмена с плоттером" className="mt-2 max-h-40 overflow-auto whitespace-pre-wrap">{(snapshot?.log ?? []).join('\n')}</pre></details>
        <button className={`${button} mt-3`} disabled={!connected} onClick={() => { setError('Запрос удержания отправляется; положение пера неизвестно.'); void api.plotterStop().then(s => {setSnapshot(s); setError(s.hold_confirmed ? 'Удержание подтверждено состоянием Hold. Положение пера неизвестно; автоматического подъёма нет.' : 'Удержание запрошено, но состояние Hold не подтверждено.');}).catch(e => setError(e instanceof Error ? e.message : 'Не удалось запросить удержание')); }}>Запросить остановку</button>
        {snapshot?.job.error && <p className="mt-2 text-xs text-warning">{snapshot.job.error}</p>}
      </section>
      <section className={card}><h2 className="font-semibold">Рабочая область и перо</h2><p className="mt-1 text-xs text-secondary">Границы и настройки этого сеанса не меняют контроллер; калибровка пера сохраняется для порта. После изменения примените профиль перед движением.</p>
        <div className="mt-3 grid grid-cols-2 gap-3 text-xs">
          {(['max_x','max_y','max_feed'] as const).map(k => <label key={k}>{k === 'max_x' ? 'Ширина, мм' : k === 'max_y' ? 'Высота, мм' : 'Макс. подача, мм/мин'}<input className={input} type="number" value={profile[k]} onChange={e => update({ [k]: Number(e.target.value) })} /></label>)}
          <label>Мин. Z<input className={input} type="number" disabled={snapshot?.pen_calibrated} value={snapshot?.pen_calibrated ? snapshot.pen_z_bounds.min : profile.z_min} onChange={e => update({ z_min: Number(e.target.value) })}/></label><label>Макс. Z<input className={input} type="number" disabled={snapshot?.pen_calibrated} value={snapshot?.pen_calibrated ? snapshot.pen_z_bounds.max : profile.z_max} onChange={e => update({ z_max: Number(e.target.value) })}/></label>
        </div>
        <label className="mt-3 block text-xs"><input type="checkbox" checked={profile.no_limit_switches} onChange={e => update({ no_limit_switches: e.target.checked })}/> Концевики не подключены</label><p className="mt-1 text-xs text-secondary">Pn:XY при выключенных hard limits может отражать плавающие входы, а не срабатывание. Проверьте схему подключения.</p>
        <label className="mt-3 block text-xs"><input type="checkbox" checked={profile.homing_enabled} onChange={e => update({ homing_enabled: e.target.checked })}/> Разрешить отдельную команду homing $H</label>
        <div className="mt-3 flex flex-wrap gap-2"><button className={button} disabled={busy || running} onClick={() => void action(profileSave)}>Применить профиль</button><button className={button} disabled={penDisabled} onClick={() => { if (window.confirm('Проверить подъём пера? Механизм придёт в движение.')) void action(async () => { await profileSave(); await api.plotterPen('up'); }, true); }}>Тест подъёма</button><button className={button} disabled={penDisabled} onClick={() => { if (window.confirm('Проверить опускание пера? Механизм придёт в движение.')) void action(async () => { await profileSave(); await api.plotterPen('down'); }, true); }}>Тест опускания</button></div>
      </section>
      <SheetPreview />
      <SheetWizard connected={connected} ready={connected && !!snapshot?.report_mm_verified && !snapshot?.desynced && !running && (!controllerState || controllerIdle)} reason={controllerReason} penCalibrated={!!snapshot?.pen_calibrated} onJogDone={refresh} onStateChange={setSheet} />
      <section className={card}><h2 className="font-semibold">Мастер калибровки пера</h2>{controllerReason && <p className="mt-2 text-xs text-warning">{controllerReason}</p>}<p className="mt-1 text-xs text-warning">Команды могут привести в движение неизвестный механизм. Проверяйте каждую только при безопасном положении; Z требует известной рабочей позиции.</p>
        {snapshot?.pen_calibrated && <p className="mt-2 text-xs">Сохранено: вверх {snapshot.pen_commands?.up}, вниз {snapshot.pen_commands?.down}</p>}
        {!wizard?.initial && <><p className="mt-3 text-sm">Перо сейчас поднято?</p><div className="mt-2 flex flex-wrap gap-2">{([['up','Да'],['down','Нет'],['unknown','Не знаю']] as const).map(([v,label]) => <button className={button} key={v} disabled={calibrationDisabled} onClick={() => void action(async () => { await profileSave(); setWizard(await api.plotterCalibrationStart(v)); setSnapshot(await api.plotterSnapshot()); setUpCommand(''); setDownCommand(''); })}>{label}</button>)}</div></>}
        {wizard?.initial && <><p className="mt-3 text-xs">Кандидат {Math.min(wizard.next_index + 1, wizard.candidates.length)} / {wizard.candidates.length}: <strong>{wizard.pending ?? wizard.candidates[wizard.next_index] ?? 'проверка завершена'}</strong></p>{wizard.pending ? <><p className="mt-2 text-sm">Что произошло?</p><div className="mt-2 flex gap-2">{([['up','Поднялось'],['down','Опустилось'],['no_move','Не двигалось']] as const).map(([v,label]) => <button className={button} key={v} disabled={calibrationDisabled} onClick={() => void action(async () => setWizard(await api.plotterCalibrationObserve(v)))}>{label}</button>)}</div></> : wizard.next_index < wizard.candidates.length && <div className="mt-2 flex gap-2"><button className={button} disabled={calibrationDisabled} onClick={() => { const command = wizard.candidates[wizard.next_index]; if (window.confirm(`Отправить ${command}? Механизм может двигаться.`)) void action(async () => setWizard(await api.plotterCalibrationTest(wizard.next_index))); }}>Проверить кандидат</button><button className={button} disabled={calibrationDisabled} onClick={() => void action(async () => setWizard(await api.plotterCalibrationSkip()))}>Пропустить</button></div>}
          <div className="mt-3 grid grid-cols-2 gap-2 text-xs"><label>Команда подъёма<select className={input} value={upCommand} onChange={e => setUpCommand(e.target.value)}><option value="">Выберите</option>{wizard.observations.filter(o => o.result === 'up').map(o => <option key={o.command}>{o.command}</option>)}</select></label><label>Команда опускания<select className={input} value={downCommand} onChange={e => setDownCommand(e.target.value)}><option value="">Выберите</option>{wizard.observations.filter(o => o.result === 'down').map(o => <option key={o.command}>{o.command}</option>)}</select></label></div><button className={`${button} mt-2`} disabled={!upCommand || !downCommand || !!wizard.pending || busy} onClick={() => void action(async () => { await api.plotterCalibrationFinish(upCommand, downCommand); setWizard(await api.plotterCalibration()); setSnapshot(await api.plotterSnapshot()); })}>Сохранить калибровку</button></>}
      </section>
      <section className={card}><h2 className="font-semibold">Ручное управление</h2><p className="mt-2 text-xs text-secondary">Кнопки XY и нуля здесь отключены: используйте стрелки и отметку BL в мастере калибровки листа. Перед перемещением нужно откалибровать перо.</p><div className="mt-3 grid grid-cols-2 gap-3 text-xs"><label>Шаг, мм<input className={input} type="number" min="0.01" max="100" value={step} onChange={e => setStep(Number(e.target.value))}/></label><label>Подача, мм/мин<input className={input} type="number" min="1" value={feed} onChange={e => setFeed(Number(e.target.value))}/></label></div>
        <div className="mt-3 flex flex-wrap gap-2"><button className={button} disabled={manualDisabled} onClick={() => move(0, -step)}>↑ Y−</button><button className={button} disabled={manualDisabled} onClick={() => move(-step, 0)}>← X−</button><button className={button} disabled={manualDisabled} onClick={() => move(step, 0)}>X+ →</button><button className={button} disabled={manualDisabled} onClick={() => move(0, step)}>Y+ ↓</button></div>
        <div className="mt-3 flex flex-wrap gap-2"><button className={button} disabled={penDisabled} onClick={() => void action(() => api.plotterPen('up'), true)}>Поднять перо</button><button className={button} disabled={penDisabled} onClick={() => void action(() => api.plotterPen('down'), true)}>Опустить перо</button><button className={button} disabled={manualDisabled} onClick={() => void action(() => api.plotterZero(), true)}>Установить ноль здесь</button><button className={button} disabled={manualDisabled} onClick={() => { if (window.confirm('Вернуться к рабочему нулю? Убедитесь, что перо поднято.')) void action(() => api.plotterReturn(), true); }}>Вернуться в ноль</button><button className={button} disabled={manualDisabled || !profile.homing_enabled} onClick={() => { if (window.confirm('Запустить homing $H? Механизм придёт в движение.')) void action(() => api.plotterHome(), true); }}>Homing $H</button></div>
      </section>
      <section className={card}><h2 className="font-semibold">Печать</h2>
        <p className="mt-2 text-xs text-warning">Работа с платой не проверена. Не оставляйте плоттер без присмотра.</p>
        {printReasons.length > 0 && <p className="mt-2 text-xs text-secondary">Необходимо: {printReasons.join('; ')}.</p>}
        {prepared && <label className="mt-3 block text-xs"><input type="checkbox" checked={blConfirmed} onChange={e => setBlConfirmed(e.target.checked)}/> Подтверждаю: перо подведено к левому нижнему углу BL</label>}
        <div className="mt-3 flex flex-wrap gap-2">
          <button className={button} disabled={!connected || !sheet?.saved || !snapshot?.pen_calibrated || !hasText || busy || running || prepared} onClick={() => void action(async () => { await api.plotterSheetPrepare(editor, continuous); if (useEditorStore.getState().history.present !== editor || useWritingModeStore.getState().continuous !== continuous) { await api.plotterSheetCancel(); throw new Error('Страница изменилась: подготовьте задание заново'); } preparedEditor.current = editor; preparedContinuous.current = continuous; setPrepared(true); setPreparedKind('editor'); setBlConfirmed(false); setSnapshot(await api.plotterSnapshot()); })}>Подготовить · поднять перо</button>
          <button className={button} disabled={!prepared || !blConfirmed || !connected || !sheet?.saved || !snapshot?.pen_calibrated || !!snapshot?.desynced || busy || running} onClick={() => { if (!window.confirm('Подведите перо к левому нижнему углу листа. Подтвердить BL и начать печать?')) return; void action(async () => { preparedEditor.current = null; setPrepared(false); setPreparedKind(null); setBlConfirmed(false); setSheetJob(await api.plotterSheetConfirm()); }); }}>Писать</button>
          <button className={button} disabled={!prepared || busy} onClick={() => void action(async () => { await api.plotterSheetCancel(); preparedEditor.current = null; setPrepared(false); setPreparedKind(null); setBlConfirmed(false); })}>Отменить подготовку</button>
          <button className={button} disabled={sheetJob?.state !== 'running' || busy} onClick={() => void action(async () => setSheetJob(await api.plotterSheetPause()))}>Пауза</button>
          <button className={button} disabled={sheetJob?.state !== 'paused' || busy} onClick={() => void action(async () => setSheetJob(await api.plotterSheetResume()))}>Продолжить</button>
          <button className={button} disabled={!running || !connected} onClick={() => void action(async () => { setSnapshot(await api.plotterStop()); setSheetJob(await api.plotterSheetJob()); })}>Остановить</button>
          {sheetJob?.state === 'stopped' && sheetJob.can_raise && <button className={button} onClick={() => { if (window.confirm('Действие проверено только на эмуляторе. Сбросить контроллер и поднять перо? Положение будет потеряно.')) void action(async () => { setSheetJob(await api.plotterSheetRaise()); setSnapshot(await api.plotterSnapshot()); }); }}>Поднять перо</button>}
        </div>
        <PdfPrint disabled={!!running || busy} canPrepare={connected && !!sheet?.saved && !!snapshot?.pen_calibrated && !snapshot?.desynced} onPrepared={() => {preparedEditor.current = null; setPreparedKind('pdf'); setPrepared(true); setBlConfirmed(false); void api.plotterSnapshot().then(setSnapshot);}} onInvalidated={() => {if (prepared) { preparedEditor.current = null; setPrepared(false); setPreparedKind(null); setBlConfirmed(false); void api.plotterSheetCancel().catch(() => undefined); }}} />
        {sheetJob && <p className="mt-3 text-xs">{sheetJob.state === 'paused' ? 'Пауза' : sheetJob.state} · Штрих {sheetJob.stroke} из {sheetJob.strokes} · Отправлено строк {sheetJob.sent} из {sheetJob.total}{sheetJob.error ? ` · ${sheetJob.error}` : ''}{sheetJob.state === 'stopped' && sheetJob.pen_at_stop === 'unknown' ? ' · Положение пера неизвестно; проверьте вручную.' : ''}{sheetJob.state === 'stopped' && sheetJob.pen_at_stop === 'down' && !sheetJob.can_raise ? ' · Стартовые блоки GRBL не подтверждены пустыми; поднимите перо вручную.' : ''}</p>}
      </section>
      <section className={card}><h2 className="font-semibold">Настройки GRBL</h2><p className="mt-2 text-xs">$13: {settings?.['13'] ?? snapshot?.settings?.['13'] ?? '—'} · $21: {settings?.['21'] ?? snapshot?.settings?.['21'] ?? '—'} · $22: {settings?.['22'] ?? snapshot?.settings?.['22'] ?? '—'}</p>{(settings?.['13'] ?? snapshot?.settings?.['13']) === 1 && <button className={`${button} mt-2`} disabled={!connected || !!running || busy || !!snapshot?.desynced} onClick={() => { if (window.confirm('Изменить $13 на 0 и использовать миллиметры?')) void action(async () => { await api.plotterWriteSetting(13, 0); setSettings(await api.plotterSettings()); setSnapshot(await api.plotterSnapshot()); }); }}>Переключить отчёт на мм ($13=0)</button>}<p className="mt-1 text-xs text-secondary">Авточтение после подключения; запись только по подтверждению. Не меняйте параметры без понимания действия.</p><div className="mt-3 flex flex-wrap gap-2"><button className={button} disabled={!connected || !!running || busy || !!snapshot?.desynced} onClick={() => void action(async () => setSettings(await api.plotterSettings()), true)}>Прочитать $$</button></div>{settings && <pre className="mt-3 max-h-32 overflow-auto text-xs">{Object.entries(settings).map(([k,v]) => `$${k}=${v}`).join('\n')}</pre>}<div className="mt-3 grid grid-cols-2 gap-2 text-xs"><label>Номер $<input className={input} type="number" value={settingNumber} onChange={e => setSettingNumber(Number(e.target.value))}/></label><label>Значение<input className={input} type="number" value={settingValue} onChange={e => setSettingValue(Number(e.target.value))}/></label></div><button className={`${button} mt-3`} disabled={!connected || !!running || busy || !!snapshot?.desynced} onClick={() => { if (window.confirm(`Изменить $${settingNumber} на ${settingValue}?`)) void action(() => api.plotterWriteSetting(settingNumber, settingValue), true); }}>Записать настройку</button></section>
    </div>}
  </div></div>;
}
