from dataclasses import dataclass

from app.models.finance import Account, JournalEntry, JournalLine
from sqlalchemy.orm import Session


@dataclass(frozen=True)
class Posting:
    account: Account
    debit: int = 0
    credit: int = 0


def post_entry(
    db: Session,
    booking_id: str,
    event: str,
    *postings: Posting,
    provider_reference: str | None = None,
) -> JournalEntry:
    if any(line.debit < 0 or line.credit < 0 or (line.debit and line.credit) for line in postings):
        raise ValueError("Each journal line must have a non-negative debit or credit.")
    debits = sum(line.debit for line in postings)
    if debits <= 0 or debits != sum(line.credit for line in postings):
        raise ValueError("Journal entry must balance and record a positive amount.")
    entry = JournalEntry(
        booking_id=booking_id,
        event=event,
        provider_reference=provider_reference,
        lines=[
            JournalLine(account=line.account, debit_cents=line.debit, credit_cents=line.credit)
            for line in postings
            if line.debit or line.credit
        ],
    )
    db.add(entry)
    return entry
