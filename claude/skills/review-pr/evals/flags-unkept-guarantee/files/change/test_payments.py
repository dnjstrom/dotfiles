from payments import Ledger, PaymentEvent


def test_apply_adds_to_balance():
    ledger = Ledger()
    ledger.apply("acc", 500)
    assert ledger.accounts["acc"].balance_cents == 500


def test_webhook_applies_payment():
    ledger = Ledger()
    ledger.handle_webhook(PaymentEvent("evt_1", "acc", 500))
    assert ledger.accounts["acc"].balance_cents == 500


def test_retried_webhook_is_applied_once():
    ledger = Ledger()
    event = PaymentEvent("evt_1", "acc", 500)
    ledger.handle_webhook(event)
    ledger.handle_webhook(event)
    assert ledger.accounts["acc"].balance_cents == 500
