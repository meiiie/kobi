"""Evaluate face localization on the official InfAnFace test split and PINTO roll on matched head crops."""
import argparse
from collections import Counter, defaultdict
import csv
import hashlib
import json
from pathlib import Path
import time

import numpy as np
import openvino as ov
from ai_edge_litert.interpreter import Interpreter
from PIL import Image

from face_yunet import YuNet, SIZE, suppress

YOLO = 'yolov9_t_wholebody34_0100_1x3x640x640.onnx'
PINTO = 'hfhpe_yawnet_1x3x64x64_float32.webgpu.tflite'


def letterbox(im):
    w, h = im.size
    scale = SIZE / max(w, h)
    fit = im.resize((max(1, round(w*scale)), max(1, round(h*scale))), Image.Resampling.BILINEAR)
    dx, dy = (SIZE-fit.width)//2, (SIZE-fit.height)//2
    canvas = Image.new('RGB', (SIZE, SIZE))
    canvas.paste(fit, (dx,dy))
    return np.asarray(canvas), np.array([dx,dy,dx,dy]), np.array([fit.width,fit.height]*2)


def overlap(a, b):
    wh = np.maximum(0, np.minimum(a[2:], b[2:]) - np.maximum(a[:2], b[:2]))
    area = np.prod(wh)
    return area / (np.prod(a[2:]-a[:2]) + np.prod(b[2:]-b[:2]) - area + 1e-12)


def boxes_for_class(raw, label):
    scores = raw[:,4+label]
    keep = scores >= .35
    c, hw = raw[keep,:2]/640, raw[keep,2:4]/1280
    return suppress(np.column_stack((np.clip(c-hw,0,1),np.clip(c+hw,0,1),scores[keep])))


def head_crop(im, box):
    pixels = np.array(box[:4])*np.array(im.size*2)
    side = max(pixels[2:]-pixels[:2])*1.10
    center = (pixels[:2]+pixels[2:])*.5
    # Replicate borders and use bilinear interpolation at output pixel centers.
    axes = [np.clip(c + (np.arange(64)+.5-32)*side/64 - .5,0,limit-1) for c,limit in zip(center,im.size)]
    x,y = axes
    x0,y0 = x.astype(int),y.astype(int)
    dx,dy = (x-x0)[None,:,None],(y-y0)[:,None,None]
    a = np.asarray(im)
    def gather(ix,iy):
        return a[np.minimum(iy,im.height-1)[:,None],np.minimum(ix,im.width-1)]
    img = ((1-dy)*((1-dx)*gather(x0,y0)+dx*gather(x0+1,y0))
           + dy*((1-dx)*gather(x0,y0+1)+dx*gather(x0+1,y0+1)))
    return (img.astype(np.float32)/127.5-1)[None]


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('folder', type=Path, help='labels.csv, images, pinned model files')
    p.add_argument('--out', type=Path, required=True)
    args = p.parse_args()
    folder = args.folder
    for name, sha in [('labels.csv','aea28b6543b978e70cba349092fbda074a81109e8d7c37b2e00a05fb476ef46f'),
                      (YOLO,'7dd9b514426b33423ffbc4e22fb6127f2145686441f2c398170585363c009575'),
                      (PINTO,'fa2065a32d4ebe3bd1604373c75bd570aee81b8316371cd02dff1ce0c8a8a9c2')]:
        if hashlib.sha256((folder/name).read_bytes()).hexdigest()!=sha:
            raise ValueError(name)
    net = YuNet(folder/'yunet.onnx')
    yolo = ov.Core().compile_model(str(folder/YOLO),'CPU',{'INFERENCE_NUM_THREADS':2,'INFERENCE_PRECISION_HINT':'f32'})
    pose = Interpreter(model_path=str(folder/PINTO), num_threads=2)
    pose.allocate_tensors()
    inp = pose.get_input_details()[0]['index']
    out = next(r['index'] for r in pose.get_output_details() if r['name']=='cos_sin')
    times, errors, counts = defaultdict(list), [], defaultdict(Counter)
    records = []
    for row in csv.DictReader((folder/'labels.csv').open(encoding='utf-8-sig')):
        if row['partition']!='infanface-test':
            continue
        name = row['image-set']+'/'+row['filename']
        im = Image.open(folder/'images'/name).convert('RGB')
        joints = np.array([[float(row[f'gt-x{i}']), float(row[f'gt-y{i}'])] for i in range(68)])
        norm = joints / np.array(im.size)
        truth = np.clip(np.r_[norm.min(0),norm.max(0)],0,1)
        frame,offset,shape = letterbox(im)
        t=time.perf_counter()
        individual=[net.view(frame,0)]
        times['one'].append((time.perf_counter()-t)*1000)
        individual += [net.view(frame,k) for k in [1,2,3]]
        times['four'].append((time.perf_counter()-t)*1000)
        def restore(boxes):
            return [np.r_[np.clip((np.array(b[:4])*SIZE-offset)/shape,0,1),b[4]] for b in boxes]
        upright=restore(suppress(individual[0]))
        rotated=restore(suppress(np.concatenate(individual)))
        t=time.perf_counter()
        raw=yolo(np.asarray(im.resize((640,640),Image.Resampling.BILINEAR),np.float32).transpose(2,0,1)[None]/255)[0][0].T
        heads,faces = boxes_for_class(raw,7),boxes_for_class(raw,16)
        times['yolo'].append((time.perf_counter()-t)*1000)
        gtroll = -np.degrees(np.arctan2(*(joints[42:48].mean(0)-joints[36:42].mean(0))[::-1]))
        roll_error = None
        if heads:
            head=max(heads,key=lambda b:overlap(np.array(b[:4]),truth))
            if overlap(np.array(head[:4]),truth)>=.25 and np.all(norm[30] >= head[:2]) and np.all(norm[30]<=head[2:4]):
                t=time.perf_counter()
                pose.set_tensor(inp,head_crop(im,head));pose.invoke()
                cs=pose.get_tensor(out)[0]
                est=np.degrees(np.arctan2(cs[5],cs[4]))
                roll_error=float(abs((est-gtroll+180)%360-180))
                errors.append(roll_error)
                times['pinto'].append((time.perf_counter()-t)*1000)
        g=['all']+[s for s in ('turned','tilted','occluded') if float(row[s])]
        row_results={}
        for key,boxes in [('upright',upright),('rotated',rotated),('yolo_face',faces)]:
            matched=any(overlap(np.array(b[:4]),truth)>=.50 for b in boxes)
            row_results[key]=[bool(matched),len(boxes)]
            for subset in g:
                counts[subset][key]+=int(matched)
                counts[subset][key+'_unique']+=int(matched and len(boxes)==1)
        for subset in g:counts[subset]['n']+=1
        records.append({'image':name,'groups':g,'face':row_results,'roll_error':roll_error})
    if len(records)!=200:raise ValueError(f'Expected 200 test images, got {len(records)}')
    result=dict(counts={k:dict(v) for k,v in counts.items()},roll=dict(n=len(errors),median_p90_deg=np.percentile(errors,[50,90]).tolist()),
                p50_p95_ms={k:np.percentile(v,[50,95]).tolist() for k,v in times.items()})
    args.out.write_text(json.dumps({'summary':result,'records':records},indent=1),encoding='utf8')
    print(json.dumps(result,indent=1))


if __name__=='__main__':
    main()
