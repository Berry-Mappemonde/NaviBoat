import type { CatalogStats } from "../api";
import { useI18n } from "../i18n/core";

export function CatalogCounts({ stats }: { stats: CatalogStats }) {
  const { t, count } = useI18n();
  const counts = ({ marinas, mpas, eezs }: CatalogStats["reference_catalog"]) =>
    t("catalogue.counts", { marinas: count(marinas), mpas: count(mpas), eezs: count(eezs) });

  return (
    <dl>
      <dt>{t("catalogue.reference")}</dt>
      <dd>{counts(stats.reference_catalog)}</dd>
      <dt>{t("catalogue.ingested")}</dt>
      <dd>{counts(stats.ingested_counts)}</dd>
    </dl>
  );
}
