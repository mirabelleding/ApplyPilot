"""Validate configuration without changing user-provided values or exposing secrets."""
from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    field_validator,
    model_validator,
)

DISCOVERY_SOURCES = (
    "jobspy", "workday", "greenhouse", "lever", "ashby", "smartextract",
)
ATS_SOURCES = ("greenhouse", "lever", "ashby")
JOBSPY_SOURCES = ("linkedin", "indeed", "zip_recruiter", "glassdoor", "google", "bayt", "naukri",
                  "bdjobs", "hellowork", "seek")
NonEmpty = Annotated[str, Field(min_length=1)]
Positive = Annotated[int, Field(gt=0)]
Nonnegative = Annotated[int, Field(ge=0)]
Tier = Annotated[int, Field(ge=1, le=3)]


class ConfigError(ValueError):
    """A configuration error safe to display (no input values)."""


class _Model(BaseModel):
    model_config = ConfigDict(extra="allow", strict=True)


class Query(_Model):
    query: NonEmpty
    tier: Tier = 1

    @field_validator("query")
    @classmethod
    def not_blank(cls, value):
        if not value.strip():
            raise ValueError("query must not be blank")

        return value


class Location(_Model):
    location: NonEmpty
    remote: bool = False


class SearchDefaults(_Model):
    country_indeed: str = "USA"
    results_per_site: Positive = 50
    hours_old: Positive = 168


class ScoreWeights(_Model):
    suitability: Annotated[float, Field(ge=0, le=1)] = 0.5
    desirability: Annotated[float, Field(ge=0, le=1)] = 0.5

    @model_validator(mode="after")
    def nonzero(self):
        if self.suitability + self.desirability <= 0:
            raise ValueError("at least one scoring weight must be positive")

        return self


class Scoring(_Model):
    weights: ScoreWeights = Field(default_factory=ScoreWeights)
    candidate_preferences: str = ""


class SearchConfig(_Model):
    queries: list[Query] = Field(default_factory=list)
    locations: list[Location] = Field(default_factory=list)
    sites: list[str] = Field(default_factory=lambda: ["indeed", "linkedin"])
    defaults: SearchDefaults = Field(default_factory=SearchDefaults)
    tiers: list[Tier] | None = None
    location_labels: list[str] | None = None
    location_accept: list[str] = Field(default_factory=list)
    location_reject_non_remote: list[str] = Field(default_factory=list)
    exclude_titles: list[str] = Field(default_factory=list)
    workday_max_tier: Tier = 2
    workday_location_filter: bool = True
    include_remote: bool = True
    ats_sources: list[str] = Field(default_factory=lambda: list(ATS_SOURCES))
    ats_max_tier: Tier = 3
    ats_require_location: bool = True
    ats_remote_countries: list[str] = Field(default_factory=list)
    ats_allow_unscoped_remote: bool = False
    ats_max_post_age_hours: Positive | None = None
    ats_missing_threshold: Positive = 2
    scoring: Scoring = Field(default_factory=Scoring)
    location: dict[str, Any] = Field(default_factory=dict)
    proxy: str | None = None

    @field_validator("sites")
    @classmethod
    def valid_sites(cls, values):
        for value in values:
            if value in ATS_SOURCES:
                raise ValueError(f"{value} belongs under ats_sources, not sites")

            if value not in JOBSPY_SOURCES:
                raise ValueError("unsupported JobSpy source; choose from " + ", ".join(JOBSPY_SOURCES))

        return values

    @field_validator("ats_sources")
    @classmethod
    def valid_ats_sources(cls, values):
        if any(value not in ATS_SOURCES for value in values):
            raise ValueError("ATS sources must be greenhouse, lever or ashby")

        return values


class Personal(_Model):
    full_name: NonEmpty
    email: NonEmpty
    phone: str = ""
    city: str = ""
    country: str = ""


class Compensation(_Model):
    salary_expectation: Nonnegative
    salary_currency: str = "USD"
    salary_range_min: Nonnegative | None = None
    salary_range_max: Nonnegative | None = None

    @model_validator(mode="after")
    def ordered_range(self):
        lo, mid, hi = self.salary_range_min, self.salary_expectation, self.salary_range_max

        if (
            mid < 0
            or (lo is not None and not 0 <= lo <= mid)
            or (hi is not None and hi < mid)
        ):
            raise ValueError("salary expectation must be within the nonnegative salary range")

        return self


class WorkAuthorization(_Model):
    legally_authorized_to_work: bool | None = None
    require_sponsorship: bool | None = None
    work_permit_type: str | None = None


class ProfileConfig(_Model):
    # Older profiles may omit sections not used by their pipeline stages.
    personal: Personal | None = None
    work_authorization: WorkAuthorization | None = None
    compensation: Compensation | None = None
    experience: dict[str, Any] = Field(default_factory=dict)
    skills_boundary: dict[str, list[str]] = Field(default_factory=dict)
    resume_facts: dict[str, Any] = Field(default_factory=dict)
    screening_answers: dict[str, Any] = Field(default_factory=dict)
    education_field_aliases: dict[str, list[str]] = Field(default_factory=dict)
    application_instructions: list[str] = Field(default_factory=list)
    portal_credentials: dict[str, Any] = Field(default_factory=dict)
    consent: dict[str, Any] = Field(default_factory=dict)
    eeo_voluntary: dict[str, Any] = Field(default_factory=dict)
    availability: dict[str, Any] = Field(default_factory=dict)
    employment_preferences: dict[str, Any] = Field(default_factory=dict)


class Employer(_Model):
    name: NonEmpty | None = None
    enabled: bool = True
    region: Literal["global", "eu"] = "global"


class EmployerRegistry(_Model):
    employers: dict[NonEmpty, Employer | None] = Field(default_factory=dict)

    @field_validator("employers")
    @classmethod
    def safe_slugs(cls, value):
        import re

        if any(
            not re.fullmatch(r"[A-Za-z0-9_.-]+", slug) or slug in {".", ".."}
            for slug in value
        ):
            raise ValueError("board slugs must contain only letters, digits, dots, underscores and hyphens")

        return value


class ExecutionSettings(_Model):
    min_score: Annotated[int, Field(ge=0, le=10)] = 7
    max_apply_attempts: Positive = 3
    max_tailor_attempts: Positive = 5
    poll_interval: Positive = 60
    apply_timeout: Positive = 600
    max_tool_calls: Positive = 120
    viewport: Annotated[str, Field(pattern=r"^[1-9]\d*x[1-9]\d*$")] = "1280x900"


def validate_config(data: Any, model: type[BaseModel], label: str) -> dict:
    """Validate only; retain unknown keys, optional fields and original types."""
    try:
        model.model_validate(data)
    except ValidationError as exc:
        # Pydantic's normal error string includes input values, potentially credentials.
        details = []

        for error in exc.errors(
            include_url=False,
            include_input=False,
            include_context=False,
        ):
            loc = ".".join(str(part) for part in error["loc"]) or "root"
            details.append(f"{loc}: {error['msg']}")
        raise ConfigError(f"{label}: " + "; ".join(details)) from None

    return data


def validate_sources(sources: list[str] | None) -> tuple[str, ...]:
    if not sources:
        return DISCOVERY_SOURCES
    invalid = set(sources) - set(DISCOVERY_SOURCES)

    if invalid:
        raise ConfigError("Unknown discovery source. Choose from " + ", ".join(DISCOVERY_SOURCES))

    return tuple(source for source in DISCOVERY_SOURCES if source in sources)
