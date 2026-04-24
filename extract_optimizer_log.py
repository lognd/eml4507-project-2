from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
from typing import Any


def safe_float(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def get_param(record: dict[str, Any], name: str) -> float | None:
    params = record.get("parameters")
    if not isinstance(params, dict):
        return None
    return safe_float(params.get(name))


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as f:
        for line_no, line in enumerate(f, start=1):
            line = line.strip()
            if not line:
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                print(f"Skipping malformed JSON line {line_no}")
                continue
            if isinstance(record, dict):
                records.append(record)
    return records


def write_csv(path: Path, rows: list[dict[str, Any]], fieldnames: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def displacement_component(record: dict[str, Any], index: int) -> float | None:
    disp = record.get("load_displacement")
    if isinstance(disp, (list, tuple)) and len(disp) > index:
        return safe_float(disp[index])
    return None


def flatten_iteration_like(record: dict[str, Any]) -> dict[str, Any]:
    max_vm = safe_float(record.get("max_von_mises"))
    return {
        "event": record.get("event"),
        "iteration": record.get("iteration"),
        "accepted": record.get("accepted"),
        "resumed": record.get("resumed"),
        "X1": get_param(record, "X1"),
        "X2": get_param(record, "X2"),
        "X3": get_param(record, "X3"),
        "mass": safe_float(record.get("mass")),
        "weight": safe_float(record.get("weight")),
        "max_von_mises": max_vm,
        "max_von_mises_MPa": max_vm / 100.0 if max_vm is not None else None,
        "cost": safe_float(record.get("cost")),
        "penalty": safe_float(record.get("penalty")),
        "step_size": safe_float(record.get("step_size")),
        "relative_parameter_change": safe_float(record.get("relative_parameter_change")),
        "feasible": record.get("feasible"),
        "u1": displacement_component(record, 0),
        "u2": displacement_component(record, 1),
    }


def flatten_abaqus_call(record: dict[str, Any]) -> dict[str, Any]:
    max_vm = safe_float(record.get("max_von_mises"))
    return {
        "event": record.get("event"),
        "iteration": record.get("iteration"),
        "purpose": record.get("purpose"),
        "parameter": record.get("parameter"),
        "perturbation": safe_float(record.get("perturbation")),
        "X1": get_param(record, "X1"),
        "X2": get_param(record, "X2"),
        "X3": get_param(record, "X3"),
        "mass": safe_float(record.get("mass")),
        "max_von_mises": max_vm,
        "max_von_mises_MPa": max_vm / 100.0 if max_vm is not None else None,
        "feasible": record.get("feasible"),
        "u1": displacement_component(record, 0),
        "u2": displacement_component(record, 1),
    }


def flatten_gradient(record: dict[str, Any]) -> dict[str, Any]:
    grad = record.get("gradient")
    if not isinstance(grad, dict):
        grad = {}
    disp_grad = grad.get("load_displacement")
    if not isinstance(disp_grad, (list, tuple)):
        disp_grad = [None, None]
    dvm = safe_float(grad.get("von_mises"))
    return {
        "event": record.get("event"),
        "iteration": record.get("iteration"),
        "scheme": record.get("scheme"),
        "parameter": record.get("parameter"),
        "base_value": safe_float(record.get("base_value")),
        "epsilon": safe_float(record.get("epsilon")),
        "dmax_von_mises": dvm,
        "dmax_von_mises_MPa": dvm / 100.0 if dvm is not None else None,
        "dmass": safe_float(grad.get("mass")),
        "dvolume": safe_float(grad.get("volume")),
        "du1": safe_float(disp_grad[0]) if len(disp_grad) > 0 else None,
        "du2": safe_float(disp_grad[1]) if len(disp_grad) > 1 else None,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("jsonl", type=Path, help="Path to optimizer .data.jsonl file.")
    parser.add_argument("--out-dir", type=Path, default=Path("extracted_optimizer_data"))
    args = parser.parse_args()

    records = read_jsonl(args.jsonl)
    iterations = [flatten_iteration_like(r) for r in records if r.get("event") == "iteration" and r.get("accepted", True)]
    trials = [flatten_iteration_like(r) for r in records if r.get("event") == "trial"]
    calls = [flatten_abaqus_call(r) for r in records if r.get("event") == "abaqus_call"]
    gradients = [flatten_gradient(r) for r in records if r.get("event") == "gradient"]

    common_fields = ["event", "iteration", "accepted", "resumed", "X1", "X2", "X3", "mass", "weight", "max_von_mises", "max_von_mises_MPa", "cost", "penalty", "step_size", "relative_parameter_change", "feasible", "u1", "u2"]
    call_fields = ["event", "iteration", "purpose", "parameter", "perturbation", "X1", "X2", "X3", "mass", "max_von_mises", "max_von_mises_MPa", "feasible", "u1", "u2"]
    gradient_fields = ["event", "iteration", "scheme", "parameter", "base_value", "epsilon", "dmax_von_mises", "dmax_von_mises_MPa", "dmass", "dvolume", "du1", "du2"]

    write_csv(args.out_dir / "optimizer_iterations.csv", iterations, common_fields)
    write_csv(args.out_dir / "optimizer_trials.csv", trials, common_fields)
    write_csv(args.out_dir / "optimizer_abaqus_calls.csv", calls, call_fields)
    write_csv(args.out_dir / "optimizer_gradients.csv", gradients, gradient_fields)

    print(f"Wrote {len(iterations)} accepted iterations")
    print(f"Wrote {len(trials)} trials")
    print(f"Wrote {len(calls)} Abaqus calls")
    print(f"Wrote {len(gradients)} gradients")
    print(f"Output directory: {args.out_dir.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
