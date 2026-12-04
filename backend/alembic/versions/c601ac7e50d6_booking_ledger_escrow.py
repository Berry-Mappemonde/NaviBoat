"""Reserve booking periods and persist simulated escrow journals.

Revision ID: c601ac7e50d6
Revises: b5a270c14d60
"""

import sqlalchemy as sa
from alembic import op

revision = "c601ac7e50d6"
down_revision = "b5a270c14d60"
branch_labels = None
depends_on = None

ACCOUNTS = (
    "psp_clearing",
    "escrow_liability",
    "naviboat_fee_revenue",
    "psp_fee_recovery",
    "psp_fee_expense",
    "host_payable",
    "guest_refund",
)


def _timestamp(name: str, *, nullable: bool = True) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=nullable)


def _cents(name: str, *, nullable: bool = True) -> sa.Column:
    return sa.Column(name, sa.BigInteger(), nullable=nullable)


def upgrade() -> None:
    pg = op.get_context().dialect.name == "postgresql"
    if pg:
        op.execute("CREATE EXTENSION IF NOT EXISTS btree_gist")

    with op.batch_alter_table("bookings") as batch:
        batch.add_column(sa.Column("start_date", sa.Date()))
        batch.add_column(sa.Column("end_date", sa.Date()))
        batch.add_column(sa.Column("voyage_leg_id", sa.String(64)))
        batch.add_column(sa.Column("seats_reserved", sa.Integer()))
        batch.add_column(sa.Column("access_token_hash", sa.String(64)))
        batch.add_column(
            sa.Column("simulation", sa.Boolean(), nullable=False, server_default=sa.false())
        )
        batch.add_column(sa.Column("contract_reference", sa.String(128)))
        batch.add_column(sa.Column("cost_share_days", sa.Integer()))
        batch.add_column(_cents("cost_share_daily_cap_cents"))
        batch.create_foreign_key(
            "fk_bookings_voyage_leg_id", "voyage_legs", ["voyage_leg_id"], ["id"]
        )
        batch.create_check_constraint(
            "ck_bookings_dates",
            "(start_date IS NULL AND end_date IS NULL) OR "
            "(start_date IS NOT NULL AND end_date IS NOT NULL AND start_date < end_date)",
        )
        batch.create_check_constraint(
            "ck_bookings_seats",
            "(voyage_leg_id IS NULL AND seats_reserved IS NULL) OR "
            "(voyage_leg_id IS NOT NULL AND seats_reserved IS NOT NULL AND seats_reserved > 0)",
        )
        batch.create_check_constraint(
            "ck_bookings_cost_share",
            "(cost_share_days IS NULL AND cost_share_daily_cap_cents IS NULL) OR "
            "(cost_share_days IS NOT NULL AND cost_share_days > 0 AND "
            "cost_share_daily_cap_cents IS NOT NULL AND cost_share_daily_cap_cents > 0 "
            "AND contract_reference IS NULL)",
        )

    with op.batch_alter_table("escrow_authorizations") as batch:
        for column in (
            "base_amount_cents",
            "psp_fee_cents",
            "naviboat_fee_cents",
            "deposit_amount_cents",
        ):
            batch.add_column(_cents(column))
        batch.add_column(
            sa.Column("regularization_cents", sa.BigInteger(), nullable=False, server_default="0")
        )
        batch.add_column(sa.Column("provider_reference", sa.String(128)))
        batch.add_column(sa.Column("deposit_reference", sa.String(128)))
        for column in ("capture_scheduled_at", "payout_pending_at", "deposit_released_at"):
            batch.add_column(_timestamp(column))
        batch.create_check_constraint(
            "ck_escrow_quote",
            "(base_amount_cents IS NULL AND psp_fee_cents IS NULL AND naviboat_fee_cents IS NULL) "
            "OR (base_amount_cents IS NOT NULL AND base_amount_cents >= 0 "
            "AND psp_fee_cents IS NOT NULL AND psp_fee_cents >= 0 "
            "AND naviboat_fee_cents IS NOT NULL AND naviboat_fee_cents = 1 "
            "AND authorized_amount_cents = CAST(base_amount_cents AS NUMERIC) + psp_fee_cents + 1)",
        )
        batch.create_check_constraint(
            "ck_escrow_adjustments",
            "(deposit_amount_cents IS NULL OR deposit_amount_cents >= 0) "
            "AND regularization_cents >= 0 "
            "AND regularization_cents <= COALESCE(base_amount_cents, authorized_amount_cents)",
        )

    # Legacy captures have a total and timestamps but no historical fee breakdown.
    op.execute(
        "UPDATE escrow_authorizations SET status = 'capture_scheduled'"
        " WHERE status = 'capture_pending'"
    )
    op.execute("UPDATE escrow_authorizations SET status = 'paid_out' WHERE status = 'released'")
    for escrow_status, booking_status in (("paid_out", "completed"), ("refunded", "refunded")):
        op.execute(
            f"UPDATE bookings SET status = '{booking_status}'"
            " WHERE status IN ('pending', 'confirmed') AND id IN ("
            "SELECT booking_id FROM escrow_authorizations"
            f" WHERE status = '{escrow_status}')"
        )
    op.add_column("cost_share_ledgers", _timestamp("settled_at"))
    op.add_column("cost_share_ledgers", sa.Column("participant_count", sa.Integer()))
    for name in ("actual_cost_cents", "skipper_equal_share_cents", "skipper_contribution_cents"):
        op.add_column("cost_share_ledgers", _cents(name))

    op.create_table(
        "idempotency_keys",
        sa.Column("key", sa.String(128), primary_key=True),
        sa.Column("endpoint", sa.Text(), nullable=False),
        sa.Column("request_hash", sa.String(64), nullable=False),
        sa.Column("status_code", sa.Integer(), nullable=False),
        sa.Column("response_json", sa.JSON(), nullable=False),
        _timestamp("expires_at", nullable=False),
    )
    op.create_table(
        "journal_entries",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("booking_id", sa.String(64), sa.ForeignKey("bookings.id"), nullable=False),
        sa.Column("event", sa.String(32), nullable=False),
        sa.Column("provider_reference", sa.String(128)),
        _timestamp("created_at", nullable=False),
    )
    op.create_index("ix_journal_entries_booking_id", "journal_entries", ["booking_id"])
    op.create_table(
        "journal_lines",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "journal_entry_id", sa.Integer(), sa.ForeignKey("journal_entries.id"), nullable=False
        ),
        sa.Column(
            "account",
            sa.Enum(*ACCOUNTS, name="account", native_enum=False, create_constraint=True),
            nullable=False,
        ),
        _cents("debit_cents", nullable=False),
        _cents("credit_cents", nullable=False),
        sa.CheckConstraint(
            "debit_cents >= 0 AND credit_cents >= 0 AND (debit_cents = 0 OR credit_cents = 0)",
            name="ck_journal_line_amounts",
        ),
    )
    op.create_index("ix_journal_lines_journal_entry_id", "journal_lines", ["journal_entry_id"])
    op.create_table(
        "cost_share_items",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("offer_id", sa.String(64), sa.ForeignKey("offers.id"), nullable=False),
        sa.Column("category", sa.String(32), nullable=False),
        sa.Column("description", sa.String(256), nullable=False),
        _cents("amount_cents", nullable=False),
        sa.CheckConstraint("amount_cents > 0", name="ck_cost_share_item_amount"),
    )
    op.create_index("ix_cost_share_items_offer_id", "cost_share_items", ["offer_id"])
    op.create_table(
        "receipts",
        sa.Column(
            "cost_share_item_id",
            sa.Integer(),
            sa.ForeignKey("cost_share_items.id"),
            primary_key=True,
        ),
        sa.Column("reference", sa.String(256), nullable=False),
    )
    op.create_table(
        "invoices",
        sa.Column("booking_id", sa.String(64), sa.ForeignKey("bookings.id"), primary_key=True),
        sa.Column("number", sa.String(64), nullable=False, unique=True),
        _timestamp("issued_at", nullable=False),
    )
    op.create_table(
        "invoice_lines",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "booking_id", sa.String(64), sa.ForeignKey("invoices.booking_id"), nullable=False
        ),
        sa.Column("description", sa.String(256), nullable=False),
        _cents("net_amount_cents", nullable=False),
        _cents("vat_amount_cents", nullable=False),
        _cents("gross_amount_cents", nullable=False),
        sa.Column("vat_rate_bps", sa.Integer(), nullable=False),
        sa.CheckConstraint(
            "gross_amount_cents >= 0 AND net_amount_cents >= 0 AND vat_amount_cents >= 0 "
            "AND gross_amount_cents = CAST(net_amount_cents AS NUMERIC) + vat_amount_cents "
            "AND vat_rate_bps BETWEEN 0 AND 10000",
            name="ck_invoice_line_amounts",
        ),
    )
    op.create_index("ix_invoice_lines_booking_id", "invoice_lines", ["booking_id"])
    if pg:
        _postgresql_guards()


