import { render, screen } from "@testing-library/react";
import { expect, it } from "vitest";
import { bareboat, price } from "../test/fixtures";
import { PriceBreakdown } from "./PriceBreakdown";

it("displays the server cents and distinguishes the PSP estimate and the one-cent fee", () => {
  render(<PriceBreakdown offer={bareboat} price={{
    ...price, base_amount_eur: 99, psp_fee_cents: 0, total_amount_cents: 5001,
  }} />);
  expect(screen.getByText("PSP fee (demo estimate)")).toBeVisible();
  expect(screen.getByText("€0.00")).toBeVisible();
  expect(screen.getByText("€0.01")).toBeVisible();
  expect(screen.getByText("€50.01")).toBeVisible();
});

it("shows a one-cent cost share without interpreting the cap or adding a deposit", () => {
  render(<PriceBreakdown offer={{ ...bareboat, base_amount_cents: 1, legal_mode: "co_navigation" }} price={{
    ...price, base_amount_cents: 1, psp_fee_cents: 25, total_amount_cents: 27,
  }} />);
  expect(screen.getByText("Cost share")).toBeVisible();
  expect(screen.getByText("€0.27")).toBeVisible();
  expect(screen.queryByText(/deposit/i)).toBeNull();
});

it.each([
  { base_amount_cents: 4999 },
  { psp_fee_cents: 1.4 },
  { total_amount_cents: Number.MAX_SAFE_INTEGER + 1 },
  { total_amount_cents: 5170 },
  { naviboat_fee_cents: 2, total_amount_cents: 5172 },
  { currency: "USD" },
])("rejects inconsistent, unsupported or stale pricing %o", invalid => {
  render(<PriceBreakdown offer={bareboat} price={{ ...price, ...invalid }} />);
  expect(screen.getByRole("alert")).toBeVisible();
  expect(screen.queryByText("Total")).toBeNull();
});
