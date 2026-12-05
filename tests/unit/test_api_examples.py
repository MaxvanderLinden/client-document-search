"""Every example in the API docs is valid for the model it documents.

The examples are read from the OpenAPI document, so a new one is checked without a
new test. tests/integration/test_api_examples.py checks that they also work.
"""

from typing import Any

import pytest
from fastapi.routing import APIRoute
from pydantic import BaseModel, TypeAdapter

from client_document_search import schemas
from client_document_search.api import clients, health, search, summaries
from client_document_search.config import Settings
from client_document_search.main import create_app
from tests.fakes import FakeEmbedder

APP = create_app(Settings(), embedder=FakeEmbedder())
OPENAPI: dict[str, Any] = APP.openapi()
COMPONENTS: dict[str, Any] = OPENAPI["components"]["schemas"]
# The app wraps included routers, so their routes are read from the routers themselves.
ROUTES = [
    route
    for router in (clients.router, summaries.router, search.router, health.router)
    for route in router.routes
    if isinstance(route, APIRoute)
]


def _model(name: str) -> type[BaseModel]:
    model = getattr(schemas, name)
    assert issubclass(model, BaseModel)
    return model


SCHEMA_EXAMPLES = [
    pytest.param(name, example, id=f"{name}-{i}")
    for name, schema in COMPONENTS.items()
    for i, example in enumerate(schema.get("examples", []))
]
PROPERTY_EXAMPLES = [
    pytest.param(name, field, example, id=f"{name}.{field}-{i}")
    for name, schema in COMPONENTS.items()
    for field, field_schema in schema.get("properties", {}).items()
    for i, example in enumerate(field_schema.get("examples", []))
]
# Success responses only: their shape is the route's response model.
RESPONSE_EXAMPLES = [
    pytest.param(route.response_model, content["example"], id=f"{route.path}-{status}")
    for route in ROUTES
    for status, response in route.responses.items()
    if int(status) < 300
    for content in [response.get("content", {}).get("application/json", {})]
    if "example" in content
]


@pytest.mark.parametrize(("name", "example"), SCHEMA_EXAMPLES)
def test_schema_example_is_valid(name: str, example: object) -> None:
    _model(name).model_validate(example)


@pytest.mark.parametrize(("name", "field", "example"), PROPERTY_EXAMPLES)
def test_field_example_is_valid(name: str, field: str, example: object) -> None:
    # Placed in the model's own example, so the field is checked in context.
    base = COMPONENTS[name]["examples"][0]

    _model(name).model_validate({**base, field: example})


@pytest.mark.parametrize(("response_model", "example"), RESPONSE_EXAMPLES)
def test_response_example_is_valid(response_model: Any, example: object) -> None:  # noqa: ANN401 - any route's model
    TypeAdapter(response_model).validate_python(example)


def test_routes_cover_every_documented_path() -> None:
    assert {route.path for route in ROUTES} == set(OPENAPI["paths"])


def test_every_kind_of_example_is_found() -> None:
    # Guards the collection above: an empty list would make its test pass vacuously.
    assert SCHEMA_EXAMPLES
    assert PROPERTY_EXAMPLES
    assert RESPONSE_EXAMPLES
