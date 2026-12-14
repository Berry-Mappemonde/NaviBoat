import { useEffect, useRef, type ReactNode } from "react";
import type { CatalogStats, PortContext, ViewportPort } from "../api";
import { useI18n } from "../i18n/core";
import { CatalogCounts } from "./CatalogCounts";

interface Props {
  selected: ViewportPort;
  context?: PortContext;
  stats?: CatalogStats;
  status: ReactNode;
  onClose: () => void;
}

export function PortContextCard({ selected, context, stats, status, onClose }: Props) {
  const { t, count } = useI18n();
  const heading = useRef<HTMLHeadingElement>(null);

  useEffect(() => {
    heading.current?.focus({ preventScroll: true });
  }, [selected.id]);

  return (
    <section className="port-context" aria-labelledby="port-context-title"
      onKeyDown={event => { if (event.key === "Escape") onClose(); }}>
      <div className="port-context-heading">
        <h2 id="port-context-title" ref={heading} tabIndex={-1}>{t("port.title", { name: selected.name })}</h2>
        <button className="secondary" type="button" onClick={onClose}>{t("common.close")}</button>
      </div>
      {status}
      {context && <>
        <h3>{t("port.mpas")}</h3>
        {context.mpas.length ? <ul>
          {context.mpas.map(area => <li key={area.id}>
            <strong>{area.name}</strong>
            {area.source && <div>{t(area.source === "unesco" ? "map.credit.unesco" : "map.credit.protectedseas")}</div>}
            {area.contour_withheld && <div>{t("port.contourWithheld")}</div>}
          </li>)}
        </ul> : <p>{t("port.noMpas")}</p>}
        {context.mpa_catalog && <p>{t("port.mpaCatalog", {
          protectedseas: count(context.mpa_catalog.protectedseas),
          without: count(context.mpa_catalog.protectedseas_without_contour),
          unesco: count(context.mpa_catalog.unesco),
        })}</p>}
        <h3>{t("port.eezs")}</h3>
        {context.eezs.length ? <ul>
          {context.eezs.map(area => <li key={area.id}>
            <strong>{area.name}</strong>
            <div>{t("port.sovereignty", { value: area.sovereignty ?? t("port.unavailable") })}</div>
            <div>{t("port.jurisdiction", { value: area.jurisdiction ?? t("port.unavailable") })}</div>
          </li>)}
        </ul> : <p>{t("port.noEezs")}</p>}
      </>}
      {stats && <div className="catalogue"><CatalogCounts stats={stats} /></div>}
    </section>
  );
}
