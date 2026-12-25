import { type CSSProperties, type PointerEvent, type ReactNode, useRef, useState } from "react";

type Props = {
  open: boolean;
  onOpen: (open: boolean) => void;
  /** On a phone the drawer is a sheet at the bottom that you can also swipe. */
  sheet: boolean;
  /** What matters most right now. Stays visible when the drawer is closed. */
  headline: ReactNode;
  /** A button next to the headline, only when closed. */
  action: ReactNode;
  children: ReactNode;
};

const SWIPE = 30; // pixels; less than this is a tap

export function Drawer({ open, onOpen, sheet, headline, action, children }: Props) {
  const [drag, setDrag] = useState<number | null>(null); // how far the finger has moved the sheet
  const from = useRef(0);
  const swiped = useRef(false);

  const swipe = {
    onPointerDown(e: PointerEvent) {
      from.current = e.clientY;
      swiped.current = false;
      e.currentTarget.setPointerCapture(e.pointerId);
      setDrag(0);
    },
    onPointerMove: (e: PointerEvent) => drag !== null && setDrag(e.clientY - from.current),
    onPointerUp() {
      if (Math.abs(drag ?? 0) > SWIPE) {
        swiped.current = true; // so the click that follows does not undo it
        onOpen(drag! < 0);
      }
      setDrag(null);
    },
    onPointerCancel: () => setDrag(null),
  };

  return (
    <>
      {sheet && open && <div className="scrim" onClick={() => onOpen(false)} />}
      <aside
        className="drawer"
        data-open={open}
        data-dragging={drag !== null}
        style={{ "--drag": `${drag ?? 0}px` } as CSSProperties}
        onKeyDown={(e) => e.key === "Escape" && onOpen(false)}
      >
        <div className="bar">
          <button
            type="button"
            className="toggle"
            aria-expanded={open}
            aria-controls="drawer-body"
            onClick={() => (swiped.current ? (swiped.current = false) : onOpen(!open))}
            {...(sheet && swipe)}
          >
            <span className="headline">{headline}</span>
            <svg viewBox="0 0 20 20" width="20" height="20" aria-hidden="true">
              <path d="M5 12.5 10 7.5l5 5" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
            </svg>
          </button>
          {!open && action}
        </div>
        <div id="drawer-body" className="body" inert={!open}>
          {children}
        </div>
      </aside>
    </>
  );
}
