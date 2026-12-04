import { useEffect, useRef, type ReactNode } from "react";
import type { CatalogStats, PortContext, ViewportPort } from "../api";
import { CatalogCounts } from "./CatalogCounts";

interface Props {
  selected: ViewportPort;
  context?: PortContext;
  stats?: CatalogStats;
  status: ReactNode;
  onClose: () => void;
}

export function PortContextCard({ selected, context, stats, status, onClose }: Props) {
  const heading = useRef<HTMLHeadingElement>(null);

  useEffect(() => {
    heading.current?.focus({ preventScroll: true });
  }, [selected.id]);

  return (
    <section className="port-context" aria-labelledby="port-context-title"
      onKeyDown={event => { if (event.key === "Escape") onClose(); }}>
      <div className="port-context-heading">
        <h2 id="port-context-title" ref={heading} tabIndex={-1}>Port context · {selected.name}</h2>
        <button className="secondary" type="button" onClick={onClose}>Close</button>
      </div>
      {status}
      {context && <>
        <h3>Marine protected areas</h3>
        {context.mpas.length ? <ul>
          {context.mpas.map(area => <li key={area.id}>{area.name}</li>)}
        </ul> : <p>No intersecting MPAs in the ingested catalogue.</p>}
        <h3>Exclusive economic zones</h3>
        {context.eezs.length ? <ul>
          {context.eezs.map(area => <li key={area.id}>
            <strong>{area.name}</strong>
            <div>Sovereignty · {area.sovereignty ?? "Unavailable"}</div>
            <div>Jurisdiction · {area.jurisdiction ?? "Unavailable"}</div>
          </li>)}
        </ul> : <p>No intersecting EEZs in the ingested catalogue.</p>}
      </>}
      {stats && <div className="catalogue"><CatalogCounts stats={stats} /></div>}
    </section>
  );
}
