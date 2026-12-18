"""Load and validate feeds.yaml."""

from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

DEFAULT_FEEDS_PATH = Path("feeds.yaml")


class ConfigError(Exception):
    """feeds.yaml is missing, not valid YAML, or doesn't match the schema."""


class Feed(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1)
    url: str = Field(pattern=r"^https?://")


class Category(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(pattern=r"^[a-z0-9][a-z0-9-]*$")
    name: str = Field(min_length=1)
    cap: int = Field(ge=0, description="Max articles from this category per issue")
    optional: bool = False
    feeds: list[Feed] = Field(default_factory=list)


class FeedsConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    global_cap: int = Field(ge=1, description="Max articles per issue across all categories")
    categories: list[Category]

    @model_validator(mode="after")
    def _unique_ids(self) -> "FeedsConfig":
        seen: set[str] = set()
        for cat in self.categories:
            if cat.id in seen:
                raise ValueError(f"duplicate category id: {cat.id}")
            seen.add(cat.id)
        return self


def load_config(path: Path = DEFAULT_FEEDS_PATH) -> FeedsConfig:
    try:
        raw = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError as e:
        raise ConfigError(f"{path}: file not found") from e
    except yaml.YAMLError as e:
        raise ConfigError(f"{path}: invalid YAML: {e}") from e
    try:
        return FeedsConfig.model_validate(raw)
    except ValidationError as e:
        lines = [f"{path}: invalid config"]
        for err in e.errors():
            loc = ".".join(str(p) for p in err["loc"]) or "(root)"
            lines.append(f"  {loc}: {err['msg']}")
        raise ConfigError("\n".join(lines)) from e
