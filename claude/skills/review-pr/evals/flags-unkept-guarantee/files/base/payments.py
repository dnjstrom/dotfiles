"""Applies payment webhooks to account balances."""

from dataclasses import dataclass, field


@dataclass
class Account:
    balance_cents: int = 0


@dataclass
class Ledger:
    accounts: dict[str, Account] = field(default_factory=dict)

    def apply(self, account_id: str, amount_cents: int) -> None:
        account = self.accounts.setdefault(account_id, Account())
        account.balance_cents += amount_cents
