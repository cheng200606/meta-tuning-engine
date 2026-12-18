"""Offline DB replay and compact evidence export, without dialogue or personal data."""
import hashlib
import importlib
import json
import os
from collections import Counter
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE / 'out'
annotations = HERE / 'retail-calibration-annotations.json'


def main():
    replay = importlib.import_module('export-retail-calibration-review')
    summary = importlib.import_module('summarize-retail-calibration')
    sys.addaudithook(replay.reject_network)
    os.environ.update(LITELLM_LOCAL_MODEL_COST_MAP='True', LITELLM_TELEMETRY='False',
                      TAU2_DATA_DIR=str(ROOT / 'tau2-bench-v2.0.0/data'))
    from loguru import logger
    logger.remove()
    report = summary.summarize(ROOT, json.loads(annotations.read_bytes()))
    entries = []
    for run in report.pop('runs'):
        folder = ROOT / run['run']
        verdict = run.get('language_review')
        if run['status'] == 'scored':
            row, source = replay.replay_archive(folder)
            if source['archive_trace_sha256'] != run['trace_sha256']:
                raise ValueError(folder.name)
            if verdict and verdict.get('evidence') and not any(
                m['role'] == 'assistant' and verdict['evidence'] in (m.get('content') or '') for m in row['messages']
            ):
                raise ValueError('Quote absent: ' + folder.name)
            if run['success'] and (not row['db_success'] or (row['assertions'] and run['language_status'] != 'scored')):
                raise ValueError('Inconsistent score: ' + folder.name)
        run['db_replayed'] = run['status'] == 'scored'
        run['protocol_deviation'] = bool(run['protocol_deviation'])
        if verdict:
            run['language_review'] = {k: verdict[k] for k in ('success', 'disagrees')}
        run['hashes'] = {name: hashlib.sha256((folder / name).read_bytes()).hexdigest()
                         for name in ['config.snapshot.json', 'report.json', 'costs.jsonl'] if (folder / name).exists()}
        if run['run'] in {'retail-calibration-103-long', 'retail-calibration-deepseek-103-seed7-grounded-r2'}:
            journal = [json.loads(s) for s in (folder / 'costs.jsonl').read_bytes().splitlines()]
            uses = [e['usage'] for e in journal if e['type'] == 'usage']
            settled = [e['id'] for e in journal if e['type'] == 'settled']
            if (sum(e['estimatedCnyMicros'] for e in uses) != run['estimated_cny_micros']
                    or len(set(settled)) != run['luna_calls']
                    or len({e['providerRequestId'] for e in uses}) != len(uses)):
                raise ValueError('Ledger mismatch')
            run['agent_responses'] = len(uses)
        entries.append(run)
    report['db_replayed'] = sum(r['db_replayed'] for r in entries)
    report['scored_by_task'] = dict(Counter(r['task_id'] for r in entries if r['db_replayed']))
    report['runs'] = entries
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
