import { useCallback, useEffect, useState, type FormEvent } from "react";
import {
  ApiError,
  captureGearDonation,
  createGearDonation,
  fetchExpeditionGear,
  type ExpeditionGearItem,
  type ExpeditionGearList,
} from "../api";
import { useI18n, type I18n } from "../i18n/core";
import { openExternal } from "../openExternal";

const zeroDecimal = new Set(["JPY", "HUF", "TWD"]);

function sandboxApproveUrl(value: string) {
  try {
    const url = new URL(value);
    return url.protocol === "https:" &&
      (url.hostname === "www.sandbox.paypal.com" || url.hostname === "sandbox.paypal.com");
  } catch {
    return false;
  }
}

function donationMessage(reason: unknown, t: I18n["t"]) {
  if (reason instanceof ApiError) {
    if (reason.detail === "invalid_amount") return t("gear.donation.invalid");
    if (reason.detail === "amount_above_remaining") return t("gear.donation.above");
    if (reason.detail === "item_already_funded") return t("gear.donation.funded");
  }
  return t("gear.donation.unavailable");
}

function GearPrice({ minor, currency }: { minor: number | null; currency: string | null }) {
  const { locale, money, t } = useI18n();
  if (minor == null || minor <= 0 || !currency || !/^[A-Z]{3}$/.test(currency)) {
    return <p className="meta" data-testid="gear-price-unavailable">{t("gear.priceUnavailable")}</p>;
  }
  const shown = zeroDecimal.has(currency)
    ? new Intl.NumberFormat(locale === "fr" ? "fr-FR" : "en-IE", {
      style: "currency", currency, maximumFractionDigits: 0,
    }).format(minor)
    : money(minor, currency);
  return <p className="gear-price" data-testid="gear-price">{shown}</p>;
}

function GearCard({
  item,
  index,
  mode,
  paypalSandbox,
  onDonate,
  busy,
}: {
  item: ExpeditionGearItem;
  index: number;
  mode: "affiliate" | "donation";
  paypalSandbox: boolean;
  onDonate: (item: ExpeditionGearItem, amount: string) => Promise<void>;
  busy: boolean;
}) {
  const { t } = useI18n();
  const priced = item.price_amount_minor != null && Boolean(item.price_currency);
  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const amount = new FormData(event.currentTarget).get("amount");
    if (typeof amount === "string" && amount.trim()) void onDonate(item, amount.trim());
  };
  return (
    <article className="gear-card" data-testid={`gear-card-${mode}-${index}`}>
      <h3>{item.title ?? item.query}</h3>
      {item.merchant && <p className="meta">{t("gear.merchant")} · {item.merchant}</p>}
      <GearPrice minor={item.price_amount_minor} currency={item.price_currency} />
      {mode === "affiliate" && (item.affiliate.url ? (
        <a className="affiliate-badge" data-testid={`gear-affiliate-link-${index}`}
          href={item.affiliate.url} rel="sponsored noopener noreferrer" target="_blank">
          {t("gear.affiliate.badge")}
        </a>
      ) : <p className="meta" data-testid={`gear-affiliate-missing-${index}`}>{t("gear.affiliate.unavailable")}</p>)}
      {mode === "donation" && item.donation.funded_pct != null && (
        <p className="meta" data-testid={`gear-progress-${index}`}>
          {t("gear.progress", { pct: item.donation.funded_pct })}
        </p>
      )}
      {mode === "donation" && (item.donation.buy_url ? (
        <a className="affiliate-badge" data-testid={`gear-donation-link-${index}`} href={item.donation.buy_url}
          rel="sponsored noopener noreferrer" target="_blank">
          {t("gear.affiliate.badge")}
        </a>
      ) : (
        <p className="meta" data-testid={`gear-buy-hidden-${index}`}>{t("gear.donation.hidden")}</p>
      ))}
      {mode === "donation" && priced && paypalSandbox && !item.donation.fully_funded && item.id && (
        <form className="gear-donate" onSubmit={submit} data-testid={`gear-donate-${index}`}>
          <label>
            {t("gear.donation.amount")}
            <input name="amount" inputMode="decimal" required autoComplete="off" />
          </label>
          <button type="submit" disabled={busy}>{t("gear.donation.submit")}</button>
        </form>
      )}
    </article>
  );
}

