"""Discovery."""

from applypilot_lab.vacancies.discovery.results import summarize

def render_summary(console, results):
    from rich.table import Table
    table = Table(title="Discovery Summary")

    for title in (
        "Source", "New", "Existing", "Errors", "Attempts", "Time", "Status",
    ):
        table.add_column(
            title,
            justify=(
                "right"
                if title in {"New", "Existing", "Errors", "Attempts", "Time"}
                else "left"
            ),
        )
    colors = {
        "ok": "green",
        "partial": "yellow",
        "failed": "red",
        "skipped": "dim",
    }

    for row in results:
        table.add_row(row.source, str(row.new), str(row.existing), str(row.errors), str(row.attempted),
                      f"{row.elapsed:.1f}s", f"[{colors[row.status]}]{row.status}[/]")
    total = summarize(results)
    table.add_section()
    table.add_row("Total", *(
        str(total[key])
        for key in ("new", "existing", "errors", "attempted")
    ),
                  f"{sum(r.elapsed for r in results):.1f}s", total["status"])
    console.print(table)
