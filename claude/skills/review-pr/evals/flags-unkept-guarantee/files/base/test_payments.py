from payments import Ledger


def test_apply_adds_to_balance():
    ledger = Ledger()
    ledger.apply("acc", 500)
    assert ledger.accounts["acc"].balance_cents == 500
