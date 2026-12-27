import type { ReactNode } from "react";
import { Cursor } from "./Cursor";
import "./site.css";

const LINKS = { "/#guide": "Guide", "/practice": "Play the customer", "/break": "Try to break it", "/ops": "Staff dashboard" };

/** The frame around the public pages. */
export function Page({ children, top }: { children: ReactNode; top?: ReactNode }) {
  return (
    <div className={top ? "site home" : "site"}>
      <Cursor />
      <div className="band">
        <header>
          <a className="name" href="/"><Mark />Dellivery <span>NDR Rescue</span></a>
          <nav aria-label="Main">{Object.entries(LINKS).map(([href, label]) => (
            <a key={href} href={href} aria-current={location.pathname === href ? "page" : undefined}>{label}</a>))}</nav>
        </header>
        {top}
      </div>
      <main>{children}</main>
      <footer><p>A demo. All parcels are practice ones, and no real customer is contacted.</p></footer>
    </div>
  );
}

/** A route that misses its stop and turns back to it. */
export const Mark = () => (
  <svg viewBox="0 0 32 32" width="30" height="30" aria-hidden="true" fill="none" strokeWidth="3.4" strokeLinecap="round">
    <path d="M4 22h15a7 7 0 1 0-7-7" stroke="currentColor" />
    <circle cx="12" cy="8.5" r="3.4" fill="var(--sun)" />
  </svg>
);
