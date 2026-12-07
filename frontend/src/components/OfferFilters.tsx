import { useEffect, useState } from "react";
import { useI18n, type MessageKey } from "../i18n/core";
import { allowsMode, filterErrors, hasScheduleFilter, type Filters } from "../search";

interface Props {
  filters: Filters;
  onChange: (filters: Filters) => void;
  onApply: () => void;
  onReset: () => void;
}

const offerTypes = ["bareboat", "skippered_charter", "cabin", "voyage_leg"] as const;
const legalModes = ["co_navigation", "commercial_charter"] as const;
// search.ts validates in English; map each message to its dictionary key.
const errorKeys: Record<string, MessageKey> = {
  "Enter valid calendar dates.": "filters.error.dates",
  "Start date must be on or before end date.": "filters.error.order",
  "Enter a positive whole number of berths.": "filters.error.berths",
};

export function OfferFilters({ filters, onChange, onApply, onReset }: Props) {
  const { t } = useI18n();
  const errors = filterErrors(filters);
  const message = (error: string) => errorKeys[error] ? t(errorKeys[error]) : error;
  const hasSchedule = hasScheduleFilter(filters);
  const [scheduleOpen, setScheduleOpen] = useState(hasSchedule);
  useEffect(() => {
    if (hasSchedule) setScheduleOpen(true);
  }, [hasSchedule]);

  return (
    <form className="filters" aria-label={t("filters.label")} noValidate data-testid="offer-filters" onSubmit={event => {
      event.preventDefault();
      if (!errors.dates && !errors.berths) onApply();
    }}>
      <div className="filter-row">
        <label>
          {t("filters.type")}
          <select value={filters.type} data-testid="filter-type" onChange={event =>
            onChange({ ...filters, type: event.target.value as Filters["type"] })}>
            <option value="">{t("filters.allTypes")}</option>
            {offerTypes.map(type => (
              <option key={type} value={type} disabled={!allowsMode(type, filters.mode)}>
                {t(`offerType.${type}`)}
              </option>
            ))}
          </select>
        </label>
        <label>
          {t("filters.mode")}
          <select value={filters.mode} data-testid="filter-mode" onChange={event =>
            onChange({ ...filters, mode: event.target.value as Filters["mode"] })}>
            <option value="">{t("filters.allModes")}</option>
            {legalModes.map(mode => (
              <option key={mode} value={mode} disabled={!allowsMode(filters.type, mode) ||
                !allowsMode(filters.skipper, mode)}>
                {t(`legalMode.${mode}`)}
              </option>
            ))}
          </select>
        </label>
      </div>
      <label>
        {t("filters.area")}
        <input value={filters.area} maxLength={100} placeholder={t("filters.areaPlaceholder")} data-testid="filter-area"
          onChange={event => onChange({ ...filters, area: event.target.value })} />
      </label>
      <label>
        {t("filters.skipper")}
        <select value={filters.skipper} data-testid="filter-skipper" onChange={event =>
          onChange({ ...filters, skipper: event.target.value as Filters["skipper"] })}>
          <option value="">{t("filters.allSkipper")}</option>
          <option value="skippered_charter" disabled={filters.mode === "co_navigation"}>
            {t("filters.withSkipper")}
          </option>
          <option value="bareboat" disabled={filters.mode === "co_navigation"}>{t("filters.bareboat")}</option>
        </select>
      </label>
      <details className="schedule-filters" open={scheduleOpen}
        onToggle={event => setScheduleOpen(event.currentTarget.open)}>
        <summary>{t("filters.schedule")}</summary>
        <fieldset aria-label={t("filters.scheduleLegs")} aria-describedby="schedule-help">
          <p className="meta" id="schedule-help">{t("filters.scheduleHelp")}</p>
          <div className="filter-row">
            <label>
              {t("filters.start")}
              <input type="date" value={filters.start} aria-invalid={Boolean(errors.dates)}
                aria-describedby={errors.dates ? "date-error" : undefined}
                onChange={event => onChange({ ...filters, start: event.target.value })} />
            </label>
            <label>
              {t("filters.end")}
              <input type="date" value={filters.end} aria-invalid={Boolean(errors.dates)}
                aria-describedby={errors.dates ? "date-error" : undefined}
                onChange={event => onChange({ ...filters, end: event.target.value })} />
            </label>
          </div>
          {errors.dates && <p className="error" id="date-error" role="alert">{message(errors.dates)}</p>}
          <label>
            {t("filters.berths")}
            <input type="number" min="1" step="1" value={filters.berths}
              aria-invalid={Boolean(errors.berths)}
              aria-describedby={errors.berths ? "berths-error" : undefined}
              onChange={event => onChange({ ...filters, berths: event.target.value })} />
          </label>
          {errors.berths && <p className="error" id="berths-error" role="alert">{message(errors.berths)}</p>}
        </fieldset>
      </details>
      <div className="actions">
        <button type="submit" data-testid="filters-apply">{t("filters.apply")}</button>
        <button type="button" className="secondary" data-testid="filters-clear" onClick={onReset}>{t("filters.clear")}</button>
      </div>
    </form>
  );
}
