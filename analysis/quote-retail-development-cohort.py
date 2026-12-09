"""Quote a balanced initial Retail development cohort against the current local budget."""

import argparse
import hashlib
import json
from pathlib import Path
import runpy


ROOT = Path(__file__).resolve().parents[1]


def quote(out_root, tasks):
    calibration = runpy.run_path(str(ROOT / "analysis/run-retail-deepseek-calibration.py"))
    split_bytes = (ROOT / "configs/retail-calibration-split.json").read_bytes().replace(b"\r\n", b"\n")
    split = json.loads(split_bytes)
    development = {task["task_id"]: task["family"] for task in split["development"]}
    if len(tasks) < 2 or len(set(tasks)) != len(tasks) or any(task not in development for task in tasks):
        raise ValueError("Choose at least two distinct tasks from the fixed development split")
    if len({development[task] for task in tasks}) != len(tasks):
        raise ValueError("The initial cohort must cover distinct task families")

    exposure = calibration["calibration_exposure"]
    reservations = exposure(out_root)
    usage_ceiling = exposure(out_root, use_deepseek_cny_usage=True)
    agent_attempts = 16
    simulator_attempts = calibration["MAX_SIMULATOR_ATTEMPTS"]
    per_deepseek = agent_attempts * calibration["AGENT_REQUEST_CAP"]
    configurations = ("concise-p1", "concise-p3", "step_by_step-p1", "step_by_step-p3", "constrained-p1", "constrained-p3")
    worklist = [
        {"base": base, "task_id": task, "family": development[task], "config_id": configuration}
        for task in tasks for configuration in configurations for base in calibration["MODELS"]
    ]
    # Qwen inference is conditional on the worker's fresh public zero-tariff and account-model checks.
    maximum_api_cny_micros = len(tasks) * len(configurations) * per_deepseek
    cap = 100_000_000
    return {
        "mode": "readonly_quota_scenario",
        "split_sha256_lf": hashlib.sha256(split_bytes).hexdigest(),
        "development_worklist": worklist,
        "agent_attempts_limit_per_episode": agent_attempts,
        "luna_calls_upper_bound_for_initial_only": len(worklist) * (simulator_attempts + 1),
        "qwen_requires_verified_zero_rates": True,
        "deepseek_usage_ceiling_requires_verified_cny_account": True,
        "agent_cost_cap_cny_micros": cap,
        "prior_cny_reservations_or_settlements": reservations,
        "prior_uncached_peak_usage_ceiling_cny_micros": usage_ceiling,
        "deepseek_episode_full_reservation_cny_micros": per_deepseek,
        "additional_deepseek_episodes_with_full_reservation_now": max(0, cap - usage_ceiling) // per_deepseek,
        "initial_cohort_full_wire_reservations_cny_micros": maximum_api_cny_micros,
        "initial_cohort_fits_without_releasing_usage_reservations": usage_ceiling + maximum_api_cny_micros <= cap,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("journals", type=Path)
    parser.add_argument("development_tasks", nargs="+")
    args = parser.parse_args()
    if not args.journals.is_dir():
        parser.error("The journal directory does not exist")
    print(json.dumps(quote(args.journals, args.development_tasks), indent=2))
