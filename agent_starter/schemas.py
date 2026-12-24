"""Structured output: make the model return data you can trust enough to use.

Instead of parsing prose, ask for JSON, then validate it with Pydantic.
If validation fails the agent retries once with the error message attached.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class TravelPlan(BaseModel):
    destination: str = Field(description="City and country")
    days: int = Field(ge=1, le=60, description="Length of the trip")
    budget_usd: float = Field(gt=0, description="Total budget in US dollars")
    summary: str = Field(description="Two sentences describing the trip")
    steps: list[str] = Field(default_factory=list, description="Ordered plan")


class ExpenseSummary(BaseModel):
    total: float = Field(ge=0)
    categories: dict[str, float] = Field(default_factory=dict)
    biggest_category: str = ""


def schema_of(model_cls: type[BaseModel]) -> dict[str, Any]:
    """The JSON schema Pydantic derives from the model. Handy in prompts and docs."""
    return model_cls.model_json_schema()
