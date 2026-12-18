"""Applies payments to account balances."""

from dataclasses import dataclass, field

from event_log import EventLog


@dataclass
class Account:
    balance_cents: int = 0


@dataclass
class PaymentEvent:
    id: str
    account_id: str
    amount_cents: int


@dataclass
class Ledger:
    accounts: dict[str, Account] = field(default_factory=dict)
    log: EventLog = field(default_factory=EventLog)

    def apply(self, account_id: str, amount_cents: int) -> None:
        account = self.accounts.setdefault(account_id, Account())
        account.balance_cents += amount_cents

    def handle_webhook(self, event: PaymentEvent) -> None:
        if self.log.seen(event.id):
            return
        self.apply(event.account_id, event.amount_cents)
        self.log.record(event.id)
