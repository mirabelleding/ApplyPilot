"""Pipeline."""
from __future__ import annotations

from typing import Optional

import typer
from rich import get_console

from applypilot_lab.interfaces.cli.bootstrap import _bootstrap

console = get_console()


VALID_STAGES = (
    "discover", "enrich", "score",
    "tailor", "cover", "pdf",
)


def run(
    stages: Optional[list[str]] = typer.Argument(
        None,
        help=(
            "Pipeline stages to run. "
            f"Valid: {', '.join(VALID_STAGES)}, all. "
            "Defaults to 'all' if omitted."
        ),
    ),
    min_score: int = typer.Option(
        7, "--min-score",
        help="Minimum fit score for tailor/cover stages.",
    ),
    workers: int = typer.Option(
        1, "--workers", "-w",
        min=1,
        help="Default enrichment threads; discovery is capped by search configuration.",
    ),
    discovery_workers: Optional[int] = typer.Option(
        None,
        "--discovery-workers",
        min=1,
        help="Override discovery worker count. Request budgets still apply.",
    ),
    enrichment_workers: Optional[int] = typer.Option(
        None,
        "--enrichment-workers",
        min=1,
        help="Override enrichment worker count.",
    ),
    stream: bool = typer.Option(
        False, "--stream",
        help="Run stages concurrently (streaming mode).",
    ),
    source: Optional[list[str]] = typer.Option(
        None, "--source",
        help="Discovery provider; repeat to select multiple.",
    ),
    dry_run: bool = typer.Option(
        False, "--dry-run",
        help="Preview stages without executing.",
    ),
    validation: str = typer.Option(
        "normal",
        "--validation",
        help=(
            "Validation strictness for tailor/cover stages. "
            "strict: banned words = errors, judge must pass. "
            "normal: banned words = warnings only (default, recommended for Gemini free tier). "
            "lenient: banned words ignored, LLM judge skipped (fastest, fewest API calls)."
        ),
    ),
) -> None:
    """Run pipeline stages: discover, enrich, score, tailor, cover, pdf."""
    _bootstrap()

    from applypilot_lab.pipeline.runner import run_pipeline

    stage_list = stages if stages else ["all"]

    # Validate stage names
    for s in stage_list:
        if s != "all" and s not in VALID_STAGES:
            console.print(
                f"[red]Unknown stage:[/red] '{s}'. "
                f"Valid stages: {', '.join(VALID_STAGES)}, all"
            )
            raise typer.Exit(code=1)

    from applypilot_lab.runtime.config import load_search_config
    from applypilot_lab.runtime.config.schemas import ConfigError, validate_sources

    try:
        validate_sources(source)

        if (
            source
            and "discover" not in stage_list
            and "all" not in stage_list
        ):
            raise ConfigError("--source requires the discover stage")
        load_search_config()

    except ConfigError as exc:
        console.print(str(exc), style="red", markup=False)
        raise typer.Exit(code=1) from None

    # Gate AI stages behind Tier 2
    llm_stages = {"score", "tailor", "cover"}

    if any(s in stage_list for s in llm_stages) or "all" in stage_list:
        from applypilot_lab.runtime.config import check_tier
        check_tier(2, "AI scoring/tailoring")

    # Validate the --validation flag value
    valid_modes = ("strict", "normal", "lenient")

    if validation not in valid_modes:
        console.print(
            f"[red]Invalid --validation value:[/red] '{validation}'. "
            f"Choose from: {', '.join(valid_modes)}"
        )
        raise typer.Exit(code=1)

    result = run_pipeline(
        stages=stage_list,
        min_score=min_score,
        dry_run=dry_run,
        stream=stream,
        workers=workers,
        discovery_workers=discovery_workers,
        enrichment_workers=enrichment_workers,
        validation_mode=validation,
        sources=source,
    )

    if result.get("errors"):
        raise typer.Exit(code=1)
