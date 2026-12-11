from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import BaseModel, Field, model_validator

from bitelens.engine.blocks import Block
from bitelens.engine.scaling import Scaling
from bitelens.schemas import Command, NonNegativeDecimal, PositiveDecimal, ShortText


class ReferenceUnit(StrEnum):
    GRAM = "g"
    MILLILITER = "ml"
    UNIT = "unit"
    HOUSEHOLD = "household"


class CompositeMethod(StrEnum):
    NOT_COMPOUND = "not_compound"
    DIRECT_EQUIVALENCE = "direct_equivalence"
    RECIPE_INGREDIENTS = "recipe_ingredients"


class EquivalenceSource(StrEnum):
    PROFESSIONAL = "professional"
    USER_DEFINED = "user_defined"


class AllergenStatus(StrEnum):
    REVIEWED = "reviewed"
    UNKNOWN = "unknown"


class Oil(StrEnum):
    INCLUDED = "included"
    ADDED = "added"


class Nutrient(StrEnum):
    ENERGY_KCAL = "energy_kcal"
    PROTEIN_G = "protein_g"
    CARBOHYDRATE_G = "carbohydrate_g"
    FAT_G = "fat_g"
    FIBER_G = "fiber_g"
    SODIUM_MG = "sodium_mg"


class ReferenceQuantity(Command):
    amount: PositiveDecimal
    unit: ReferenceUnit
    household_description: ShortText | None = None
    household_mass_g: PositiveDecimal | None = None

    @model_validator(mode="after")
    def valid_household_measure(self) -> Self:
        if self.unit is ReferenceUnit.HOUSEHOLD:
            if self.household_description is None or self.household_mass_g is None:
                raise ValueError("a household measure needs a description and a mass in grams")
        elif self.household_description is not None or self.household_mass_g is not None:
            raise ValueError("household details require the household unit")
        return self


class IngredientInput(Command):
    equivalence_version_id: UUID
    quantity: PositiveDecimal = Field(
        description="In the pinned ingredient version's reference unit"
    )
    oil: Oil | None = None


class NutrientInput(Command):
    amount: NonNegativeDecimal | None
    source: ShortText


class EquivalenceDetails(Command):
    name: ShortText
    preparation: ShortText
    reference_quantity: ReferenceQuantity
    scaling: Scaling
    composite_method: CompositeMethod
    source: EquivalenceSource
    source_note: Annotated[str, Field(max_length=4000)] | None = None
    allergen_status: AllergenStatus = AllergenStatus.UNKNOWN
    ingredients: Annotated[list[IngredientInput], Field(max_length=100)] = Field(
        default_factory=list
    )
    nutrients_per_100g: dict[Nutrient, NutrientInput] = Field(default_factory=dict)


type VectorInput = dict[Block | Literal["VEG_C"], NonNegativeDecimal | None]


class EquivalenceInput(EquivalenceDetails):
    blocks: VectorInput | None = None

    @model_validator(mode="after")
    def valid_composition(self) -> Self:
        if self.composite_method is CompositeMethod.RECIPE_INGREDIENTS:
            if not self.ingredients or self.blocks is not None:
                raise ValueError("a recipe needs ingredients and derives its blocks from them")
        elif self.blocks is None or self.ingredients:
            raise ValueError("a direct equivalence needs a block vector and has no ingredients")
        return self


class EquivalenceRevisionInput(EquivalenceInput):
    base_revision: Annotated[int, Field(ge=1)]


class EquivalenceVersionView(EquivalenceDetails):
    id: UUID
    equivalence_id: UUID
    revision: int
    created_at: datetime
    blocks: dict[Block, Decimal | None]


class EquivalenceSummary(BaseModel):
    id: UUID
    archived_at: datetime | None
    current_version_id: UUID
    revision: int
    name: str
    preparation: str
    blocks: dict[Block, Decimal | None]


class EquivalenceVersionSummary(BaseModel):
    id: UUID
    revision: int
    created_at: datetime
    name: str
    preparation: str


class EquivalenceView(BaseModel):
    id: UUID
    archived_at: datetime | None
    current_version: EquivalenceVersionView
