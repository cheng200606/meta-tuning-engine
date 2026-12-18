"""Measure the 18 non-private reports locally. Requires psutil only in the profiling process.

Run after fetching the pinned inputs. The output is informational and intentionally
not used as a pass/fail performance threshold. No original model requests are made.
"""
import json
import os
import platform
from statistics import median
import subprocess
import sys
from tempfile import TemporaryFile
from time import perf_counter

import psutil

from verify_paper import ROOT, result_commands, read, require

SAMPLE_SECONDS = .02
REPEATS = 3
ENGINE = ROOT/'analysis/.venv'/('Scripts/python.exe' if os.name == 'nt' else 'bin/python')


def measure(key, command):
    if command[0] == sys.executable:
        command = [str(ENGINE), *command[1:]]
    peak = samples = processes = 0
    with TemporaryFile() as sink:
        start = perf_counter()
        with subprocess.Popen(command, cwd=ROOT, env={**os.environ, 'PYTHONUTF8':'1'}, stdout=sink) as proc:
            child = psutil.Process(proc.pid)
            while proc.poll() is None:
                try:
                    # A Windows venv launcher can stay alive while its interpreter does all the work.
                    group = [child, *child.children(recursive=True)]
                    rss = 0
                    for p in group:
                        try:
                            rss += p.memory_info().rss
                        except psutil.NoSuchProcess:
                            pass
                    peak = max(peak, rss)
                    processes = max(processes, len(group))
                    samples += 1
                except psutil.NoSuchProcess:
                    break
                try:
                    proc.wait(timeout=SAMPLE_SECONDS)
                except subprocess.TimeoutExpired:
                    pass
            code = proc.wait()
        elapsed = perf_counter()-start
        require(code == 0 and samples > 0, 'Could not measure ' + key)
        sink.seek(0)
        require(json.load(sink) == read(key), 'Output changed: ' + key)
    return dict(report=key, program=command[-1], seconds=round(elapsed, 4), samples=samples,
                largest_process_group=processes, sampled_peak_rss_bytes=peak)


def profile():
    require(ENGINE.is_file(), 'Install the analysis environment first')
    passes = []
    for i in range(REPEATS):
        runs = [measure(key, cmd) for key, cmd in result_commands(True, False).items()]
        passes.append(dict(repetition=i+1, runs=runs, total_seconds=round(sum(v['seconds'] for v in runs),4),
                           largest_sampled_rss_bytes=max(v['sampled_peak_rss_bytes'] for v in runs)))
        print('Verified timing pass', i+1, 'reports', len(runs), file=sys.stderr, flush=True)
    return dict(scope='sequential non-private reports with cached inputs, sum of sampled process-tree RSS',
                system=platform.system(), system_version=platform.version(),
                runtime=subprocess.check_output([str(ENGINE), '--version'], text=True).strip(),
                node=subprocess.check_output(['node','--version'], text=True).strip(), psutil=psutil.__version__,
                logical_cpus=psutil.cpu_count(), visible_gib=round(psutil.virtual_memory().total/2**30, 1),
                target_sample_seconds=SAMPLE_SECONDS, passes=passes,
                median_seconds=median(row['total_seconds'] for row in passes),
                largest_sampled_rss_bytes=max(row['largest_sampled_rss_bytes'] for row in passes))


if __name__ == '__main__':
    print(json.dumps(profile(), indent=2))
