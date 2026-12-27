import { useEffect, useRef } from "react";
import { calm } from "./motion";

const REST = 30;
/** A slim ring that trails the pointer and closes around buttons. The normal pointer stays. */
export function Cursor() {
  const ring = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const el = ring.current!;
    if (calm() || !matchMedia("(hover: hover) and (pointer: fine)").matches) return;
    const now = { x: 0, y: 0, w: REST, h: REST, r: REST / 2 };
    const pointer = { x: 0, y: 0 };
    let hold: Element | null = null, frame = 0, seen = false;

    const goal = () => {
      if (hold?.isConnected) {
        const box = hold.getBoundingClientRect();
        const round = Math.min(parseFloat(getComputedStyle(hold).borderTopLeftRadius) || 0, box.height / 2);
        return { x: box.x + box.width / 2, y: box.y + box.height / 2, w: box.width + 10, h: box.height + 10, r: round + 5 };
      }
      return { ...pointer, w: REST, h: REST, r: REST / 2 };
    };
    const draw = () => {
      const to = goal();
      let moving = false;
      for (const k of Object.keys(now) as (keyof typeof now)[]) {
        const gap = to[k] - now[k];
        now[k] = Math.abs(gap) < .1 ? to[k] : now[k] + gap * .2;
        moving ||= now[k] !== to[k];
      }
      el.style.width = `${now.w}px`;
      el.style.height = `${now.h}px`;
      el.style.borderRadius = `${now.r}px`;
      el.style.transform = `translate(${now.x - now.w / 2}px, ${now.y - now.h / 2}px)`;
      frame = moving ? requestAnimationFrame(draw) : 0;
    };
    const wake = () => { frame ||= requestAnimationFrame(draw); };
    const move = (e: PointerEvent) => {
      if (e.pointerType !== "mouse") return;
      pointer.x = e.clientX;
      pointer.y = e.clientY;
      if (!seen) { seen = true; Object.assign(now, pointer); }
      const target = e.target instanceof Element ? e.target : null;
      hold = target?.closest("[data-hold]:not(:disabled)") ?? null;
      el.dataset.state = target?.closest("input, select, textarea, pre") ? "off" : hold ? "hold" : "on";
      wake();
    };
    const leave = () => { el.dataset.state = "off"; };
    addEventListener("pointermove", move, { passive: true });
    addEventListener("scroll", wake, { passive: true });
    document.documentElement.addEventListener("pointerleave", leave);
    return () => {
      removeEventListener("pointermove", move);
      removeEventListener("scroll", wake);
      document.documentElement.removeEventListener("pointerleave", leave);
      cancelAnimationFrame(frame);
    };
  }, []);
  return <div ref={ring} className="cursor" data-state="off" aria-hidden="true" />;
}