def _postgresql_guards() -> None:
    op.execute("""
        ALTER TABLE bookings ADD COLUMN period daterange
        GENERATED ALWAYS AS (
          CASE WHEN start_date IS NOT NULL AND end_date IS NOT NULL
            THEN daterange(start_date, end_date, '[)') END
        ) STORED
    """)
    op.execute("""
        ALTER TABLE bookings ADD CONSTRAINT ex_booking_period_overlap
        EXCLUDE USING gist (offer_id WITH =, period WITH &&)
        WHERE (status NOT IN ('cancelled', 'voided', 'refunded'))
    """)
    op.execute("""
        CREATE FUNCTION naviboat_check_booking_period() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE kind text;
        BEGIN
          SELECT offer_type INTO kind FROM offers WHERE id = NEW.offer_id FOR SHARE;
          IF (kind IN ('bareboat', 'skippered_charter')) IS DISTINCT FROM
             (NEW.start_date IS NOT NULL AND NEW.end_date IS NOT NULL) THEN
            RAISE EXCEPTION 'Whole-boat bookings require dates; seat bookings use a voyage leg'
              USING ERRCODE = '23514';
          END IF;
          IF kind IN ('bareboat', 'skippered_charter')
             AND NEW.status NOT IN ('cancelled', 'voided', 'refunded')
             AND EXISTS (
               SELECT 1 FROM bookings
               WHERE offer_id = NEW.offer_id AND id <> NEW.id AND start_date IS NULL
                 AND status IN ('pending', 'confirmed')
             ) THEN
            RAISE EXCEPTION 'An existing undated charter needs to be resolved'
              USING ERRCODE = '23P01';
          END IF;
          RETURN NEW;
        END $$
    """)
    op.execute("""
        CREATE TRIGGER booking_period_required
        BEFORE INSERT OR UPDATE OF offer_id, start_date, end_date
        ON bookings FOR EACH ROW EXECUTE FUNCTION naviboat_check_booking_period()
    """)
    op.execute("""
        CREATE FUNCTION naviboat_lock_journal_entry() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          IF TG_OP = 'INSERT' THEN
            UPDATE journal_entries SET event = event WHERE id = NEW.journal_entry_id;
            RETURN NEW;
          END IF;
          IF TG_OP = 'DELETE' THEN
            UPDATE journal_entries SET event = event WHERE id = OLD.journal_entry_id;
            RETURN OLD;
          END IF;
          PERFORM id FROM journal_entries
            WHERE id IN (OLD.journal_entry_id, NEW.journal_entry_id)
            ORDER BY id FOR NO KEY UPDATE;
          UPDATE journal_entries SET event = event
            WHERE id IN (OLD.journal_entry_id, NEW.journal_entry_id);
          RETURN NEW;
        END $$
    """)
    op.execute("""
        CREATE TRIGGER journal_line_entry_lock BEFORE INSERT OR UPDATE OR DELETE
        ON journal_lines FOR EACH ROW EXECUTE FUNCTION naviboat_lock_journal_entry()
    """)
    op.execute("""
        CREATE FUNCTION naviboat_assert_journal_balance(entry_id integer)
        RETURNS void LANGUAGE plpgsql AS $$
        BEGIN
          IF EXISTS (SELECT 1 FROM journal_entries WHERE id = entry_id) AND NOT EXISTS (
            SELECT 1 FROM journal_lines WHERE journal_entry_id = entry_id
            HAVING COUNT(*) >= 2 AND SUM(debit_cents) = SUM(credit_cents)
                   AND SUM(debit_cents) > 0
          ) THEN
            RAISE EXCEPTION 'Unbalanced or empty journal entry %', entry_id USING ERRCODE = '23514';
          END IF;
        END $$
    """)
    op.execute("""
        CREATE FUNCTION naviboat_check_journal_balance() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          IF TG_TABLE_NAME = 'journal_entries' THEN
            PERFORM naviboat_assert_journal_balance(NEW.id);
          ELSE
            IF TG_OP <> 'DELETE' THEN
              PERFORM naviboat_assert_journal_balance(NEW.journal_entry_id);
            END IF;
            IF TG_OP = 'DELETE' OR (TG_OP = 'UPDATE' AND
                OLD.journal_entry_id <> NEW.journal_entry_id) THEN
              PERFORM naviboat_assert_journal_balance(OLD.journal_entry_id);
            END IF;
          END IF;
          RETURN NULL;
        END $$
    """)
    op.execute("""
        CREATE CONSTRAINT TRIGGER journal_entry_balance AFTER INSERT OR UPDATE OF id
        ON journal_entries DEFERRABLE INITIALLY DEFERRED
        FOR EACH ROW EXECUTE FUNCTION naviboat_check_journal_balance()
    """)
    op.execute("""
        CREATE CONSTRAINT TRIGGER journal_line_balance AFTER INSERT OR UPDATE OR DELETE
        ON journal_lines DEFERRABLE INITIALLY DEFERRED
        FOR EACH ROW EXECUTE FUNCTION naviboat_check_journal_balance()
    """)
    op.execute("""
        CREATE FUNCTION naviboat_guard_commercial_booking() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE mode text;
        BEGIN
          SELECT o.legal_mode INTO mode
          FROM bookings b JOIN offers o ON o.id = b.offer_id
          WHERE b.id = NEW.booking_id FOR SHARE OF b, o;
          IF mode IS DISTINCT FROM 'commercial_charter' THEN
            RAISE EXCEPTION 'Invoices and deposit holds require a Mode B booking'
              USING ERRCODE = '23514';
          END IF;
          RETURN NEW;
        END $$
    """)
    op.execute("""
        CREATE TRIGGER invoices_commercial_only BEFORE INSERT OR UPDATE OF booking_id
        ON invoices FOR EACH ROW EXECUTE FUNCTION naviboat_guard_commercial_booking()
    """)
    op.execute("""
        CREATE TRIGGER escrow_deposit_commercial_only
        BEFORE INSERT OR UPDATE OF booking_id, deposit_amount_cents ON escrow_authorizations
        FOR EACH ROW WHEN (NEW.deposit_amount_cents IS NOT NULL)
        EXECUTE FUNCTION naviboat_guard_commercial_booking()
    """)
    op.execute("""
        CREATE FUNCTION naviboat_guard_booking_offer() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          IF NEW.offer_id IS DISTINCT FROM OLD.offer_id THEN
            RAISE EXCEPTION 'A booking offer is immutable' USING ERRCODE = '23514';
          END IF;
          RETURN NEW;
        END $$
    """)
    op.execute("""
        CREATE TRIGGER booking_offer_immutable BEFORE UPDATE OF offer_id ON bookings
        FOR EACH ROW EXECUTE FUNCTION naviboat_guard_booking_offer()
    """)


