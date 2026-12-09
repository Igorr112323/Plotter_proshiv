import { useCallback, useEffect, useState } from 'react';
import { api } from '../lib/api';

type Snapshot = {
  connected: boolean;
  desynced: boolean;
  report_mm_verified: boolean;
  status: { state: string; mpos: Array<number | null> | null; wpos: Array<number | null> | null; feed: number | null; spindle: number | null; pins: string } | null;
  job: { state: string; total: number; acked: number; error: string | null };
};
type Port = { port: string; description: string };
type Profile = { min_x: number; min_y: number; max_x: number; max_y: number; max_feed: number; pen_mode: 'disabled' | 'servo' | 'z'; pen_up: number; pen_down: number; up_command: 'm3' | 'm5'; z_min: number; z_max: number; homing_enabled: boolean };
const INITIAL: Profile = { min_x: 0, min_y: 0, max_x: 210, max_y: 297, max_feed: 5000, pen_mode: 'disabled', pen_up: 0, pen_down: 0, up_command: 'm3', z_min: -10, z_max: 10, homing_enabled: false };
const button = 'rounded-lg border border-hairline bg-surface px-3 py-2 text-xs hover:bg-app disabled:opacity-40';
const input = 'w-full rounded-lg border border-hairline bg-surface px-2 py-1.5 text-xs';
const card = 'rounded-card border border-hairline bg-surface p-5 shadow-card';
const coord = (value: number | null | undefined) => value == null ? '—' : value.toFixed(2);

