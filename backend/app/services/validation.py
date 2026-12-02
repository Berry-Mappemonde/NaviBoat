from app.models.enums import LegalMode, OfferType
from app.models.offer import Offer


class OfferValidationError(Exception):
    def __init__(self, message: str):
        self.message = message
        super().__init__(message)


COMMERCIAL_TYPES = {OfferType.bareboat, OfferType.skippered_charter, OfferType.cabin}


def validate_offer_compliance(offer: Offer) -> list[str]:
    errors: list[str] = []

    if offer.offer_type in COMMERCIAL_TYPES and offer.legal_mode != LegalMode.commercial_charter:
        errors.append(f"{offer.offer_type.value} requires legal_mode commercial_charter (Mode B).")

    if offer.offer_type == OfferType.skippered_charter:
        if not offer.skipper_credential:
            errors.append(
                "skippered_charter requires verified skipper credential (Capitaine 200 / BACPN)."
            )
        if offer.nuc_flag is not True:
            errors.append("skippered_charter requires commercial vessel (NUC flag).")
        if not offer.passenger_liability_insurance_ref:
            errors.append("skippered_charter requires passenger liability insurance reference.")

    if offer.legal_mode == LegalMode.co_navigation:
        if offer.daily_cost_cap_per_person_eur is None or offer.daily_cost_cap_per_person_eur <= 0:
            errors.append("Mode A requires a visible daily cost cap per person.")
        if not offer.skipper_equal_share:
            errors.append("Mode A requires skipper equal share in cost sharing.")
        if not offer.zero_profit_acknowledged:
            errors.append("Mode A requires zero profit acknowledgment.")
        if offer.deposit_amount_eur and offer.deposit_amount_eur > 0:
            errors.append("Mode A must not use commercial deposit metadata as a profit lever.")

    if offer.legal_mode == LegalMode.commercial_charter:
        if offer.offer_type == OfferType.voyage_leg:
            if offer.nuc_flag is not True:
                errors.append("Commercial voyage_leg requires commercial vessel (NUC flag).")
            if not offer.passenger_liability_insurance_ref:
                errors.append(
                    "Commercial voyage_leg requires passenger liability insurance reference."
                )
            if not offer.skipper_credential:
                errors.append(
                    "Commercial voyage_leg requires verified skipper credential (Capitaine 200 / BACPN)."
                )
        elif offer.offer_type in COMMERCIAL_TYPES:
            if offer.nuc_flag is not True:
                errors.append("Mode B commercial offers require NUC flag on vessel.")
            if not offer.passenger_liability_insurance_ref:
                errors.append("Mode B requires passenger liability insurance reference.")

    if offer.offer_type == OfferType.voyage_leg:
        if not offer.origin_port_id or not offer.dest_port_id:
            errors.append("voyage_leg requires origin and destination ports.")
        if not offer.voyage_id:
            errors.append("voyage_leg must be attached to a Voyage.")

    return errors


def assert_offer_valid(offer: Offer) -> None:
    errors = validate_offer_compliance(offer)
    if errors:
        raise OfferValidationError("; ".join(errors))
