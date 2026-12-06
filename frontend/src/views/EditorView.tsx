import { LeftSidebar } from '../components/layout/LeftSidebar';
import { Inspector } from '../components/layout/Inspector';
import { ProofreadDrawer } from '../components/layout/ProofreadDrawer';
import { SheetCanvas } from '../components/canvas/SheetCanvas';
import { Modal } from '../components/ui/Modal';
import { useAppStore } from '../store/useAppStore';

function AnalysisOverlayModal() {
  const open = useAppStore((s) => s.overlayOpen);
  const setOpen = useAppStore((s) => s.setOverlayOpen);
  const analysis = useAppStore((s) => s.analysis);
  const activePage = useAppStore((s) => s.activePage);
  const overlayUrl = (analysis?.pages[activePage] ?? analysis?.pages[0])?.artifacts.overlay;

  return (
    <Modal
      open={open}
      onClose={() => setOpen(false)}
      title="Диагностический оверлей анализа"
      subtitle="Зелёный — печатные строки · синий — таблица и текст на линейках · фиолетовый — ячейки · оранжевый — метки · бирюзовый — центролинии"
      widthClass="max-w-[760px]"
    >
      {overlayUrl ? (
        <div className="flex justify-center rounded-[12px] bg-canvas p-3">
          <img
            src={overlayUrl}
            alt="Оверлей результатов анализа PDF"
            className="max-h-[64vh] w-auto rounded-[6px] bg-white shadow-sheet"
          />
        </div>
      ) : (
        <p className="py-6 text-center text-[13px] text-secondary">Сначала запустите анализ PDF.</p>
      )}
    </Modal>
  );
}

export function EditorView() {
  const leftSidebarOpen = useAppStore((s) => s.leftSidebarOpen);
  const inspectorOpen = useAppStore((s) => s.inspectorOpen);

  return (
    <div className="flex h-full min-h-0 w-full overflow-hidden">
      {leftSidebarOpen && <LeftSidebar />}
      <main className="relative min-w-0 flex-1">
        <SheetCanvas />
      </main>
      {inspectorOpen && <Inspector />}
      <ProofreadDrawer />
      <AnalysisOverlayModal />
    </div>
  );
}
