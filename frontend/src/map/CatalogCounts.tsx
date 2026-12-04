import type { CatalogStats } from "../api";
import { formatCount } from "../format";

export function CatalogCounts({ stats }: { stats: CatalogStats }) {
  const counts = ({ marinas, mpas, eezs }: CatalogStats["reference_catalog"]) =>
    `${formatCount(marinas)} marinas · ${formatCount(mpas)} MPAs · ${formatCount(eezs)} EEZs`;

  return (
    <dl>
      <dt>Blue Intelligence reference catalogue</dt>
      <dd>{counts(stats.reference_catalog)}</dd>
      <dt>Ingested in NaviBoat</dt>
      <dd>{counts(stats.ingested_counts)}</dd>
    </dl>
  );
}
