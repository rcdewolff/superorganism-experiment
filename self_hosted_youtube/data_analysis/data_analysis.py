import argparse
import ast
import csv
import re
from bisect import bisect_left
from pathlib import Path
from statistics import mean, pstdev

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt


METRICS = (
    ("cpu_percent", "CPU usage (%)", 1),
    ("bandwidth_bytes_per_second", "Bandwidth (MiB/s)", 1024**2),
    ("cumulative_bytes", "Total bandwidth used (MiB)", 1024**2),
)
RUN_RESULT_FIELDS = {"run", "start", "end", "bytes", "startup_s", "stall_s", "errors"}


def read_server(path):
    rows = []
    with path.open(newline="") as file:
        for row in csv.DictReader(file):
            cpu = ast.literal_eval(row["cpu_percentages"])
            network = ast.literal_eval(row["total_sent_bytes_pernic"])
            rows.append(
                {
                    "time": float(row["time"]),
                    "cpu_percent": 100 - float(cpu["idle"]),
                    "network_bytes": sum(
                        int(interface["bytes_sent"]) + int(interface["bytes_recv"])
                        for interface in network.values()
                    ),
                }
            )
    return rows


def read_marks(path):
    if not path.exists():
        return []
    with path.open(newline="") as file:
        return [
            {"run": row[0], "event": row[1], "time": float(row[2])}
            for row in csv.reader(file)
            if row
        ]


def read_runs(path):
    with path.open(newline="") as file:
        return {row["run"]: row for row in csv.DictReader(file)}


def make_series(rows):
    if not rows:
        raise ValueError("No server samples found for this experiment or run.")

    rows = sorted(rows, key=lambda row: row["time"])
    points = []
    total_bytes = 0
    previous_time = rows[0]["time"]
    previous_bytes = rows[0]["network_bytes"]

    for index, row in enumerate(rows):
        elapsed = row["time"] - rows[0]["time"]
        if index == 0:
            bytes_per_second = 0
        else:
            byte_delta = max(0, row["network_bytes"] - previous_bytes)
            time_delta = row["time"] - previous_time
            total_bytes += byte_delta
            bytes_per_second = byte_delta / time_delta if time_delta > 0 else 0
        points.append(
            {
                "time_seconds": elapsed,
                "cpu_percent": row["cpu_percent"],
                "bandwidth_bytes_per_second": bytes_per_second,
                "cumulative_bytes": total_bytes,
            }
        )
        previous_time = row["time"]
        previous_bytes = row["network_bytes"]
    return points


def write_series(path, points, metadata=None):
    metadata = metadata or {}
    fields = list(metadata) + [
        "time_seconds",
        "cpu_percent",
        "bandwidth_bytes_per_second",
        "cumulative_bytes",
    ]
    with path.open("w", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=fields)
        writer.writeheader()
        for point in points:
            writer.writerow({**metadata, **point})


def save_plots(output_dir, series):
    for metric, label, scale in METRICS:
        figure, axis = plt.subplots()
        for name, points, deviations in series:
            times = [point["time_seconds"] for point in points]
            values = [point[metric] / scale for point in points]
            axis.plot(times, values, label=name)
            if deviations is not None:
                spread = [value / scale for value in deviations[metric]]
                axis.fill_between(
                    times,
                    [value - delta for value, delta in zip(values, spread)],
                    [value + delta for value, delta in zip(values, spread)],
                    alpha=0.2,
                )
        axis.set(xlabel="Time (seconds)", ylabel=label)
        axis.grid(True, alpha=0.3)
        if len(series) > 1 or series[0][0] != "Experiment":
            axis.legend()
        figure.tight_layout()
        figure.savefig(output_dir / f"{metric}.png", dpi=150)
        plt.close(figure)


def interpolate(points, metric, time):
    times = [point["time_seconds"] for point in points]
    index = bisect_left(times, time)
    if index < len(times) and times[index] == time:
        return points[index][metric]
    if index == 0 or index == len(times):
        return None
    left, right = points[index - 1], points[index]
    fraction = (time - left["time_seconds"]) / (
        right["time_seconds"] - left["time_seconds"]
    )
    return left[metric] + fraction * (right[metric] - left[metric])


