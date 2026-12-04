"""Create owned offers for Playwright on a disposable P7 browser database."""

import os
import re
from datetime import timedelta

from app.auth.passwords import hash_password
from app.config import settings
from app.database import SessionLocal
from app.models.compliance import CredentialType, InsurancePolicy, SkipperCredential, Vessel
from app.models.enums import LegalMode, OfferType, UserRole
from app.models.user import User
from app.models.voyage import Voyage, VoyageLeg
from app.services.offers import create_offer
from app.time_utils import utc_now
from sqlalchemy.engine import make_url


def seed(run: str, password: str) -> None:
    database = make_url(settings.database_url).database or ""
    if not database.startswith("naviboat_p7_browser_") or not re.fullmatch(r"[a-z0-9]{1,16}", run):
        raise SystemExit("Use a naviboat_p7_browser_* database and an alphanumeric P7_FIXTURE_RUN.")
    now = utc_now()
    yesterday, next_year = now.date() - timedelta(days=1), now.date() + timedelta(days=365)
    with SessionLocal() as db:
        host = User(
            email=f"p7-host-{run}@example.com",
            full_name="P7 Test Host",
            role=UserRole.owner,
            password_hash=hash_password(password),
        )
        db.add(host)
        db.flush()
        vessel = Vessel(
            owner_id=host.id,
            name="P7 test vessel",
            registration_number=f"P7-{run}",
            flag_state="FR",
            nuc_verified=True,
            nuc_verified_at=now,
        )
        credential = SkipperCredential(
            user_id=host.id,
            credential_type=CredentialType.capitaine_200,
            reference_number=f"P7-CAP-{run}",
            issued_at=yesterday,
            expires_at=next_year,
            verified_by=host.id,
            verified_at=now,
        )
        db.add_all([vessel, credential])
        db.flush()
        insurance = InsurancePolicy(
            vessel_id=vessel.id,
            provider="P7 test policy",
            policy_number=f"P7-INS-{run}",
            passenger_liability_covered=True,
            valid_from=yesterday,
            valid_until=next_year,
            verified_at=now,
        )
        voyage = Voyage(id=f"p7-voyage-{run}", title=f"P7 fixture voyage {run}")
        for index in range(2):
            voyage.legs.append(
                VoyageLeg(
                    id=f"p7-leg-{index}-{run}",
                    leg_index=index,
                    origin_port_id="port-lorient",
                    dest_port_id="port-cadiz",
                    departure_at=(now + timedelta(days=7 + index)).replace(tzinfo=None),
                    arrival_eta=(now + timedelta(days=8 + index)).replace(tzinfo=None),
                    berths_left=3,
                    berths_total=3,
                )
            )
        db.add_all([insurance, voyage])
        db.flush()

        common = {"is_active": True, "origin_port_id": "port-lorient"}
        legs = {"dest_port_id": "port-cadiz", "voyage_id": voyage.id}
        documents = {
            "vessel_id": vessel.id,
            "insurance_policy_id": insurance.id,
            "deposit_amount_eur": 150,
        }
        create_offer(
            db,
            common
            | legs
            | {
                "id": f"offer-p7-leg-{run}",
                "title": f"P7 Mode A leg {run}",
                "offer_type": OfferType.voyage_leg,
                "legal_mode": LegalMode.co_navigation,
                "voyage_leg_id": voyage.legs[0].id,
                "base_amount_eur": 40,
                "daily_cost_cap_per_person_eur": 42,
                "skipper_equal_share": True,
                "zero_profit_acknowledged": True,
            },
            actor=host,
        )
        create_offer(
            db,
            common
            | legs
            | documents
            | {
                "id": f"offer-p7-cabin-{run}",
                "title": f"P7 Mode B cabin {run}",
                "offer_type": OfferType.cabin,
                "legal_mode": LegalMode.commercial_charter,
                "voyage_leg_id": voyage.legs[1].id,
                "base_amount_eur": 100,
                "skipper_credential_id": credential.id,
            },
            actor=host,
        )
        create_offer(
            db,
            common
            | documents
            | {
                "id": f"offer-p7-bareboat-{run}",
                "title": f"P7 bareboat {run}",
                "offer_type": OfferType.bareboat,
                "legal_mode": LegalMode.commercial_charter,
                "base_amount_eur": 250,
            },
            actor=host,
        )


if __name__ == "__main__":
    seed(os.environ["P7_FIXTURE_RUN"], os.environ["P7_HOST_PASSWORD"])
