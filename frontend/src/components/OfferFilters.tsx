import { useEffect, useState } from "react";
import { legalModeLabels, offerTypeLabels } from "../format";
import { allowsMode, filterErrors, hasScheduleFilter, type Filters } from "../search";

interface Props {
  filters: Filters;
  onChange: (filters: Filters) => void;
  onApply: () => void;
  onReset: () => void;
}

export function OfferFilters({ filters, onChange, onApply, onReset }: Props) {
  const errors = filterErrors(filters);
  const hasSchedule = hasScheduleFilter(filters);
  const [scheduleOpen, setScheduleOpen] = useState(hasSchedule);
  useEffect(() => {
    if (hasSchedule) setScheduleOpen(true);
  }, [hasSchedule]);

  return (
    <form className="filters" aria-label="Offer filters" noValidate onSubmit={event => {
      event.preventDefault();
      if (!errors.dates && !errors.berths) onApply();
    }}>
      <div className="filter-row">
        <label>
          Offer type
          <select value={filters.type} onChange={event =>
            onChange({ ...filters, type: event.target.value as Filters["type"] })}>
            <option value="">All types</option>
            {Object.entries(offerTypeLabels).map(([type, label]) => (
              <option key={type} value={type} disabled={!allowsMode(type as Filters["type"], filters.mode)}>
                {label}
              </option>
            ))}
          </select>
        </label>
        <label>
          Legal mode
          <select value={filters.mode} onChange={event =>
            onChange({ ...filters, mode: event.target.value as Filters["mode"] })}>
            <option value="">All modes</option>
            {Object.entries(legalModeLabels).map(([mode, label]) => (
              <option key={mode} value={mode} disabled={!allowsMode(filters.type, mode as Filters["mode"]) ||
                !allowsMode(filters.skipper, mode as Filters["mode"])}>
                {label}
              </option>
            ))}
          </select>
        </label>
      </div>
      <label>
        Area
        <input value={filters.area} maxLength={100} placeholder="Port, region or country code"
          onChange={event => onChange({ ...filters, area: event.target.value })} />
      </label>
      <label>
        Skipper service
        <select value={filters.skipper} onChange={event =>
          onChange({ ...filters, skipper: event.target.value as Filters["skipper"] })}>
          <option value="">All skipper services</option>
          <option value="skippered_charter" disabled={filters.mode === "co_navigation"}>
            With professional skipper
          </option>
          <option value="bareboat" disabled={filters.mode === "co_navigation"}>Bareboat</option>
        </select>
      </label>
      <details className="schedule-filters" open={scheduleOpen}
        onToggle={event => setScheduleOpen(event.currentTarget.open)}>
        <summary>Scheduled dates and berths</summary>
        <fieldset aria-label="Scheduled voyage legs" aria-describedby="schedule-help">
          <p className="meta" id="schedule-help">
            Dates and berths match legs with a known schedule. Rental availability is unknown.
          </p>
          <div className="filter-row">
            <label>
              Start date
              <input type="date" value={filters.start} aria-invalid={Boolean(errors.dates)}
                aria-describedby={errors.dates ? "date-error" : undefined}
                onChange={event => onChange({ ...filters, start: event.target.value })} />
            </label>
            <label>
              End date
              <input type="date" value={filters.end} aria-invalid={Boolean(errors.dates)}
                aria-describedby={errors.dates ? "date-error" : undefined}
                onChange={event => onChange({ ...filters, end: event.target.value })} />
            </label>
          </div>
          {errors.dates && <p className="error" id="date-error" role="alert">{errors.dates}</p>}
          <label>
            Minimum available berths
            <input type="number" min="1" step="1" value={filters.berths}
              aria-invalid={Boolean(errors.berths)}
              aria-describedby={errors.berths ? "berths-error" : undefined}
              onChange={event => onChange({ ...filters, berths: event.target.value })} />
          </label>
          {errors.berths && <p className="error" id="berths-error" role="alert">{errors.berths}</p>}
        </fieldset>
      </details>
      <div className="actions">
        <button type="submit">Apply filters</button>
        <button type="button" className="secondary" onClick={onReset}>Clear filters</button>
      </div>
    </form>
  );
}
