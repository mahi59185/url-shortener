import argparse
import json
import math
from pathlib import Path
from typing import Any

import matplotlib.pyplot as plt

MEASURED_DURATION_SECONDS = 120


def read_summary(path: Path) -> dict[str, Any]:
    with path.open(encoding="utf-8") as summary_file:
        return json.load(summary_file)


def metric_values(summary: dict[str, Any], metric_name: str) -> dict[str, float]:
    try:
        metric = summary["metrics"][metric_name]
    except KeyError as exc:
        raise ValueError(f"{metric_name!r} is missing from the k6 summary.") from exc
    values = metric.get("values", metric)

    parsed: dict[str, float] = {}
    for name, value in values.items():
        if isinstance(value, (int, float)) and math.isfinite(value):
            parsed[name] = float(value)
    return parsed


def run_metrics(path: Path) -> dict[str, float]:
    summary = read_summary(path)
    latency = metric_values(summary, "measured_redirect_latency")
    request_count = metric_values(summary, "measured_redirect_requests")
    error_rate = metric_values(summary, "measured_redirect_error_rate")

    required = {
        "p50_ms": latency.get("med"),
        "p95_ms": latency.get("p(95)"),
        "p99_ms": latency.get("p(99)"),
        "request_count": request_count.get("count"),
        "error_rate": error_rate.get("value"),
    }
    missing = [name for name, value in required.items() if value is None]
    if missing:
        raise ValueError(f"{path} is missing summary values: {', '.join(missing)}.")

    request_total = required["request_count"]
    if request_total <= 0:
        raise ValueError(f"{path} contains no measured redirect requests.")

    return {
        "rps": request_total / MEASURED_DURATION_SECONDS,
        "p50_ms": required["p50_ms"],
        "p95_ms": required["p95_ms"],
        "p99_ms": required["p99_ms"],
        "error_rate_pct": required["error_rate"] * 100,
    }


def write_table(results: dict[str, dict[str, float]], output_path: Path) -> None:
    metrics = [
        ("RPS", "rps", 2, ""),
        ("p50 latency", "p50_ms", 2, " ms"),
        ("p95 latency", "p95_ms", 2, " ms"),
        ("p99 latency", "p99_ms", 2, " ms"),
        ("Unexpected response rate", "error_rate_pct", 3, "%"),
    ]
    lines = [
        "# M8 load-test comparison",
        "",
        "| Metric | With Redis | Without Redis |",
        "| --- | ---: | ---: |",
    ]
    for label, key, precision, suffix in metrics:
        with_redis = results["with-redis"][key]
        without_redis = results["without-redis"][key]
        lines.append(
            f"| {label} | {with_redis:.{precision}f}{suffix} "
            f"| {without_redis:.{precision}f}{suffix} |"
        )
    lines.extend(
        [
            "",
            "The two runs used the same k6 profile and three app replicas. These are "
            "single-laptop measurements: k6, Nginx, the app replicas, PostgreSQL, and Redis "
            "share the machine's CPU and resources, so contention can skew throughput and "
            "latency. See `NOTES.md` for machine details and exact commands.",
            "",
        ]
    )
    output_path.write_text("\n".join(lines), encoding="utf-8")


def write_chart(results: dict[str, dict[str, float]], output_path: Path) -> None:
    labels = ["With Redis", "Without Redis"]
    colors = ["#3973ac", "#d9822b"]
    figure, axes = plt.subplots(1, 3, figsize=(13, 4.5))
    figure.suptitle("M8 redirect load-test comparison")

    latency_metrics = [
        ("p50_ms", "p50"),
        ("p95_ms", "p95"),
        ("p99_ms", "p99"),
    ]
    positions = list(range(len(latency_metrics)))
    width = 0.34
    for run_index, run_name in enumerate(("with-redis", "without-redis")):
        axes[0].bar(
            [position + (run_index - 0.5) * width for position in positions],
            [results[run_name][key] for key, _ in latency_metrics],
            width,
            label=labels[run_index],
            color=colors[run_index],
        )
    axes[0].set_xticks(positions, [label for _, label in latency_metrics])
    axes[0].set_ylabel("Milliseconds")
    axes[0].set_title("Redirect latency")
    axes[0].legend()

    axes[1].bar(
        labels,
        [results[run_name]["rps"] for run_name in ("with-redis", "without-redis")],
        color=colors,
    )
    axes[1].set_ylabel("Requests per second")
    axes[1].set_title("Throughput")

    axes[2].bar(
        labels,
        [
            results[run_name]["error_rate_pct"]
            for run_name in ("with-redis", "without-redis")
        ],
        color=colors,
    )
    axes[2].set_ylabel("Percent")
    axes[2].set_title("Unexpected response rate")

    figure.tight_layout()
    figure.savefig(output_path, dpi=160, bbox_inches="tight")
    plt.close(figure)


def main() -> None:
    parser = argparse.ArgumentParser(description="Compare two M8 k6 summary exports.")
    parser.add_argument("--with-redis", type=Path, required=True)
    parser.add_argument("--without-redis", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()

    args.output_dir.mkdir(parents=True, exist_ok=True)
    results = {
        "with-redis": run_metrics(args.with_redis),
        "without-redis": run_metrics(args.without_redis),
    }
    write_table(results, args.output_dir / "comparison.md")
    write_chart(results, args.output_dir / "comparison.png")
    print(f"Wrote {args.output_dir / 'comparison.md'}")
    print(f"Wrote {args.output_dir / 'comparison.png'}")


if __name__ == "__main__":
    main()