def downgrade() -> None:
    pg = op.get_context().dialect.name == "postgresql"
    if pg:
        for trigger, table in (
            ("booking_offer_immutable", "bookings"),
            ("booking_period_required", "bookings"),
            ("escrow_deposit_commercial_only", "escrow_authorizations"),
            ("invoices_commercial_only", "invoices"),
            ("journal_line_balance", "journal_lines"),
            ("journal_entry_balance", "journal_entries"),
            ("journal_line_entry_lock", "journal_lines"),
        ):
            op.execute(f"DROP TRIGGER {trigger} ON {table}")
        for function in (
            "naviboat_guard_booking_offer()",
            "naviboat_guard_commercial_booking()",
            "naviboat_check_journal_balance()",
            "naviboat_assert_journal_balance(integer)",
            "naviboat_lock_journal_entry()",
            "naviboat_check_booking_period()",
        ):
            op.execute(f"DROP FUNCTION {function}")
        op.drop_constraint("ex_booking_period_overlap", "bookings")
        op.drop_column("bookings", "period")

    for table in (
        "invoice_lines",
        "invoices",
        "receipts",
        "cost_share_items",
        "journal_lines",
        "journal_entries",
        "idempotency_keys",
    ):
        op.drop_table(table)
    for column in (
        "settled_at",
        "participant_count",
        "actual_cost_cents",
        "skipper_equal_share_cents",
        "skipper_contribution_cents",
    ):
        op.drop_column("cost_share_ledgers", column)
    op.execute(
        "UPDATE escrow_authorizations SET status = 'capture_pending'"
        " WHERE status = 'capture_scheduled'"
    )
    op.execute(
        "UPDATE escrow_authorizations SET status = 'captured'"
        " WHERE status IN ('payout_pending', 'disputed')"
    )
    op.execute("UPDATE escrow_authorizations SET status = 'released' WHERE status = 'paid_out'")
    op.execute("UPDATE escrow_authorizations SET status = 'refunded' WHERE status = 'voided'")
    op.execute("UPDATE bookings SET status = 'cancelled' WHERE status IN ('voided', 'refunded')")
    with op.batch_alter_table("escrow_authorizations") as batch:
        batch.drop_constraint("ck_escrow_adjustments", type_="check")
        batch.drop_constraint("ck_escrow_quote", type_="check")
        for column in (
            "provider_reference",
            "deposit_reference",
            "deposit_released_at",
            "payout_pending_at",
            "capture_scheduled_at",
            "regularization_cents",
            "deposit_amount_cents",
            "naviboat_fee_cents",
            "psp_fee_cents",
            "base_amount_cents",
        ):
            batch.drop_column(column)
    with op.batch_alter_table("bookings") as batch:
        for constraint in ("ck_bookings_dates", "ck_bookings_seats", "ck_bookings_cost_share"):
            batch.drop_constraint(constraint, type_="check")
        batch.drop_constraint("fk_bookings_voyage_leg_id", type_="foreignkey")
        for column in (
            "cost_share_daily_cap_cents",
            "cost_share_days",
            "contract_reference",
            "simulation",
            "access_token_hash",
            "seats_reserved",
            "voyage_leg_id",
            "end_date",
            "start_date",
        ):
            batch.drop_column(column)
