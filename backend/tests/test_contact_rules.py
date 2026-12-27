from datetime import datetime

import pytest

from app.collector import Collector, normalise_phone
from app.contact_rules import IST, ready_for_first_message, record_opt_out, within_hours

NOON = datetime(2026, 12, 28, 12, 0, tzinfo=IST)


@pytest.mark.parametrize("hour,minute,allowed", [
    (8, 59, False), (9, 0, True), (20, 59, True), (21, 0, False), (2, 0, False),
])
def test_message_hours_use_indian_time(hour, minute, allowed):
    assert within_hours(datetime(2026, 12, 28, hour, minute, tzinfo=IST), 9, 21) is allowed


def test_phone_formats_match():
    assert normalise_phone("+91 91670-21521") == normalise_phone("9167021521") == "9167021521"


def test_who_is_ready(client, sessions):
    Collector(client, sessions).sync()
    account = client.account
    with sessions() as db:
        ready = ready_for_first_message(db, account, NOON, 9, 21, limit=500)
        assert len(ready) == 120
        assert ready[0].ndr_id == "N119"  # latest failure first

        # The fake gives N0 and N1 the same phone: STOP covers both parcels.
        phone = next(n for n in ready if n.ndr_id == "N0").phone
        record_opt_out(db, account, phone, "A0")
        record_opt_out(db, account, phone, "A0")
        next(n for n in ready if n.ndr_id == "N5").status = "contacted"
        db.commit()

        ids = {n.ndr_id for n in ready_for_first_message(db, account, NOON, 9, 21, limit=500)}
        assert len(ids) == 117 and not ids & {"N0", "N1", "N5"}
        assert ready_for_first_message(db, "someone-else", NOON, 9, 21) == []
        assert ready_for_first_message(db, account, NOON.replace(hour=23), 9, 21) == []
