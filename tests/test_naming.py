from __future__ import annotations

import pytest

from crawler import camel_to_snake
from crawler import convert_case
from crawler import snake_to_camel


@pytest.mark.parametrize(
    ("camel", "snake"),
    [
        ("userId", "user_id"),
        ("HTTPResponseCode", "http_response_code"),
        ("getHTTP2Url", "get_http2_url"),
        ("version2Name", "version2_name"),
        ("_privateValue", "_private_value"),
        ("__init__", "__init__"),
        ("already_snake", "already_snake"),
        ("", ""),
    ],
)
def test_camel_to_snake(camel: str, snake: str) -> None:
    assert camel_to_snake(camel) == snake


@pytest.mark.parametrize(
    ("snake", "camel"),
    [
        ("user_id", "userId"),
        ("http_response_code", "httpResponseCode"),
        ("_private_name", "_privateName"),
        ("my file-name", "myFileName"),
        ("alreadyCamel", "alreadyCamel"),
        ("___", "___"),
    ],
)
def test_snake_to_camel(snake: str, camel: str) -> None:
    assert snake_to_camel(snake) == camel


def test_snake_to_camel_can_capitalize_the_first_word() -> None:
    assert snake_to_camel("user_id", upper_first=True) == "UserId"


@pytest.mark.parametrize("name", ["user_id", "http_response_code", "_private_name"])
def test_conversions_round_trip(name: str) -> None:
    assert camel_to_snake(snake_to_camel(name)) == name


def test_convert_case_rejects_unknown_cases() -> None:
    with pytest.raises(ValueError, match="case"):
        # The value is invalid on purpose.
        convert_case("name", "kebab")  # type: ignore[arg-type]
