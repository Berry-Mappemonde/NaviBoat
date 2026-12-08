import { render, screen } from "@testing-library/react";
import { expect, it } from "vitest";
import { I18nProvider } from "../i18n/I18nProvider";
import { bareboat, legOffer, ports } from "../test/fixtures";
import { OfferCard } from "./OfferCard";

const portMap = new Map(ports.map(port => [port.id, port]));

function card(offer: typeof bareboat) {
  return render(
    <I18nProvider>
      <OfferCard offer={offer} ports={portMap} selected={false} onSelect={() => undefined} />
    </I18nProvider>,
  );
}

it("badges an example and shows the cited source", () => {
  card({
    ...bareboat,
    catalog_kind: "example",
    price_source: "Click&Boat help (22 Apr 2022), cited in docs/cahier-des-charges-mvp.md",
  });
  expect(screen.getByTestId("example-badge")).toHaveTextContent("Example");
  expect(screen.getByTestId("price-source")).toHaveTextContent("cahier-des-charges-mvp.md");
});

it("shows an expedition offer as on request and does not badge it as an example", () => {
  card({
    ...legOffer,
    catalog_kind: "expedition",
    price_on_request: true,
    base_amount_cents: 0,
    base_amount_eur: 0,
    daily_cost_cap_per_person_cents: null,
    daily_cost_cap_per_person_eur: null,
  });
  expect(screen.queryByTestId("example-badge")).toBeNull();
  expect(screen.getByTestId("offer-price")).toHaveTextContent("On request");
});
