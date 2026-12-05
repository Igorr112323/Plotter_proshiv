import { LeftSidebar } from '../components/layout/LeftSidebar';
import { Inspector } from '../components/layout/Inspector';
import { SheetCanvas } from '../components/canvas/SheetCanvas';
import { useAppStore } from '../store/useAppStore';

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
    </div>
  );
}