def aggregate_runs(runs, output_dir):
    output_dir.mkdir(parents=True, exist_ok=True)
    max_time = max(points[-1]["time_seconds"] for _, points, _ in runs)
    times = [float(second) for second in range(int(max_time) + 1)]
    aggregate = []
    deviations = {metric: [] for metric, _, _ in METRICS}

    for time in times:
        point = {"time_seconds": time}
        for metric, _, _ in METRICS:
            values = []
            for _, points, _ in runs:
                value = interpolate(points, metric, time)
                if value is not None:
                    values.append(value)
            point[f"{metric}_mean"] = mean(values) if values else 0
            point[f"{metric}_std"] = pstdev(values) if len(values) > 1 else 0
            deviations[metric].append(point[f"{metric}_std"])
        aggregate.append(point)

    fields = list(aggregate[0])
    with (output_dir / "aggregate.csv").open("w", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=fields)
        writer.writeheader()
        writer.writerows(aggregate)
    mean_points = [
        {
            "time_seconds": row["time_seconds"],
            **{metric: row[f"{metric}_mean"] for metric, _, _ in METRICS},
        }
        for row in aggregate
    ]
    return mean_points, deviations


def group_label(metadata, fields):
    return ", ".join(f"{field}={metadata[field]}" for field in fields) or "All runs"


def slug(value):
    return re.sub(r"[^A-Za-z0-9_-]+", "_", value).strip("_") or "group"


def process_experiments(input_dir, output_dir):
    # Sort experiments chronologically (csv data is appended, so data of later experiments contains earlier experiment data)
    experiment_dirs = sorted(
        (
            path
            for path in input_dir.iterdir()
            if path.is_dir() and (path / "server.csv").exists()
        ),
        key=lambda path: ((path / "server.csv").stat().st_size, path.name),
    )
    runs_by_id = read_runs(input_dir / "runs.csv")
    previous_marks = []
    previous_server_time = None

    for experiment in experiment_dirs:
        server_rows = read_server(experiment / "server.csv")
        if not server_rows:
            raise ValueError(f"No server samples in {experiment / 'server.csv'}")
        marks = read_marks(experiment / "marks.csv")
        # If an experiment contains new run marks, it is a simulated experiment (not manual playing around with server).
        is_manual = not marks or (
            bool(previous_marks) and marks[-1] == previous_marks[-1]
        )
        experiment_output = output_dir / experiment.name
        experiment_output.mkdir(parents=True, exist_ok=True)

        if is_manual:
            # If run is manual, simply create plots for entire experiment.
            selected = [
                row
                for row in server_rows
                if previous_server_time is None or row["time"] > previous_server_time
            ]
            points = make_series(selected)
            write_series(experiment_output / "data.csv", points)
            save_plots(experiment_output, [("Experiment", points, None)])
            print(f"{experiment.name}: extracted manual experiment ({len(points)} samples)")
        else:
            # If run is simulated, aggregate runs with same hyperparameters, several lines in same plot.
            old_marks = {(mark["run"], mark["event"], mark["time"]) for mark in previous_marks}
            added_marks = [
                mark
                for mark in marks
                if (mark["run"], mark["event"], mark["time"]) not in old_marks
            ]
            marks_by_run = {}
            for mark in added_marks:
                marks_by_run.setdefault(mark["run"], {})[mark["event"]] = mark["time"]

            grouped_runs = {}
            for run_id, run_marks in marks_by_run.items():
                if set(run_marks) != {"start", "end"}:
                    raise ValueError(
                        f"Incomplete start/end marks for run {run_id} in {experiment.name}"
                    )
                if run_id not in runs_by_id:
                    raise ValueError(f"Run {run_id} is missing from runs.csv")
                selected = [
                    row
                    for row in server_rows
                    if run_marks["start"] <= row["time"] <= run_marks["end"]
                ]
                points = make_series(selected)
                run_output = experiment_output / "runs" / f"{run_id}.csv"
                run_output.parent.mkdir(parents=True, exist_ok=True)
                write_series(run_output, points, runs_by_id[run_id])

                metadata = runs_by_id[run_id]
                hyperparameters = {
                    key: value
                    for key, value in metadata.items()
                    if key not in RUN_RESULT_FIELDS and key != "mode" # Exclude mode from plots
                }
                key = tuple(hyperparameters.items())
                grouped_runs.setdefault(key, (hyperparameters, []))[1].append(
                    (run_id, points, None)
                )

            plotted_groups = []
            aggregate_dir = experiment_output / "aggregated"
            for metadata, grouped in grouped_runs.values():
                label = group_label(metadata, list(metadata))
                points, deviations = aggregate_runs(
                    grouped, aggregate_dir / slug(label)
                )
                plotted_groups.append((label, points, deviations))
            if plotted_groups:
                save_plots(experiment_output, plotted_groups)
            print(f"{experiment.name}: extracted {len(marks_by_run)} marked runs")

        previous_marks = marks
        previous_server_time = max(row["time"] for row in server_rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    default_input = Path(__file__).parent / "data"
    parser.add_argument("--input-dir", type=Path, default=default_input)
    parser.add_argument("--output-dir", type=Path, default=default_input.parent / "processed_data")
    args = parser.parse_args()
    process_experiments(args.input_dir, args.output_dir)


if __name__ == "__main__":
    main()