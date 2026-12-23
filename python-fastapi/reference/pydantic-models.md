# Pydantic models, request bodies, settings

Applies to Pydantic 2.14, pydantic-settings 2.16, FastAPI 0.168. A `BaseModel` validates
**input on construction** and nothing else unless configured: defaults, later assignments, and
objects built with `model_construct()` are not checked. `BaseSettings` sets `validate_default=True`,
so its defaults are validated and its field validators run on them; assignments are still
unchecked.

Contents: [What is and is not validated](#what-is-and-is-not-validated) ·
[Type coercion](#type-coercion) · [Partial updates (PATCH)](#partial-updates-patch) ·
[Aliases and naming](#aliases-and-naming) · [Serialization](#serialization) ·
[Request bodies in FastAPI](#request-bodies-in-fastapi) ·
[Forms and parameter models](#forms-and-parameter-models) · [Settings](#settings) ·
[Gotchas](#gotchas)

## What is and is not validated

| Situation | Default behavior |
|---|---|
| Field default (`n: int = "x"`) on a `BaseModel` | not validated; the instance holds `"x"` (`BaseSettings` validates defaults) |
| Default of a FastAPI request parameter (`limit: Annotated[int, Query(ge=1)] = 0`) | not validated: an omitted `limit` is `0`, `?limit=0` is `422` (FastAPI 0.148 to 0.168; 0.146 and 0.147 validated it, `422`) |
| Assignment after creation (`m.n = "x"`) | not validated |
| Unknown input field (`nmae=` instead of `name=`) | silently dropped (`extra="ignore"`) |
| `field_validator` on a field that uses its default (`BaseModel`) | does not run |
| `field_validator` without `return` (`after`, `plain`, `wrap` mode) | the field becomes `None`; in `before` mode the `None` is rejected by the field type unless it is optional |

- Turn these on per model where they matter: `ConfigDict(validate_default=True,
  validate_assignment=True, extra="forbid")`. Use `extra="forbid"` on request models when a
  misspelled optional field must not be ignored.
- Mutable defaults of built-in collections and model instances are safe: `tags: list[str] = []`
  is copied per instance. Pydantic copies **unhashable** defaults only; a default instance of a
  custom class that is hashable (no `__eq__`), or a lock, is shared by all instances. A **call** in
  a default is evaluated once at class definition: `created: datetime = datetime.now(UTC)` gives
  every instance the same timestamp. Use `Field(default_factory=...)` for both cases.
- Field validators run in field definition order, and `info.data` contains only the fields that
  were defined earlier **and** validated successfully. When an earlier field is invalid it is
  simply missing from `info.data`, and `model_validator(mode="after")` does not run at all. Use
  `info.data.get(...)`, or put cross-field rules in an after-validator.
- Only `ValueError`, `AssertionError` and `PydanticCustomError` raised in a validator become a
  `ValidationError`. A `KeyError` from `info.data["x"]` or a `TypeError` from comparing a naive
  with an aware `datetime` escapes as is; in a FastAPI handler that is a `500`, not a `422`.
  Use `AwareDatetime`/`NaiveDatetime` when comparing datetimes (a plain `datetime` field accepts
  both kinds).
- With `validate_assignment=True`, an assignment that fails in a `model_validator(mode="after")`
  raises but leaves the new value on the instance; a failing field validator or a type error
  keeps the old value.

```python
from datetime import UTC, datetime
from typing import Self

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator, model_validator


class Booking(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    starts_at: AwareDatetime
    ends_at: AwareDatetime
    created_at: AwareDatetime = Field(default_factory=lambda: datetime.now(UTC))

    @field_validator("name")
    @classmethod
    def strip_name(cls, value: str) -> str:
        return value.strip()

    @model_validator(mode="after")
    def check_range(self) -> Self:
        if self.ends_at <= self.starts_at:
            raise ValueError("ends_at must be after starts_at")
        return self
```

- When the project uses SQLModel: a `table=True` model does not validate, neither on construction
  nor as a FastAPI body parameter. `Hero(name=1, age="x")`, and `Hero(age=-5)` without the required
  `name`, are accepted; a body `{"age": "x"}` reaches the handler with `200` (sqlmodel 0.0.48, 0.0.50 and 0.0.51).
  `Hero.model_validate(...)` and non-table models do raise. Declare bodies with a non-table model
  (`HeroCreate`) and build the row with `Hero.model_validate(hero_create)`.

## Type coercion

Default (lax) mode converts compatible input. Observed conversions:

| Input | Field | Result |
|---|---|---|
| `"1"` | `int` | `1` |
| `1.0` | `int` | `1` |
| `1.5` | `int` | error |
| `5` | `str` | error |
| `"yes"`, `"off"`, `1` | `bool` | `True`, `False`, `True` |
| `True` | `int` | `1` |
| `0.1` (float) | `Decimal` | `Decimal("0.1")` |

- Where this is not acceptable, use `Field(strict=True)` on the `int`, `float`, `bool` and `str`
  fields concerned. Strict mode also rejects a JSON string for an `int` field.
- FastAPI validates a JSON body in **Python** mode (`json.loads`, then `validate_python`), not
  with `model_validate_json`. A strict `Decimal`, `UUID`, `datetime` or `Enum` field in a request
  model therefore rejects every input (`422`, `is_instance_of`, or `datetime_type` for `datetime`), although the same model accepts the
  same JSON through `model_validate_json`. Do not put `ConfigDict(strict=True)` on request models.
- Path and query parameters always arrive as strings. A strict `int`/`bool` field or model used in
  `Path()`/`Query()` can never be satisfied (`422 int_type` for `?n=1`).

## Partial updates (PATCH)

A model with `None` defaults cannot tell "field omitted" from "field set to null" through
`model_dump()`. Use the set of fields that were sent:

```python
from pydantic import BaseModel


class ItemUpdate(BaseModel):
    name: str | None = None
    price: float | None = None


def changes(update: ItemUpdate) -> dict[str, object]:
    return update.model_dump(exclude_unset=True)


assert changes(ItemUpdate.model_validate({"price": None})) == {"price": None}
assert changes(ItemUpdate.model_validate({})) == {}
```

- `exclude_none=True` is the wrong tool: it drops an explicit `null`, so a client can never clear
  a field.
- `model_copy(update=...)` adds the updated names to `model_fields_set` and does **not** validate
  the new values; unknown keys are accepted too, also with `extra="forbid"`.
- If `null` is not a valid value for a column, reject it in the update model instead of writing it.

### Storing the output of `exclude_unset`

A JSON column or document that stores `model_dump(exclude_unset=True)` holds only the fields that were
sent or assigned, so the model's defaults are part of the stored format. Pydantic 2.14, nothing raises:

- A default collection changed in place (`doc.tags.append("x")` on `tags: list[str] = []`) is not in the
  dump. Assign a new list.
- Changing a default (`retries: int = 3` to `5`, `unit: str = "mm"` to `"cm"`) changes the meaning of
  every stored document that omits the key.
- Renaming a field loses the stored value: the old key is ignored as an unknown one and the new
  field reads as its default. Accept the old key with `AliasChoices` ([below](#aliases-and-naming))
  for as long as such documents exist.
- A version marker with a default (`schema_version: int = 2`) is dropped by the same dump, and a
  document without it reads back as the current version. Add it to the dict after the dump, and
  treat a missing marker as the oldest version.
- Before changing the meaning of a key, use a new name for the new meaning. Dump without
  `exclude_unset` when the document must keep the values it was created with.

## Aliases and naming

- With an alias (or `alias_generator=to_camel`) input is accepted **only** under the alias.
  `Model(first_name="a")` fails with `missing: firstName`. Add `validate_by_name=True` (Pydantic
  2.11+; `populate_by_name=True` still works but is slated for deprecation) to accept both.
- `model_dump()` and `model_dump_json()` use field names unless `by_alias=True` is passed or the
  model sets `serialize_by_alias=True`. FastAPI responses use aliases by default
  (`response_model_by_alias=True`). Code that dumps a model by hand (cache, message, log)
  therefore produces different keys than the API does.
- Validation errors from FastAPI report the **alias** in `loc` (`["body", "firstName"]`) for
  missing and wrong-typed fields; with `validate_by_name=True`/`populate_by_name=True` a
  wrong-typed field is reported under whichever key the client sent, and a missing field still
  under the alias. Tests that assert on `loc` with field names break when an alias generator is
  added.
- Renaming an input field that has a default breaks old clients without an error: the old key is
  ignored and the default is used, with `200` (`422` with `extra="forbid"`). Accept both for a while:
  `full_name: str = Field(default="", validation_alias=AliasChoices("full_name", "name"))`. When both
  keys arrive the first choice wins (`extra="forbid"` answers `422` for the other), output keeps
  the field name, and OpenAPI shows only the first choice. List the field name itself as a choice, or
  set `validate_by_name=True`: without either, `Model(full_name="Kim")` in Python code is ignored too. In a `Header()` parameter or
  model write the choices with hyphens (`AliasChoices("tenant-id", "org")`): underscores are not
  converted there, so `"tenant_id"` never matches the header `tenant-id` (Pydantic 2.14, FastAPI
  0.165 and 0.168).
- Field-level metadata (`alias`, `default`, `deprecated`) inside **one member** of a union is
  ignored: with `page_size: Annotated[int, Field(alias="pageSize")] | None = None` the field has no
  alias, `{"pageSize": 9}` gives `page_size=None`, and dumps use `page_size`. The only signal is an
  `UnsupportedFieldAttributeWarning` when the class is defined; constraints (`gt=0`) in the same
  place still apply. Put `Annotated` around the whole union:
  `Annotated[int | None, Field(alias="pageSize")] = None` (Pydantic 2.14).

## Serialization

- `model_dump()` returns Python objects (`datetime`, `Decimal`, `UUID`, `Enum`); `json.dumps` on it
  fails. Use `model_dump(mode="json")` or `model_dump_json()`.
- JSON output: `Decimal` becomes a string (`"1.10"`), enums their value, UTC datetimes ISO 8601
  with `Z` and other offsets as `+09:00`, naive datetimes ISO 8601 **without offset** (clients
  guess the zone). `NaN` and infinity become `null` in `model_dump_json()` and in a FastAPI
  response with a declared response model; `model_dump(mode="json")` keeps the `nan` float, and a
  `JSONResponse` or plain dict fails with `500`. The `null` needs the default response class: the
  same route answers `500` when it sets `response_class=JSONResponse` or the application sets
  `default_response_class=JSONResponse` (FastAPI 0.168). To refuse non-finite values use
  `Field(allow_inf_nan=False)`; it acts on validation, so a returned instance built without
  validation still sends `null`.
- A handler that returns a plain `dict` without a response model goes through
  `jsonable_encoder`: a `Decimal` is silently converted to a **float** (`1.10` becomes `1.1`),
  UTC datetimes get `+00:00` instead of `Z`, `NaN`/infinity fail with `500`, and an arbitrary
  object is **not** rejected: the encoder falls back to `dict(obj)` and then `vars(obj)`, so an
  object with a `__dict__` is sent as all of its attributes, private ones included. Only objects
  without `__dict__` (`__slots__`, `object()`) or with an unencodable attribute fail with `500`.
  Declare a response model so the encoding is the same everywhere.
- A field typed as a base model that holds a subclass instance is dumped as the **base**:
  `Owner(pet=Dog(name="rex", barks=True)).model_dump()` gives `{"pet": {"name": "rex"}}`, and so do
  `model_dump_json()`, a FastAPI response and a `list[Animal]` response, although `owner.pet` is
  still a `Dog`. Input does the same: a dict with `barks` validates as `Animal` and drops it. Keep
  the subclass fields with a discriminated union of the concrete models (input too), a generic
  model (`class Owner[P: Animal](BaseModel)` with `pet: P`, built as `Owner(pet=dog)`;
  `Owner[Animal](pet=dog)` dumps the base again), `SerializeAsAny[Animal]` on the field,
  or `ConfigDict(polymorphic_serialization=True)` on the base; `model_dump(serialize_as_any=True)`
  fixes one call only (Pydantic 2.14, FastAPI 0.168).
- `SecretStr` is masked in `repr`, `str`, `model_dump(mode="json")` and `model_dump_json()`
  (`"**********"`); `model_dump()` in Python mode returns the `SecretStr` object itself, which
  `json.dumps` cannot encode. An empty secret dumps as `""`, not as the mask. Reading the value
  takes `.get_secret_value()`. A response model with a `SecretStr` field sends the mask.
- A `@field_serializer("*")` on a shared base model (as popular guides suggest for one datetime
  format) whose return annotation is `Any` or `object` erases the types in `/openapi.json`: each
  field becomes `{"title": ...}`, a nested model `{}`. Without a return annotation the schema keeps
  the field types (Pydantic 2.13 and 2.14); `-> str` types every field as a string. It formats the
  fields of models that inherit the base; datetimes in lists and dicts, and
  in nested models that do not inherit the base, keep the default format, so one body mixes both.
  Normalize with a type alias instead. The alias below keeps `date-time` in the schema, applies
  inside lists, and sends UTC as `Z`; a `PlainSerializer(..., return_type=str)` alias also keeps
  the type but drops `format: date-time` (FastAPI 0.168). The alias acts on validation only
  (`model_construct()` skips it) and rejects naive datetimes: returning a model built from one is
  a `500`, and naive input is a `422` (`timezone_aware`).

```python
from datetime import UTC, datetime
from typing import Annotated

from pydantic import AfterValidator, AwareDatetime, BaseModel


def _to_utc(value: datetime) -> datetime:
    return value.astimezone(UTC)


UtcDatetime = Annotated[AwareDatetime, AfterValidator(_to_utc)]


class Event(BaseModel):
    at: UtcDatetime
```

## Request bodies in FastAPI

| Signature | Expected JSON body |
|---|---|
| `item: Item` | `{"name": "a"}` |
| `item: Item, user: User` | `{"item": {...}, "user": {...}}` |
| `item: Annotated[Item, Body(embed=True)]` | `{"item": {"name": "a"}}` |
| `item: Item, note: str` | body `{"name": "a"}`, `note` is a **query** parameter |

- Adding a second body model to a handler changes the contract of the first one: the flat body
  that worked before now fails with `422`.
- A scalar parameter next to a body model is a query parameter. `Annotated[str, Body()]` puts it
  into the body, and then the body is keyed: `{"item": {...}, "note": "n"}`. As the **only** body
  parameter, `Annotated[str, Body()]` expects a bare JSON string (`"n"`), not `{"note": "n"}`.
- An explicit JSON `null` for a body parameter that has a default but is not nullable is a `422`
  (`int_type`), not the default: `n: Annotated[int, Body(embed=True)] = 5` answers `{"n": null}`
  with `422` and `{}` with `n=5` (FastAPI 0.155 and 0.168). On 0.146 to 0.150 the `null` fell back to
  the default, also for `int | None`. Declare `int | None` where clients send `null`.
- `Annotated[Item, Query()]` reads a model from the query string. From FastAPI 0.160, a model with
  `extra="forbid"` also rejects the other query parameters the same handler declares: with
  `page: int = 1` next to the model, `?limit=1&page=2` answers `422 extra_forbidden` at
  `loc: ["query", "page"]` (`200` on 0.159; `422` on 0.160 to 0.168). Put every query parameter of
  the handler on the model, or leave the model at `extra="ignore"`.
- A `Header()` model with `extra="forbid"` rejects with `422 extra_forbidden` any request that
  carries a header the model does not declare, and real clients always send some: `host`,
  `connection`, `user-agent` and `accept` count as extra fields (FastAPI 0.143 and 0.168, real
  uvicorn; a raw request with only the declared `Host` got `200`, adding `User-Agent`, `Accept` or
  `Connection` got `422`, and curl got `422`). A `Cookie()` model with
  `extra="forbid"` answers `422` as soon as the client sends any other cookie (0.159 to 0.168).
  Leave header and cookie models at the default `extra="ignore"`.
- A JSON body is parsed only when the request has a JSON content type (`application/json`, any
  `application/*+json`). With no `Content-Type`, `text/plain` or `text/json`, the request fails
  with `422` (`model_attributes_type`, "Input should be a valid dictionary or object to extract
  fields from"), which looks like a validation problem of the payload (FastAPI 0.168).
- JSON literals `NaN`, `Infinity` or `1e999` sent by a client for a field that rejects them (an
  `int`, a `str`) crash the `422` handler itself (the error's `input` is not JSON-serializable): the client gets `500`.

## Forms and parameter models

- In form data (`Form()` parameters or a model declared with `Form()`), an **empty** value
  (`name=`) counts as missing: a required `str` answers `422 missing` (urlencoded and multipart
  alike), a field with a default gets the default and is left out of `model_fields_set` (a
  `str | None` is `None` only when `None` is its default; without a default it is `422 missing`). Empty strings inside a `list[str]` field are kept (`tags=&tags=a`
  gives `["", "a"]`) (FastAPI 0.150 and 0.168; 0.147 kept `""` in a form model).
- A browser sends nothing for an unchecked checkbox. A form `bool` without a default is then a
  `422`, and `bool = True` can never be switched off: unchecked and checked both arrive as `True`.
  Declare checkboxes `bool = False` (FastAPI 0.162 and 0.168). FastAPI 0.147, 0.150, 0.155 and
  0.161 turned every omitted form `bool` into `False` instead, required ones and those defaulting
  to `True` or `None` included; 0.146 and 0.162 apply the default.
- Form parsing has its own size and count limits, separate from `max_body_size`
  ([security](security.md#other-headers-and-hosts)).
- An optional parameter model, `filters: Annotated[Filters | None, Query()] = None`, is `None`
  when the request carries none of its fields; one field sent makes the others required
  (`?status=a` is `422 missing` for `limit`). An optional `Header()` model with `extra="allow"` is
  never `None`: every request has headers (`host`, `user-agent`), and they all land in it; without
  `extra="allow"` it is `None` until one of its fields is sent (FastAPI 0.161 and 0.168. On
  0.146 to 0.155 an optional query model fails with `AssertionError` where the route is declared, and an optional
  `Header()` model is accepted but stays `None` even when its header is sent).
- Two parameter models of one handler that declare the same field name both read it, each with its
  own type: `?limit=5` gives `5` to an `int` field and `"5"` to a `str` field, and `?limit=x` fails
  only the `int` one (FastAPI 0.161 and 0.168).

## Settings

```python
from functools import lru_cache

from pydantic import BaseModel, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Pool(BaseModel):
    size: int = 5
    enabled: bool = False


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="APP_", env_nested_delimiter="__", env_file=".env", extra="ignore"
    )

    database_url: SecretStr
    allowed_hosts: list[str] = []
    pool: Pool = Pool()
    debug: bool = False


@lru_cache
def get_settings() -> Settings:
    return Settings()
```

- Priority, highest first: constructor arguments, environment variables, `env_file`, defaults.
- Environment variable names are matched case-insensitively and need the prefix, except fields
  with an explicit `alias`/`validation_alias`: those are read under the bare alias (`MODE`),
  and `APP_MODE` is silently ignored. A misspelled variable (`APP_DATABSE_URL`) is ignored and
  the default is used; only required fields without a default fail at startup. Give settings
  that must be configured **no default**.
- Complex fields are parsed as JSON: `APP_ALLOWED_HOSTS=a,b` raises `SettingsError`;
  `APP_ALLOWED_HOSTS=["a","b"]` works. A `mode="before"` validator that splits on commas does not
  help (as popular guides suggest): the JSON decoding fails before it runs. Mark the field
  `NoDecode` to pass the raw string to the validator; the field then no longer accepts JSON: a
  JSON list is split on its commas (`["a","b"]` becomes `'["a"'` and `'"b"]'`) (pydantic-settings
  2.16).

```python
from typing import Annotated

from pydantic import field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="APP_")

    allowed_hosts: Annotated[list[str], NoDecode] = []

    @field_validator("allowed_hosts", mode="before")
    @classmethod
    def split_csv(cls, value: object) -> object:
        if isinstance(value, str):
            return [part.strip() for part in value.split(",") if part.strip()]
        return value
```

- `HttpUrl` and `AnyUrl` give a bare host the path `/`: `https://api.example.com` becomes
  `https://api.example.com/`, so `f"{settings.api_url}/v1/items"` requests `//v1/items`, which a
  FastAPI upstream answers `404`. A URL with a path (`.../base`) gets no slash, so the same
  f-string works there. Pass the URL as `httpx.AsyncClient(base_url=str(url))` and request
  relative paths; `"/v1/items"` and `"v1/items"` both resolved correctly for both URL shapes
  (httpx 0.28 and 0.29, httpx2 2.18).
- Nested models are filled through the delimiter: `APP_POOL__SIZE=9`. A nested variable replaces
  the **whole** default object, not one field: with `pool: Pool = Pool(enabled=True)`,
  `APP_POOL__SIZE=9` yields `Pool(size=9, enabled=False)`. Set
  `nested_model_default_partial_update=True` to merge into the default instance.
- Nested models are `BaseModel`s, not `BaseSettings`: a `BaseSettings` default
  (`pool: PoolSettings = PoolSettings()`) is instantiated at class definition, so it reads the
  environment at import time with its own `env_prefix`, fails at import when it has a required
  field the environment does not supply, and never sees variables set later. The parent's
  delimiter form (`APP_POOL__SIZE`) still overrides it at `Settings()` time.
- A missing `env_file` is ignored without a message.
- `BaseSettings` defaults to `extra="forbid"`, which applies to constructor arguments and to
  `env_file` keys: any other key in the file, also one without the prefix, raises
  `extra_forbidden`. Environment variables that match no field (`APP_NOT_A_FIELD`) are ignored in
  every mode. Shared `.env` files need `extra="ignore"`.
- "No default" catches a missing variable, not an empty one: `APP_DATABASE_URL=` satisfies a
  required `SecretStr`/`str` field with an empty string. Add `min_length=1` where empty is wrong.
- A shipped `.env.example` with blank values (`CORS_ALLOW_ORIGINS=`, `MONGO_URL=`) is read as empty strings
  once copied to `.env`: a complex field (`list[str]`) raises `SettingsError` at startup, a
  `SecretStr | None` becomes `SecretStr('')` and the code builds a client from `""`, and a required
  password counts as set. `SettingsConfigDict(env_ignore_empty=True)` makes blank values count as unset
  (pydantic-settings 2.16).
- `Settings()` reads the environment at the moment it is called. A module-level
  `settings = Settings()` runs at import time, before test fixtures can set anything. Expose a
  function and inject it as a dependency ([testing](testing.md#dependency-overrides)).

## Gotchas

- Agent gives a `BaseModel` field an invalid default or assigns after creation - neither is validated (`BaseSettings` validates defaults, not assignments).
- Agent writes a `field_validator` that forgets `return` - the field silently becomes `None` (a `before` validator fails with `int_type` instead).
- Agent gives a settings field an `alias` and sets the prefixed variable - ignored; the alias is read without the prefix.
- Agent returns a model instance built with `model_construct()` - response-model constraints such as `allow_inf_nan=False` are not applied.
- Agent reads `info.data["other"]` in a field validator - `KeyError` when `other` was invalid or is defined later.
- Agent uses `datetime.now()` as a default - one timestamp for all instances; use `default_factory`.
- Agent applies a PATCH with `model_dump()` or `exclude_none=True` - omitted fields overwrite data, or explicit nulls are lost; use `exclude_unset=True`.
- Agent updates with `model_copy(update=...)` - the new values are not validated.
- Agent relies on a typo in a request field being rejected - unknown fields are ignored unless `extra="forbid"`.
- Agent ships a `.env.example` with blank values and no `env_ignore_empty=True` - copying it crashes startup on the first complex field, or silently satisfies a required secret.
- Agent accepts money or flags in lax mode - `"1"`, `1.0`, `"yes"` and floats are converted.
- Agent sets `ConfigDict(strict=True)` on a request model with `Decimal`/`UUID`/`datetime` fields, or uses a strict field in `Query()` - every request fails with `422`.
- Agent asserts `loc == ["body", "first_name"]` in tests of an aliased model - `loc` carries the alias.
- Agent returns a plain dict with a `Decimal` - it arrives as a float with the scale lost.
- Agent writes `json.dumps(model.model_dump())` for a model with `SecretStr` or `datetime` - `TypeError`; use `model_dump_json()`.
- Agent adds an alias generator and constructs the model by field name - fails without `validate_by_name=True`.
- Agent renames an input field that has a default - old clients get `200` and the default; accept the old key with `AliasChoices`.
- Agent stores `model_dump(exclude_unset=True)` and later changes a default or a field name - stored documents silently change meaning; a defaulted version field is not in them either.
- Agent compares two `datetime` fields in a validator - `TypeError` (naive vs aware) escapes as `500`; use `AwareDatetime`.
- Agent exports a required setting as an empty string - accepted; add `min_length=1`.
- Agent writes `model_dump()` output to a cache or message - field names, not aliases, and not JSON-safe types.
- Agent returns naive datetimes - serialized without offset.
- Agent adds a second body model or a scalar parameter to a handler - the body contract changes, or the scalar becomes a query parameter.
- Agent puts `extra="forbid"` on a `Query()` model and keeps another query parameter on the handler - from FastAPI 0.160 every request that sends that parameter is `422 extra_forbidden`.
- Agent puts `extra="forbid"` on a `Header()` or `Cookie()` model - any undeclared header (real clients send `User-Agent`, `Accept`) or any unrelated cookie gets `422`.
- Agent debugs a `422` "valid dictionary" error in the payload - the request lacks a JSON content type.
- Agent sets `APP_ALLOWED_HOSTS=a,b` - lists are parsed as JSON.
- Agent gives a required setting a placeholder default - a misspelled variable goes unnoticed.
- Agent adds `env_file` to settings that share a `.env` with other tools - `extra_forbidden` at startup.
- Agent customises a nested model's default and sets one nested variable - the other customised values revert to the nested model's defaults.
- Agent puts a `SecretStr` field in a response model - the client receives the mask.
- Agent sets `response_class=JSONResponse` or `default_response_class=JSONResponse` where a response model can hold `NaN` or infinity - `500` instead of `null`.
- Agent adds a wildcard `field_serializer("*")` annotated `-> Any` to a shared base model (as popular guides suggest) - every response field loses its OpenAPI type, and datetimes in lists, dicts or nested models outside the base keep the old format.
- Agent splits a comma-separated setting in a `mode="before"` validator without `NoDecode` - startup fails with `SettingsError`.
- Agent appends paths to an `HttpUrl` setting with an f-string - a bare host gains a `/`; the request goes to `//path` and gets `404`.
- Agent uses a SQLModel `table=True` model as a request body or builds one from unvalidated data - nothing is validated; wrong types and missing required fields pass silently.
- Agent stores a subclass instance in a field or list typed as the base model - `model_dump()`, `model_dump_json()` and the response drop the subclass fields; use a discriminated union, `SerializeAsAny` or `polymorphic_serialization=True`.
- Agent writes `Annotated[int, Field(alias="x")] | None` - the alias (or default, or `deprecated`) is ignored with only a warning at class definition; wrap the whole union.
- Agent gives a request parameter a default that breaks its own constraint (`Query(ge=1)] = 0`) - the default is used unchecked (FastAPI 0.148 to 0.168).
- Agent expects a JSON `null` to fall back to a body parameter's default - `422` unless the type allows `None` (FastAPI 0.155 to 0.168).
- Agent declares a form checkbox as `bool = True` - an unchecked box sends nothing, so the value is always `True`; declare `bool = False`.
- Agent expects an empty form field to arrive as `""` - it counts as missing: a required field fails with `422`, a default applies.
- Agent makes a query parameter model optional and expects partial input to pass - one field sent makes all its required fields required.

## Official sources

- [Pydantic: Models](https://docs.pydantic.dev/latest/concepts/models/)
- [Pydantic: Validators](https://docs.pydantic.dev/latest/concepts/validators/)
- [Pydantic: Conversion table](https://docs.pydantic.dev/latest/concepts/conversion_table/)
- [Pydantic: Serialization](https://docs.pydantic.dev/latest/concepts/serialization/)
- [Pydantic Settings](https://docs.pydantic.dev/latest/concepts/pydantic_settings/)
- [FastAPI: Body - multiple parameters](https://fastapi.tiangolo.com/tutorial/body-multiple-params/)
