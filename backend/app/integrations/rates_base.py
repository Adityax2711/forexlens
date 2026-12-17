"""Exchange-rate provider abstraction."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import date
from decimal import Decimal


class ProviderError(Exception):
    """Provider failed (network, bad payload, unsupported pair)."""


class ProviderNotSupported(ProviderError):
    """Provider cannot serve this capability (e.g. free tier has no history)."""


@dataclass(frozen=True)
class ProviderRate:
    base: str
    quote: str
    rate: Decimal
    rate_date: date


class RateProvider(ABC):
    name: str
    is_demo: bool = False
    description: str = ""
    url: str | None = None

    @abstractmethod
    def latest(self, base: str, quotes: list[str]) -> list[ProviderRate]: ...

    @abstractmethod
    def history(self, base: str, quote: str, start: date, end: date) -> list[ProviderRate]: ...
