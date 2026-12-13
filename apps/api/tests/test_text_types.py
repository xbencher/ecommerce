from typing import Annotated

import pytest
from pydantic import BaseModel, ValidationError

from commerce_api.domain.text import Trimmed


class _Form(BaseModel):
    name: Annotated[str, Trimmed(min_length=1, max_length=10)]
    # The pattern is checked before case is changed (as with StringConstraints).
    code: Annotated[str, Trimmed(max_length=8, pattern=r"^[A-Za-z]{3}$", to_upper=True)]


def test_whitespace_is_removed_before_the_minimum_and_pattern() -> None:
    form = _Form(name="  Silk  ", code=" abc ")
    assert (form.name, form.code) == ("Silk", "ABC")
    with pytest.raises(ValidationError):
        _Form(name="   ", code="ABC")


def test_the_maximum_counts_the_value_as_sent() -> None:
    # Ten characters once trimmed, but twelve as sent: over the documented maxLength.
    with pytest.raises(ValidationError) as refused:
        _Form(name=" abcdefghij ", code="ABC")
    assert refused.value.errors()[0]["type"] == "string_too_long"


def test_the_schema_documents_each_rule() -> None:
    properties = _Form.model_json_schema()["properties"]
    assert properties["name"]["type"] == "string"
    assert (properties["name"]["minLength"], properties["name"]["maxLength"]) == (1, 10)
    assert properties["code"]["pattern"] == r"^[A-Za-z]{3}$"
    assert "whitespace is removed" in properties["name"]["description"]
