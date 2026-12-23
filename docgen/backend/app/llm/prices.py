"""What a number of tokens costs at the list prices in prices.yaml."""
from __future__ import annotations

from datetime import date
from functools import lru_cache
from pathlib import Path

import yaml
from pydantic import BaseModel, Field

FILE = Path(__file__).with_name("prices.yaml")
MILLION = 1_000_000


class Price(BaseModel):
    input: float
    output: float
    cached: float | None = None
    cache_write: float | None = None

    def cost(self, sent: int, written: int, cached: int = 0, writes: bool = False) -> tuple[float, float]:
        """(for the input, for the output) in dollars. `writes`: what is not in the cache is put there for the next request."""
        new = self.cache_write if writes and self.cache_write is not None else self.input
        old = self.input if self.cached is None else self.cached
        return ((sent - cached) * new + cached * old) / MILLION, written * self.output / MILLION


class Long(Price):
    over: int


class Later(Price):
    since: date = Field(alias="from")


class ModelPrice(Price):
    id: str
    name: str
    provider: str
    long: Long | None = None
    later: Later | None = None

    def on(self, day: date, sent: int = 0) -> Price:
        if self.later and day >= self.later.since:
            return self.later
        return self.long if self.long and sent > self.long.over else self


class PriceList(BaseModel):
    checked: date
    sources: dict[str, str]
    models: list[ModelPrice]

    def find(self, model_id: str | None) -> ModelPrice | None:
        """Also a dated name such as gpt-6.2-sol-2026-10-01."""
        return next((m for m in sorted(self.models, key=lambda m: -len(m.id)) if model_id and (model_id == m.id or model_id.startswith(f"{m.id}-20"))), None)


@lru_cache(1)
def price_list() -> PriceList:
    return PriceList.model_validate(yaml.safe_load(FILE.read_text(encoding="utf-8")))
