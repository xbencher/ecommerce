"""Text fields whose rules mean the same in the API and in its OpenAPI document (ADR 0019).

Pydantic's `StringConstraints(strip_whitespace=True, max_length=...)` trims first and counts
after, while JSON Schema's `maxLength` counts the value as sent: a padded value over the
documented limit was accepted. `Trimmed` checks the maximum on the value as sent, then removes
surrounding whitespace, then checks the minimum length and pattern on what is kept (the schema
says so in each field's description).
"""

from dataclasses import dataclass

from pydantic import GetCoreSchemaHandler, GetJsonSchemaHandler
from pydantic.json_schema import JsonSchemaValue
from pydantic_core import CoreSchema, core_schema

_KEPT = "Surrounding whitespace is removed; the minimum length and pattern apply to the rest."


@dataclass(frozen=True, slots=True)
class Trimmed:
    """`Annotated[str, Trimmed(min_length=1, max_length=120)]`."""

    min_length: int | None = None
    max_length: int | None = None
    pattern: str | None = None
    to_lower: bool = False
    to_upper: bool = False

    def __get_pydantic_core_schema__(
        self, _source: type[object], _handler: GetCoreSchemaHandler
    ) -> CoreSchema:
        as_sent = core_schema.str_schema(max_length=self.max_length)
        kept = core_schema.str_schema(
            strip_whitespace=True,
            min_length=self.min_length,
            pattern=self.pattern,
            to_lower=self.to_lower,
            to_upper=self.to_upper,
        )
        return core_schema.chain_schema([as_sent, kept])

    def __get_pydantic_json_schema__(
        self, schema: CoreSchema, handler: GetJsonSchemaHandler
    ) -> JsonSchemaValue:
        # A chain is documented by its first step (the maximum, as sent); add the rest.
        documented = handler(schema)
        if self.min_length is not None:
            documented["minLength"] = self.min_length
        if self.pattern is not None:
            documented["pattern"] = self.pattern
        if self.min_length is not None or self.pattern is not None:
            documented.setdefault("description", _KEPT)
        return documented
