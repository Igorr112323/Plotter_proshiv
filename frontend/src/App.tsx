import { useEffect } from 'react';
import { TopToolbar } from './components/layout/TopToolbar';
import { SettingsModal } from './components/layout/SettingsModal';
import { ToastHost } from './components/ui/ToastHost';
import { ImportView } from './views/ImportView';
import { EditorView } from './views/EditorView';
import { HandwritingView } from './views/HandwritingView';
import { PlotterView } from './views/PlotterView';
import { useAppStore } from './store/useAppStore';
import { usePipelineStore } from './store/usePipelineStore';
import { useHotkeys } from './lib/useHotkeys';

export default function App() {
  const activeTab = useAppStore((s) => s.activeTab);
  const backendStatus = useAppStore((s) => s.backendStatus);
  const bootstrap = useAppStore((s) => s.bootstrap);
  const initPipeline = usePipelineStore((s) => s.init);
  useHotkeys();

  useEffect(() => {
    void bootstrap().finally(() => initPipeline());
  }, [bootstrap, initPipeline]);

  // Light retry when backend is still warming up (e.g. pywebview cold start).
  useEffect(() => {
    if (backendStatus !== 'offline') return;
    const timer = setInterval(() => {
      if (useAppStore.getState().backendStatus === 'offline') {
        void bootstrap().finally(() => initPipeline());
      }
    }, 5000);
    return () => clearInterval(timer);
  }, [backendStatus, bootstrap, initPipeline]);

  return (
    <div className="flex h-full w-full flex-col overflow-hidden bg-app text-primary">
      <TopToolbar />
      <div className="relative min-h-0 flex-1 overflow-hidden">
        {activeTab === 'import' && <ImportView />}
        {/* Keep canvas mounted once visited so pan/zoom state survives tab switches */}
        <div className={activeTab === 'editor' ? 'h-full' : 'hidden'}>
          <EditorView />
        </div>
        {activeTab === 'handwriting' && <HandwritingView />}
        {activeTab === 'plotter' && <PlotterView />}
      </div>
      <SettingsModal />
      <ToastHost />
    </div>
  );
}
