"""Compare the released Python and native workers on the same original soundtracks."""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import subprocess
import time
from contextlib import ExitStack

import imageio_ffmpeg
import numpy as np
try:
    import psutil
except ImportError:
    psutil = None


def run(legacy, native, folders):
    env = os.environ.copy()
    env['PATH'] = str(legacy / '_internal/openvino/libs') + os.pathsep + env['PATH']
    scores = []
    times = [[], []]
    windows = 0
    changes = 0
    files = 0
    private_ram = [[], []]
    with ExitStack() as stack:
        workers = []
        for exe in (legacy/'kobi-model.exe', native):
            p = subprocess.Popen([exe, legacy/'beats-crying-2s.xml', '--beats-worker'],
                                 stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=env)
            stack.callback(p.wait)
            stack.callback(p.stdin.close)
            workers.append(p)
        for folder in folders:
            for row in json.loads((folder/'manifest.json').read_bytes()):
                file = folder/'clips'/row.get('file', row['id']+'.mp4')
                if hashlib.sha256(file.read_bytes()).hexdigest() != row['sha256']:
                    raise ValueError(f'Video differs from manifest: {row["id"]}')
                audio = subprocess.check_output([imageio_ffmpeg.get_ffmpeg_exe(), '-v','error','-i',str(file),
                                                 '-vn','-ac','1','-ar','16000','-f','s16le','-'])
                files += 1
                for offset in range(0,len(audio)-63999,15360):
                    pcm = audio[offset:offset+64000]
                    pair = [None,None]
                    for index in ((0,1) if windows%2==0 else (1,0)):
                        worker = workers[index]
                        begin = time.perf_counter()
                        worker.stdin.write(pcm)
                        worker.stdin.flush()
                        pair[index] = float(worker.stdout.readline())
                        if not math.isfinite(pair[index]) or not 0 <= pair[index] <= 1:
                            raise ValueError(f'Invalid score from {worker.args[0]} for {row["id"]}')
                        if windows >= 4:
                            times[index].append(1000*(time.perf_counter()-begin))
                    scores.append(abs(pair[0]-pair[1]))
                    changes += any((pair[0]>=value)!=(pair[1]>=value) for value in (.12,.24))
                    windows += 1
                if psutil:
                    for index,worker in enumerate(workers):
                        private_ram[index].append(psutil.Process(worker.pid).memory_full_info().uss/1024**2)
    return dict(files=files, windows=windows, max_score_difference=max(scores), threshold_disagreements=changes,
                python_ms=np.percentile(times[0],[50,95]).tolist(), native_ms=np.percentile(times[1],[50,95]).tolist(),
                median_private_ram_MiB=[float(np.median(samples)) for samples in private_ram] if psutil else None)


if __name__ == '__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('legacy', type=Path)
    parser.add_argument('native', type=Path)
    parser.add_argument('folders',type=Path,nargs='+')
    parser.add_argument('--out',type=Path,required=True)
    args=parser.parse_args()
    result=run(args.legacy.resolve(),args.native.resolve(),args.folders)
    args.out.write_text(json.dumps(result,indent=2))
    print(result)
    if result['threshold_disagreements'] or result['max_score_difference']>1e-5:
        raise SystemExit('The native worker failed score parity')
