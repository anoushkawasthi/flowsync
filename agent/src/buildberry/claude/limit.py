"""The money limit. Nothing is sent to Claude without a reservation from here.

A call first reserves the most it could cost, and afterwards the real cost takes that place. Each use has one counter:
an SQLite file in the data folder, which every process that spends this money shares. SQLite lets one process at a
time read the sum and add to it, so two calls can't both take the last dollar.

A reservation that never gets its real cost stays as it is. So a program that dies after sending has spent the whole
amount, never nothing.
"""

import logging
import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Final

from ..contracts.events import Money
from ..places import data_folder
from .errors import CounterBroken, LimitReached
from .options import ClaudeSettings, Use

log = logging.getLogger(__name__)

HALF: Final = 0.5
NEARLY: Final = 0.8

TOO_LITTLE_USD: Final = 0.01
"""With less than this left, the money counts as used up."""

USES: Final[tuple[Use, ...]] = ("building", "live", "pull_requests")

_TABLE = """
CREATE TABLE IF NOT EXISTS calls (
    id INTEGER PRIMARY KEY,
    at TEXT NOT NULL,
    job TEXT NOT NULL,
    model TEXT NOT NULL,
    reserved_usd REAL NOT NULL CHECK (reserved_usd >= 0),
    spent_usd REAL CHECK (spent_usd >= 0)
)
"""
_SUM = "SELECT COALESCE(SUM(COALESCE(spent_usd, reserved_usd)), 0.0) FROM calls"


class Counter:
    """What one use of Claude has spent."""

    def __init__(self, use: Use, limit_usd: float) -> None:
        self.use = use
        self.limit_usd = limit_usd

    @property
    def path(self) -> Path:
        return data_folder("money") / f"{self.use}.db"

    @contextmanager
    def _alone(self) -> Iterator[sqlite3.Connection]:
        """The counter, with every other process kept out until the end. An error undoes what was done."""
        try:
            with closing(sqlite3.connect(self.path, timeout=30, isolation_level=None)) as db:
                db.execute("BEGIN IMMEDIATE")
                try:
                    db.execute(_TABLE)
                    yield db
                except BaseException:
                    db.execute("ROLLBACK")
                    raise
                db.execute("COMMIT")
        except sqlite3.Error as error:
            raise CounterBroken(f"The counter {self.path} can't be used ({error}).") from error

    def money(self) -> Money:
        """How much is spent and left. Calls on their way count with the most they could cost."""
        if not self.path.exists():
            return self._money(0.0)
        with self._alone() as db:
            return self._money(self._spent(db))

    def reserve(self, job: str, model: str, most_usd: float) -> int:
        """Set aside the most a call could cost, before it's sent. Refuses if that could pass the limit."""
        with self._alone() as db:
            money = self._money(self._spent(db))
            if money.state == "used_up" or money.spent_usd + most_usd > self.limit_usd:
                raise LimitReached(
                    f"Claude wasn't called: of the ${self.limit_usd:g} for {self.use}, ${money.left_usd:.2f} is left, "
                    f"and this call could cost ${most_usd:.4f}."
                )
            added = db.execute(
                "INSERT INTO calls (at, job, model, reserved_usd) VALUES (?, ?, ?, ?)",
                (datetime.now(UTC).isoformat(timespec="seconds"), job, model, most_usd),
            )
            reservation = added.lastrowid
        assert reservation is not None
        return reservation

    def settle(self, reservation: int, usd: float) -> None:
        """Put the real cost in place of what was set aside."""
        with self._alone() as db:
            db.execute("UPDATE calls SET spent_usd = ? WHERE id = ?", (usd, reservation))

    @staticmethod
    def _spent(db: sqlite3.Connection) -> float:
        (spent,) = db.execute(_SUM).fetchone()
        return float(spent)

    def _money(self, spent: float) -> Money:
        left = max(0.0, self.limit_usd - spent)
        state: str
        if left < TOO_LITTLE_USD:
            state = "used_up"
        elif spent >= NEARLY * self.limit_usd:
            state = "nearly_used"
        elif spent >= HALF * self.limit_usd:
            state = "half_used"
        else:
            state = "ok"
        return Money.model_validate(
            {
                "use": self.use,
                "limit_usd": self.limit_usd,
                "spent_usd": spent,
                "left_usd": left,
                "state": state,
            }
        )


def counter(settings: ClaudeSettings, use: Use | None = None) -> Counter:
    """The counter of one use, or of the one this program spends from."""
    use = use or settings.use
    return Counter(use, settings.limit_usd(use))


class Teller:
    """Says it in the log when half and when 80% of the limit is spent, and when it's used up. Once each."""

    _order: Final = ("ok", "half_used", "nearly_used", "used_up")

    def __init__(self) -> None:
        self._told = "ok"

    def look(self, money: Money) -> None:
        if self._order.index(money.state) <= self._order.index(self._told):
            return
        self._told = money.state
        log.warning(
            "Claude money for %s: $%.2f of $%g is spent, $%.2f is left.%s",
            money.use,
            money.spent_usd,
            money.limit_usd,
            money.left_usd,
            " Nothing more is sent." if money.state == "used_up" else "",
        )
