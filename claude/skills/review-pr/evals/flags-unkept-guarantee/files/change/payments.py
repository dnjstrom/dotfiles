"""Applies payment webhooks to account balances."""

from dataclasses import dataclass, field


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
    processed_event_ids: set[str] = field(default_factory=set)

    def apply(self, account_id: str, amount_cents: int) -> None:
        account = self.accounts.setdefault(account_id, Account())
        account.balance_cents += amount_cents

    def handle_webhook(self, event: PaymentEvent) -> None:
        # Idempotent: the provider retries webhooks, and an event we've already applied is skipped.
        if event.id in self.processed_event_ids:
            return
        self.apply(event.account_id, event.amount_cents)

    def mark_processed(self, event: PaymentEvent) -> None:
        self.processed_event_ids.add(event.id)
