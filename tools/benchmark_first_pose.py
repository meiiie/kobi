"""Compare the first and second MoveNet responses after a fresh launch, using the same recorded frame."""
import argparse
import json
import os
from pathlib import Path
import socket
import subprocess
import time
from urllib.request import Request, urlopen

import imageio_ffmpeg


def trial(package, pixels):
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0))
        port=sock.getsockname()[1]
    env={k:v for k,v in os.environ.items() if not k.startswith('BABY_')}
    base=f'http://127.0.0.1:{port}'
    server=subprocess.Popen([package/'runtime/node.exe','server.mjs'],cwd=package,env={**env,'PORT':str(port)},
                            creationflags=subprocess.CREATE_NO_WINDOW,stdout=subprocess.DEVNULL)
    try:
        deadline=time.monotonic()+15
        while time.monotonic()<deadline:
            try:
                with urlopen(base+'/api/config',timeout=.3) as res:
                    assert json.load(res)['pose']
                    break
            except OSError:
                time.sleep(.1)
        else:
            raise TimeoutError('Server startup')
        time.sleep(2)
        times,outputs=[],[]
        for _ in range(2):
            request=Request(base+'/api/file-pose',data=pixels,headers={'Content-Type':'application/octet-stream','Origin':base})
            begin=time.perf_counter()
            with urlopen(request,timeout=8) as res:
                points=json.load(res)['points']
            times.append(round(1000*(time.perf_counter()-begin),1))
            assert len(points)==17
            outputs.append(points)
        assert outputs[0]==outputs[1]
        return times, outputs[0]
    finally:
        server.terminate()
        server.wait(timeout=10)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    for arg in ('before','after','video'):
        parser.add_argument(arg,type=Path)
    parser.add_argument('--out',required=True,type=Path)
    args=parser.parse_args()
    frame=subprocess.check_output([imageio_ffmpeg.get_ffmpeg_exe(),'-v','error','-ss','1','-i',str(args.video),
        '-vf','scale=192:192:force_original_aspect_ratio=decrease,pad=192:192:(ow-iw)/2:(oh-ih)/2',
        '-vframes','1','-pix_fmt','rgb24','-f','rawvideo','-'])
    assert len(frame)==192*192*3
    reference=None
    runs={'before':[],'after':[]}
    for mode in ('before','after','after','before','before','after'):
        times,points=trial(getattr(args,mode).resolve(),frame)
        if reference is None: reference=points
        assert points==reference
        runs[mode].append(times)
    args.out.write_text(json.dumps(runs,indent=2))
    print(runs)
