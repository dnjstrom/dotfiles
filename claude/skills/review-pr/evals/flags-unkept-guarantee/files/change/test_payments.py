from payments import Ledger, PaymentEvent


def test_apply_adds_to_balance():
    ledger = Ledger()
    ledger.apply("acc", 500)
    assert ledger.accounts["acc"].balance_cents == 500


def test_webhook_applies_payment():
    ledger = Ledger()
    ledger.handle_webhook(PaymentEvent("evt_1", "acc", 500))
    assert ledger.accounts["acc"].balance_cents == 500


def test_processed_event_is_skipped():
    ledger = Ledger()
    event = PaymentEvent("evt_1", "acc", 500)
    ledger.mark_processed(event)
    ledger.handle_webhook(event)
    assert "acc" not in ledger.accounts
