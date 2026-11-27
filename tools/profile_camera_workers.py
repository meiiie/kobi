"""Measure the CPU time and private memory of a running, packaged camera server on Windows."""
import argparse
import json
from pathlib import Path
import time

import psutil


def measure(package, seconds):
    binary = (package / 'runtime/node.exe').resolve()
    servers = [p for p in psutil.process_iter(['name','exe'], ad_value=None)
               if p.info['name'] == 'node.exe' and p.info['exe'] and Path(p.info['exe']) == binary]
    if len(servers) != 1:
        raise ValueError('Expected exactly one running server from the specified package')
    processes = {'server': servers[0]}
    flags = {'--worker':'YAMNet','--beats-worker':'BEATs','--face-worker':'YuNet','--pose-worker':'MoveNet'}
    for p in servers[0].children():
        for arg in p.cmdline():
            if arg in flags:
                processes[flags[arg]] = p
    if set(processes) != {'server', *flags.values()}:
        raise ValueError('Start a session with all four models before profiling')

    def cpu(p):
        times = p.cpu_times()
        return times.user + times.system

    before = {name:cpu(p) for name,p in processes.items()}
    start = time.monotonic()
    time.sleep(seconds)
    elapsed = time.monotonic()-start
    results = {name:{'logical_cores':round((cpu(p)-before[name])/elapsed,3),
                     'private_MiB':round(p.memory_full_info().uss/2**20,1)} for name,p in processes.items()}
    return dict(window_s=round(elapsed,2),logical_processors=psutil.cpu_count(),processes=results)


if __name__ == '__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('package',type=Path)
    parser.add_argument('--seconds',type=int,default=60,choices=range(1,3601),metavar='1..3600')
    parser.add_argument('--out',required=True,type=Path)
    args=parser.parse_args()
    result=measure(args.package,args.seconds)
    args.out.write_text(json.dumps(result,indent=2))
    print(result)