export function PlotterView() {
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
  const [gcode, setGcode] = useState('');
  const [settings, setSettings] = useState<Record<string, number> | null>(null);
  const [settingNumber, setSettingNumber] = useState(20);
  const [settingValue, setSettingValue] = useState(0);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const running = snapshot?.job.state === 'running' || snapshot?.job.state === 'paused';
  const connected = snapshot?.connected ?? false;
  const update = useCallback((p: Partial<Profile>) => { setProfile(v => ({ ...v, ...p })); setProfileDirty(true); }, []);
  const refresh = useCallback(async () => { setSnapshot(await api.plotterStatus()); }, []);
  const action = async (fn: () => Promise<unknown>, refreshAfter = false) => {
    setBusy(true); setError('');
    try { await fn(); if (refreshAfter) await refresh(); }
    catch (e) { setError(e instanceof Error ? e.message : 'Ошибка плоттера'); }
    finally { setBusy(false); }
  };
  const refreshPorts = () => action(async () => setPorts(await api.plotterPorts()));
  useEffect(() => { void api.plotterPorts().then(setPorts).catch(() => undefined); void api.plotterSnapshot().then(setSnapshot).catch(() => undefined); }, []);
  useEffect(() => {
    if (!running) return;
    const timer = window.setInterval(() => { void refresh().catch(e => setError(e instanceof Error ? e.message : 'Ошибка связи')); }, 700);
    return () => window.clearInterval(timer);
  }, [running, refresh]);
  const profileSave = async () => { await api.plotterProfile(profile); setProfileDirty(false); };
  const current = snapshot?.status;
  const manualDisabled = !connected || !!running || busy || !!snapshot?.desynced || !snapshot?.report_mm_verified || profileDirty;
  const calibrationDisabled = !connected || !!running || busy || !!snapshot?.desynced || !snapshot?.report_mm_verified;
  const move = (x: number, y: number) => action(() => api.plotterJog({ x, y, feed }), true);
  return <div className="h-full overflow-y-auto"><div className="mx-auto max-w-[1100px] space-y-5 px-8 py-8">
    <div><h1 className="text-2xl font-semibold">Плоттер · GRBL</h1><p className="mt-1 text-xs text-secondary">Рабочие координаты в мм. Перед движением проверьте механические пределы и калибровку пера.</p></div>
    {error && <div role="alert" className="rounded-lg border border-warning/40 bg-warning/10 p-3 text-sm text-warning">{error}</div>}
    <div className="grid gap-5 lg:grid-cols-2">
      <section className={card}><h2 className="font-semibold">Подключение</h2>
        <div className="mt-3 grid grid-cols-2 gap-3 text-xs">
          <label>Транспорт<select className={input} value={transport} disabled={connected} onChange={e => setTransport(e.target.value as 'serial' | 'bluetooth')}><option value="serial">USB / COM / /dev/rfcomm</option><option value="bluetooth">Bluetooth RFCOMM · MAC</option></select></label>
          <label>{transport === 'serial' ? 'Порт' : 'MAC-адрес'}<input className={input} list="plotter-ports" value={port} disabled={connected} onChange={e => setPort(e.target.value)} placeholder={transport === 'serial' ? 'COM9 или /dev/rfcomm0' : 'AA:BB:CC:DD:EE:FF'} /><datalist id="plotter-ports">{ports.map(p => <option key={p.port} value={p.port}>{p.description}</option>)}</datalist></label>
          <label>Скорость<input className={input} type="number" value={baud} disabled={connected} onChange={e => setBaud(Number(e.target.value))}/></label>
          {transport === 'bluetooth' && <label>Канал RFCOMM<input className={input} type="number" min="1" max="30" value={channel} onChange={e => setChannel(Number(e.target.value))}/></label>}
        </div>
        <div className="mt-3 flex flex-wrap gap-2"><button className={button} onClick={refreshPorts}>Обновить порты</button><button className={button} disabled={connected || busy || !port} onClick={() => { if (!window.confirm('Убедись, что перо поднято. При открытии USB устройство может перезапуститься. Подключиться?')) return; void action(async () => setSnapshot(await api.plotterConnect({ port, baud, transport, channel, pen_raised_confirmed: true }))); }}>Подключить</button><button className={button} disabled={!connected || busy} onClick={() => { if (running && !window.confirm('Остановить задание и отключить плоттер?')) return; void action(async () => setSnapshot(await api.plotterDisconnect())); }}>Отключить</button><button className={button} disabled={!connected || busy || !!snapshot?.desynced} onClick={() => void action(refresh)}>Обновить состояние</button></div>
        <p className="mt-3 text-xs text-secondary">Подключение не отправляет GRBL-команды. После подключения вручную прочитайте $$ и проверьте $13=0, затем запросите состояние. Если рабочие координаты неизвестны, установите ноль.</p>
      </section>
      <section className={card}><h2 className="font-semibold">Состояние</h2><p className="mt-3 text-sm">{connected ? current?.state ?? 'Подключено · состояние ещё не запрошено' : 'Не подключено'}</p>{connected && !snapshot?.report_mm_verified && <p className="mt-2 text-xs text-warning">Движение заблокировано: прочитайте $$ и проверьте $13=0.</p>}
        <p className="mt-2 text-xs">Рабочие {snapshot?.report_mm_verified ? '(мм)' : '(единицы не проверены)'} X {coord(current?.wpos?.[0])} · Y {coord(current?.wpos?.[1])} · Z {coord(current?.wpos?.[2])}</p>
        <p className="mt-2 text-xs text-secondary">Машинные X {coord(current?.mpos?.[0])} · Y {coord(current?.mpos?.[1])} · Z {coord(current?.mpos?.[2])} {snapshot?.report_mm_verified ? 'мм' : '(единицы не проверены)'} · FS {coord(current?.feed)}, {coord(current?.spindle)} · Pn {current?.pins || '—'}</p>
        {current?.pins && /[XYZ]/.test(current.pins) && <p className="mt-2 text-xs text-warning">Активны входы концевиков ({current.pins}). Движение заблокировано: проверьте проводку и состояние датчиков.</p>}
        {snapshot?.desynced && <p className="mt-2 text-xs text-warning">После остановки или ошибки переподключите устройство и проверьте ноль.</p>}
        {snapshot?.job.error && <p className="mt-2 text-xs text-warning">{snapshot.job.error}</p>}
      </section>
      <section className={card}><h2 className="font-semibold">Рабочая область и перо</h2><p className="mt-1 text-xs text-secondary">Профиль действует только до закрытия приложения и не меняет настройки контроллера. После изменения примените профиль перед движением.</p>
        <div className="mt-3 grid grid-cols-2 gap-3 text-xs">
          {(['max_x','max_y','max_feed'] as const).map(k => <label key={k}>{k === 'max_x' ? 'Ширина, мм' : k === 'max_y' ? 'Высота, мм' : 'Макс. подача, мм/мин'}<input className={input} type="number" value={profile[k]} onChange={e => update({ [k]: Number(e.target.value) })} /></label>)}
          <label>Механизм<select className={input} value={profile.pen_mode} onChange={e => update({ pen_mode: e.target.value as Profile['pen_mode'] })}><option value="disabled">Не настроен</option><option value="servo">Серво M3 / M5</option><option value="z">Ось Z</option></select></label>
          <label>Поднято · S или Z<input className={input} type="number" step="0.1" value={profile.pen_up} onChange={e => update({ pen_up: Number(e.target.value) })}/></label><label>Опущено · S или Z<input className={input} type="number" step="0.1" value={profile.pen_down} onChange={e => update({ pen_down: Number(e.target.value) })}/></label>
          {profile.pen_mode === 'servo' && <label>Подъём<select className={input} value={profile.up_command} onChange={e => update({ up_command: e.target.value as 'm3' | 'm5' })}><option value="m3">M3 S вверх</option><option value="m5">M5</option></select></label>}
          {profile.pen_mode === 'z' && <><label>Мин. Z<input className={input} type="number" value={profile.z_min} onChange={e => update({ z_min: Number(e.target.value) })}/></label><label>Макс. Z<input className={input} type="number" value={profile.z_max} onChange={e => update({ z_max: Number(e.target.value) })}/></label></>}
        </div>
        <label className="mt-3 block text-xs"><input type="checkbox" checked={profile.homing_enabled} onChange={e => update({ homing_enabled: e.target.checked })}/> Разрешить отдельную команду homing $H</label>
        <div className="mt-3 flex flex-wrap gap-2"><button className={button} disabled={busy || running} onClick={() => void action(profileSave)}>Применить профиль</button><button className={button} disabled={calibrationDisabled} onClick={() => { if (window.confirm('Проверить подъём пера? Механизм придёт в движение.')) void action(async () => { await profileSave(); await api.plotterPen('up'); }, true); }}>Тест подъёма</button><button className={button} disabled={calibrationDisabled} onClick={() => { if (window.confirm('Проверить опускание пера? Механизм придёт в движение.')) void action(async () => { await profileSave(); await api.plotterPen('down'); }, true); }}>Тест опускания</button></div>
      </section>
      <section className={card}><h2 className="font-semibold">Ручное управление</h2><div className="mt-3 grid grid-cols-2 gap-3 text-xs"><label>Шаг, мм<input className={input} type="number" min="0.01" max="100" value={step} onChange={e => setStep(Number(e.target.value))}/></label><label>Подача, мм/мин<input className={input} type="number" min="1" value={feed} onChange={e => setFeed(Number(e.target.value))}/></label></div>
        <div className="mt-3 flex flex-wrap gap-2"><button className={button} disabled={manualDisabled} onClick={() => move(0, -step)}>↑ Y−</button><button className={button} disabled={manualDisabled} onClick={() => move(-step, 0)}>← X−</button><button className={button} disabled={manualDisabled} onClick={() => move(step, 0)}>X+ →</button><button className={button} disabled={manualDisabled} onClick={() => move(0, step)}>Y+ ↓</button></div>
        <div className="mt-3 flex flex-wrap gap-2"><button className={button} disabled={manualDisabled} onClick={() => void action(() => api.plotterPen('up'), true)}>Поднять перо</button><button className={button} disabled={manualDisabled} onClick={() => void action(() => api.plotterPen('down'), true)}>Опустить перо</button><button className={button} disabled={manualDisabled} onClick={() => void action(() => api.plotterZero(), true)}>Установить ноль здесь</button><button className={button} disabled={manualDisabled} onClick={() => { if (window.confirm('Вернуться к рабочему нулю? Убедитесь, что перо поднято.')) void action(() => api.plotterReturn(), true); }}>Вернуться в ноль</button><button className={button} disabled={manualDisabled || !profile.homing_enabled} onClick={() => { if (window.confirm('Запустить homing $H? Механизм придёт в движение.')) void action(() => api.plotterHome(), true); }}>Homing $H</button></div>
      </section>
      <section className={card}><h2 className="font-semibold">Задание G-code</h2><p className="mt-1 text-xs text-secondary">Только G21, G90, G0/G1 XY и настроенные команды пера; F обязателен для каждого G1. Дуги, относительные координаты и настройки запрещены. Перед возвратом в ноль драйвер поднимает перо.</p>
        <textarea aria-label="G-code" className={`${input} mt-3 font-mono`} rows={8} value={gcode} onChange={e => setGcode(e.target.value)} placeholder={'G0 X10 Y10\nM3 S40\nG1 X30 Y30 F500\nM3 S10'}/>
        <div className="mt-3 flex flex-wrap gap-2"><button className={button} disabled={manualDisabled || !gcode.trim()} onClick={() => { if (window.confirm('Запустить задание? Проверьте область, ноль и поднятие пера.')) void action(async () => { await profileSave(); setSnapshot(await api.plotterRun(gcode.split(/\r?\n/))); }); }}>Запустить</button><button className={button} disabled={!running || snapshot?.job.state === 'paused'} onClick={() => void action(async () => setSnapshot(await api.plotterPause()))}>Пауза</button><button className={button} disabled={snapshot?.job.state !== 'paused'} onClick={() => void action(async () => setSnapshot(await api.plotterResume()))}>Продолжить</button><button className={button} disabled={!connected} onClick={() => void action(async () => setSnapshot(await api.plotterStop()))}>Стоп · сброс</button></div>
        <p className="mt-3 text-xs">{snapshot?.job.state ?? 'idle'} · принято {snapshot?.job.acked ?? 0} / {snapshot?.job.total ?? 0} строк (подтверждение буфера, не завершения движения)</p><progress className="mt-1 w-full" max={Math.max(1, snapshot?.job.total ?? 0)} value={snapshot?.job.acked ?? 0}/>
      </section>
      <section className={card}><h2 className="font-semibold">Настройки GRBL</h2><p className="mt-1 text-xs text-secondary">Чтение и запись только по кнопке. Не меняйте параметры без понимания действия.</p><div className="mt-3 flex flex-wrap gap-2"><button className={button} disabled={!connected || !!running || busy || !!snapshot?.desynced} onClick={() => void action(async () => setSettings(await api.plotterSettings()), true)}>Прочитать $$</button></div>{settings && <pre className="mt-3 max-h-32 overflow-auto text-xs">{Object.entries(settings).map(([k,v]) => `$${k}=${v}`).join('\n')}</pre>}<div className="mt-3 grid grid-cols-2 gap-2 text-xs"><label>Номер $<input className={input} type="number" value={settingNumber} onChange={e => setSettingNumber(Number(e.target.value))}/></label><label>Значение<input className={input} type="number" value={settingValue} onChange={e => setSettingValue(Number(e.target.value))}/></label></div><button className={`${button} mt-3`} disabled={!connected || !!running || busy || !!snapshot?.desynced} onClick={() => { if (window.confirm(`Изменить $${settingNumber} на ${settingValue}?`)) void action(() => api.plotterWriteSetting(settingNumber, settingValue), true); }}>Записать настройку</button></section>
    </div>
  </div></div>;
}
