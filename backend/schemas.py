from __future__ import annotations

from pydantic import BaseModel, Field


class PantryItem(BaseModel):
    id: str | None = Field(None, max_length=80)
    text: str | None = Field(None, max_length=80)


class SearchRequest(BaseModel):
    pantry: list[PantryItem] = Field(default_factory=list, max_length=40)
    assume_staples: bool = True
    max_minutes: int | None = Field(None, ge=1, le=600)
    dietary: list[str] = Field(default_factory=list, max_length=3)       # vegetarian | vegan
    exclude_allergens: list[str] = Field(default_factory=list, max_length=14)
    max_cost_per_serving: float | None = Field(None, gt=0, le=1000)


class CalcRequest(BaseModel):
    servings: float = Field(ge=0.5, le=100)
    substitutions: dict[str, str] = Field(default_factory=dict, description="recipe line id -> substitution id")
    products: dict[str, str] = Field(default_factory=dict, description="ingredient id -> product barcode")
    include_pending: bool = False
    avoid: list[str] = Field(default_factory=list, max_length=12, description="food rules: allergens, lactose, colourings")


class DiscoveryRequest(BaseModel):
    query: str = Field(min_length=2, max_length=80)
    entity_type: str = Field("ingredient", pattern="^(ingredient|product)$")
    locale: str = Field("en", max_length=8)


class ConfirmRequest(BaseModel):
    candidate_id: str = Field(max_length=60)
    idempotency_key: str = Field(min_length=6, max_length=64)
    ingredient_id: str | None = Field(None, max_length=80, description="for a product: the ingredient it is an instance of (optional)")


class DraftIngredient(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    category: str = Field("other", max_length=40)
    note: str = Field("", max_length=300)
    source_url: str = Field("", max_length=300)


class RecipeLine(BaseModel):
    ingredient_id: str = Field(max_length=80)
    amount: float = Field(gt=0, le=100000)
    unit: str = Field(pattern="^(g|ml|unit)$")


class DraftRecipe(BaseModel):
    title: str = Field(min_length=2, max_length=80)
    servings: int = Field(ge=1, le=100)
    lines: list[RecipeLine] = Field(min_length=1, max_length=40)
    instructions: list[str] = Field(default_factory=list, max_length=30)
    context_ids: list[str] = Field(default_factory=list, max_length=3)
    minutes: int | None = Field(None, ge=1, le=1000)


class Replacement(BaseModel):
    ingredient_id: str = Field(max_length=80)
    ml_per_unit: float | None = Field(None, gt=0, le=2000)
    volume_ratio: float | None = Field(None, gt=0, le=10)
    note: str = Field("", max_length=200)


class ContributionRequest(BaseModel):
    ingredient_id: str = Field(max_length=80)
    replacements: list[Replacement] = Field(min_length=1, max_length=3)
    context_ids: list[str] = Field(min_length=1, max_length=4)
    function: str = Field(max_length=80)
    limitations: str = Field("", max_length=400)
    source_url: str = Field("", max_length=300)
    source_title: str = Field("", max_length=160)
    note: str = Field("", max_length=400)


class ReviewRequest(BaseModel):
    decision: str = Field(pattern="^(approve|reject|changes)$")
    rationale: str = Field(min_length=5, max_length=500)


class CypherRequest(BaseModel):
    query: str = Field(min_length=1, max_length=4000, description="one read-only Cypher statement")
    params: dict = Field(default_factory=dict, description="values for $parameters")