export function ExpeditionGear() {
  const { t, error: describe } = useI18n();
  const [data, setData] = useState<ExpeditionGearList | null>(null);
  const [loadError, setLoadError] = useState<unknown>(null);
  const [loading, setLoading] = useState(true);
  const [notice, setNotice] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);

  const load = useCallback(async (signal?: AbortSignal) => {
    setLoading(true);
    setLoadError(null);
    try {
      const next = await fetchExpeditionGear(signal);
      if (!signal?.aborted) setData(next);
    } catch (reason) {
      if (!signal?.aborted) setLoadError(reason);
    } finally {
      if (!signal?.aborted) setLoading(false);
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    let cancelled = false;
    const params = new URLSearchParams(window.location.search);
    const gear = params.get("gear");
    const orderId = params.get("token");
    if (gear === "cancel") setNotice(t("gear.donation.cancel"));
    const task = gear === "return" && orderId && /^[A-Za-z0-9]{8,40}$/.test(orderId)
      ? captureGearDonation(orderId).then(next => {
        if (!cancelled) setData(next);
      }).catch(reason => {
        if (!cancelled) setLoadError(reason);
      })
      : load(controller.signal);
    void Promise.resolve(task).finally(() => {
      if (!cancelled) setLoading(false);
    });
    return () => {
      cancelled = true;
      controller.abort();
    };
  }, [load, t]);

  const donate = async (item: ExpeditionGearItem, amount: string) => {
    if (!item.id) return;
    setBusyId(item.id);
    setActionError(null);
    try {
      const created = await createGearDonation(item.id, amount);
      if (!sandboxApproveUrl(created.approve_url)) {
        setActionError(t("gear.donation.unavailable"));
        return;
      }
      openExternal(created.approve_url);
    } catch (reason) {
      setActionError(donationMessage(reason, t));
    } finally {
      setBusyId(null);
    }
  };

  return (
    <div className="gear-layout" data-testid="expedition-gear">
      <header className="gear-intro">
        <h2>{t("gear.region")}</h2>
        <p>{t("gear.intro")}</p>
      </header>
      {notice && <p className="gear-banner" role="status">{notice}</p>}
      {actionError && <p className="error" role="alert" data-testid="gear-action-error">{actionError}</p>}
      {loading && !data && <p role="status">{t("gear.loading")}</p>}
      {loadError != null && !data && (
        <div className="resource-error" role="alert">
          <p>{describe(loadError)}</p>
          <button className="secondary" type="button" onClick={() => void load()}>{t("gear.retry")}</button>
        </div>
      )}
      {data && (
        <>
          {data.degraded_code === "channel3_key_missing" && (
            <p className="gear-banner" role="status" data-testid="gear-key-missing">{t("gear.affiliate.inactive")}</p>
          )}
          {data.degraded_code === "channel3_no_price" && (
            <p className="gear-banner" role="status" data-testid="gear-no-price">{t("gear.degraded.noPrice")}</p>
          )}
          <div className="gear-columns">
            <section className="gear-panel" data-testid="gear-affiliate" aria-labelledby="gear-affiliate-heading">
              <h2 id="gear-affiliate-heading">
                {t("gear.affiliate.heading")} · <span data-testid="gear-affiliate-badge">{t("gear.affiliate.badge")}</span>
              </h2>
              <p>{t("gear.affiliate.disclosure")}</p>
              {data.items.map((item, index) => (
                <GearCard key={item.id ?? item.query} item={item} index={index} mode="affiliate"
                  paypalSandbox={false} onDonate={donate} busy={false} />
              ))}
            </section>
            <section className="gear-panel" data-testid="gear-donation" aria-labelledby="gear-donation-heading">
              <h2 id="gear-donation-heading">{t("gear.donation.heading")}</h2>
              <p data-testid="gear-no-spend">{t("gear.donation.rule")}</p>
              <p>{t("gear.donation.paypal")}</p>
              {!data.paypal_sandbox && <p role="status">{t("gear.donation.unavailable")}</p>}
              {data.items.map((item, index) => (
                <GearCard key={`donation-${item.id ?? item.query}`} item={item} index={index} mode="donation"
                  paypalSandbox={data.paypal_sandbox} onDonate={donate} busy={busyId === item.id} />
              ))}
            </section>
          </div>
        </>
      )}
    </div>
  );
}
