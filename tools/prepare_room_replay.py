"""Build a continuous camera load test from two original DEMAND room recordings."""
import argparse
import hashlib
import io
import json
from pathlib import Path
import subprocess
import wave
from zipfile import ZipFile

import imageio_ffmpeg


def prepare(demand, picture, out):
    clips = out/'clips'
    clips.mkdir(parents=True, exist_ok=True)
    pcm = bytearray()
    for room in ('DKITCHEN', 'DLIVING'):
        with ZipFile(demand/(room+'_16k.zip')) as archive, wave.open(io.BytesIO(archive.read(room+'/ch01.wav'))) as audio:
            assert (audio.getframerate(),audio.getnchannels(),audio.getsampwidth())==(16000,1,2)
            pcm.extend(audio.readframes(audio.getnframes()))
    path = clips/'rooms.mp4'
    subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(),'-hide_banner','-loglevel','error','-y',
        '-stream_loop','-1','-i',str(picture),'-f','s16le','-ar','16000','-ac','1','-i','pipe:0',
        '-map','0:v:0','-map','1:a:0','-c:v','copy','-c:a','aac','-t',str(len(pcm)/32000),
        '-movflags','+faststart',str(path)],input=pcm,check=True)
    manifest=[dict(id='rooms',file=path.name,label='kitchen and living room recordings',split='room',
                   audio=True,duration_hint=len(pcm)/32000,sha256=hashlib.sha256(path.read_bytes()).hexdigest())]
    (out/'manifest.json').write_text(json.dumps(manifest,indent=2))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ('demand','picture','out'):
        parser.add_argument(name,type=Path)
    args=parser.parse_args()
    prepare(args.demand,args.picture,args.out)
