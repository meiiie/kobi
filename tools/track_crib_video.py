"""Review candidate visual states on a local recording, using its original frame timestamps."""
import argparse
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import json
from pathlib import Path
import queue
import threading
import time

import av
import numpy as np
import openvino as ov
from PIL import Image

from crib_posture import Posture
from evaluate_faces import YOLO, boxes_for_class, letterbox
from face_yunet import YuNet
from sleep_features import pool_stacks
from visual_state_probe import VisualProbe, face_crop

ROOT = Path(__file__).resolve().parents[1]
RESEARCH = ROOT / '.local/observation-research'
FACES = ROOT / '.local/face-check'
LABELS = {'face': {'unknown':'Chưa rõ', 'located':'Đang bám khuôn mặt', 'occluded':'Có dấu hiệu che một phần mặt',
                   'visible':'Thấy mũi và miệng','away':'Quay mặt đi'},
          'posture': {'unknown':'Chưa rõ', 'prone':'Có dấu hiệu nằm sấp', 'supine':'Nằm ngửa',
                      'side':'Nằm nghiêng', 'upright':'Đang ngồi, đứng hoặc được bế'},
          'sleep': {'unknown':'Chưa rõ', 'asleep':'Nghiêng về ngủ', 'awake':'Nghiêng về thức'}}


def probability(weights, x):
    logit = np.clip(np.dot(weights['weights'], x) + weights['bias'], -80, 80)
    return float(1 / (1 + np.exp(-logit)))


def load_head(path):
    with np.load(path, allow_pickle=False) as data:
        return dict(data)


class CribView:
    def __init__(self):
        folder = RESEARCH / 'siglip2'
        self.appearance = VisualProbe(folder, folder / 'scene-vectors.npy')
        self.occlusion = load_head(RESEARCH / 'siglip2/occlusion.npz')
        self.face = YuNet(FACES / 'yunet.onnx')
        self.head = ov.Core().compile_model(FACES / YOLO, 'CPU', {'INFERENCE_NUM_THREADS':2, 'INFERENCE_PRECISION_HINT':'f32'})
        self.posture = Posture(ROOT / '.local/media-check/lightning.tflite', RESEARCH / 'posture-head.npz')

    def observe(self, im):
        view = im.resize((48, 27), Image.Resampling.BILINEAR).convert('L')
        light = np.asarray(view)
        if light.mean() < 22 or np.ptp(light) < 16:
            return False, 'unknown', 'unknown'
        frame, offset, shape = letterbox(im)
        faces = self.face.boxes(frame)
        if len(faces) > 1:
            return False, 'unknown', 'unknown'
        scene = self.appearance.score(im)['scene']
        if scene['infant'] <= scene['other']:
            return False, 'unknown', 'unknown'
        prone = self.posture.score(im)
        posture = 'prone' if prone is not None and prone >= .90 else 'unknown'
        if faces:
            box = (np.array(faces[0][:4])*320-offset)/shape
        else:
            pixels = np.asarray(im.resize((640,640), Image.Resampling.BILINEAR), np.float32)
            out = self.head([pixels.transpose(2,0,1)[None]/255])[0][0].T
            heads = boxes_for_class(out, 7)
            if len(heads) > 1:
                return False, 'unknown', 'unknown'
            box = np.array(heads[0][:4]) if heads else None
        face = 'unknown'
        if box is not None:
            box = np.clip(box, 0, 1) * np.array(im.size * 2)
            if min(box[2:] - box[:2]) >= 20:
                score = probability(self.occlusion, self.appearance.embedding(face_crop(im, box)))
                if score >= .8:
                    face = 'occluded'
                elif faces and score <= .2:
                    face = 'located'
        return box is not None, face, posture


@contextmanager
def visual_engine(engine, device):
    if engine == 'landmarks':
        yield CribView()
        return
    from crib_vlm import local_reviewer
    with local_reviewer(RESEARCH / 'qwen', device) as inspect:
        class ImageReader:
            def observe(self, im):
                luma = np.asarray(im.resize((48,27),Image.Resampling.BILINEAR).convert('L'))
                if luma.mean() < 22 or np.ptp(luma) < 16:
                    return False, 'unknown', 'unknown'
                answer = inspect(im)
                face, posture = answer['face'], answer['posture']
                return posture in ('prone','supine','side'), 'occluded' if face=='cover' else face, posture
        yield ImageReader()


class SleepWindow:
    def __init__(self, pooling='mean'):
        self.encoder = None
        self.pooling = pooling
        filename = 'sleep-rgb.npz' if pooling == 'mean' else 'sleep-temporal-rgb.npz'
        self.head = load_head(RESEARCH / 'i3d' / filename)
        self.stacks = self.windows = 0
        self.dropped = self.epoch = 0
        self.pending = None
        self.reset()

    def reset(self):
        self.epoch += 1
        self.frames = []
        self.features = deque()
        self.state = 'unknown'
        self.start = None

    def encode(self, frames):
        if self.encoder is None:
            core = ov.Core()
            model = RESEARCH / 'i3d/i3d.xml'
            for device in core.available_devices:
                if device.startswith('GPU') and core.get_property(device, 'DEVICE_TYPE') == ov.properties.device.Type.DISCRETE:
                    try:
                        self.encoder = core.compile_model(model, device, {'PERFORMANCE_HINT':'LATENCY',
                                                                         'INFERENCE_PRECISION_HINT':'f32'})
                        break
                    except RuntimeError:
                        continue
            if self.encoder is None:
                self.encoder = core.compile_model(model, 'CPU', {'INFERENCE_NUM_THREADS':4,
                                                               'INFERENCE_PRECISION_HINT':'f32'})
        x = np.stack(frames).transpose(3,0,1,2)[None].astype(np.float32)/127.5 - 1
        return self.encoder([x])[0].reshape(1024).copy()

    def accept(self, begin, end, vec):
        self.stacks += 1
        self.features.append((begin, end, vec))
        while len(self.features) > 1 and self.features[1][0] <= end-90:
            self.features.popleft()
        if end-self.features[0][0] >= 90:
            self.windows += 1
            features = pool_stacks([row[2] for row in self.features], self.pooling)
            score = probability(self.head, features)
            self.state = 'awake' if score >= .9 else 'asleep' if score <= .1 else 'unknown'

    def sample(self, im, t, pool=None):
        if self.pending and self.pending[0].done():
            task, epoch, begin, end = self.pending
            self.pending = None
            features = task.result()
            if self.epoch == epoch:
                self.accept(begin, end, features)
        # Like video_features: use 64 frames, wait for frame 65 to timestamp their end.
        if len(self.frames) == 64:
            if self.pending:
                self.dropped += 1
                self.reset()
            elif pool:
                self.pending = (pool.submit(self.encode, self.frames), self.epoch, self.start, t)
            else:
                self.accept(self.start, t, self.encode(self.frames))
            self.frames = []
        if not self.frames:
            self.start = t
        w, h = im.size
        size = (256, int(256*h/w)) if w < h else (int(256*w/h), 256)
        resized = im.resize(size, Image.Resampling.BILINEAR)
        x, y = (size[0]-224)//2, (size[1]-224)//2
        self.frames.append(np.asarray(resized.crop((x,y,x+224,y+224))).copy())
        return self.state


class Timeline:
    def __init__(self):
        self.active = {}
        self.since = {}
        self.rows = []

    def sample(self, axis, label, t, hold, received=None):
        if self.since.get(axis, (None,))[0] != label:
            self.since[axis] = (label, t)
        current = self.active.get(axis)
        if current and current['label'] != label:
            del self.active[axis]
            current = None
        if label != 'unknown' and t-self.since[axis][1] >= hold:
            if current is None:
                current = {'axis':axis, 'label':label, 'start_s':round(self.since[axis][1],3),
                           'recognized_s':round(t if received is None else received,3), 'end_s':round(t,3)}
                self.active[axis] = current
                self.rows.append(current)
            current['end_s'] = round(t,3)
        return current['label'] if current else 'unknown'


def track(path, models, sleep, realtime, display=None, stop=None):
    timeline = Timeline()
    sleep.reset()
    previous = origin = None
    last_check = last_display = -1.
    eligible = False
    values = {k:'unknown' for k in LABELS}
    samples = frames = eligible_samples = 0
    initial_stacks, initial_windows = sleep.stacks, sleep.windows
    first_dropped = sleep.dropped
    max_lag = 0.
    pending = None
    accepted_at = None
    expired = 0
    readings = []

    def remember(observation, captured, available):
        _, face, posture = observation
        if (readings and (face,posture)==(readings[-1]['face'],readings[-1]['posture'])
                and captured-readings[-1]['last_sample_s'] <= 2):
            readings[-1]['last_sample_s'] = round(captured,3)
            readings[-1]['samples'] += 1
        else:
            readings.append(dict(captured_s=round(captured,3), last_sample_s=round(captured,3),
                                 available_s=round(available,3), samples=1, face=face, posture=posture))

    def apply(observation, captured, received):
        nonlocal eligible, eligible_samples, accepted_at
        eligible, face, posture = observation
        eligible_samples += int(eligible)
        for axis, state in [('face',face), ('posture',posture)]:
            values[axis] = timeline.sample(axis, state, captured, 1., received)
        if not eligible:
            sleep.reset()
        accepted_at = captured

    with av.open(str(path)) as container, ThreadPoolExecutor(max_workers=2) as pool:
        if not container.streams.video:
            raise ValueError('Tệp cần có hình ảnh.')
        stream = container.streams.video[0]
        sleep_possible = stream.duration is None or float(stream.duration*stream.time_base) >= 90
        if container.duration is not None and container.duration < 90 * av.time_base:
            sleep_possible = False
        for frame in container.decode(stream):
            if stop and stop.is_set():
                break
            if frame.pts is None:
                raise ValueError('Video thiếu mốc thời gian.')
            pts = float(frame.pts * frame.time_base)
            if origin is None:
                origin, start = pts, time.monotonic()
            t = pts-origin
            if previous is not None and t <= previous:
                raise ValueError('Mốc thời gian video không tăng.')
            if previous is not None and t-previous > .8:
                timeline.active.clear()
                timeline.since.clear()
                sleep.reset()
                eligible = False
                accepted_at = None
                values = {k:'unknown' for k in LABELS}
                if pending:
                    pending[0].cancel()
                    pending = (pending[0], -float('inf'))
                last_check = -1.
            previous = t
            if realtime:
                delay = t-(time.monotonic()-start)
                if delay > 0:
                    if stop and stop.wait(delay):
                        break
                    if stop is None:
                        time.sleep(delay)
            if accepted_at is not None and t-accepted_at > 2.0:
                eligible = False
                accepted_at = None
                timeline.active.clear()
                timeline.since.clear()
                values = {k:'unknown' for k in LABELS}
                sleep.reset()
            if pending and pending[0].done():
                task, captured = pending
                pending = None
                if captured >= 0 and not task.cancelled():
                    outcome = task.result()
                    remember(outcome, captured, t)
                    if t-captured <= 2.0:
                        apply(outcome, captured, t)
                    else:
                        expired += 1
            check = pending is None and t-last_check >= .45
            show = display is not None and t-last_display >= .12
            im = frame.to_image() if check or (eligible and sleep_possible) or show else None
            if check:
                if realtime:
                    pending = (pool.submit(models.observe, im), t)
                else:
                    outcome = models.observe(im)
                    remember(outcome, t, t)
                    apply(outcome, t, t)
                last_check, samples = t, samples+1
            state = sleep.sample(im,t,pool if realtime else None) if eligible and sleep_possible else 'unknown'
            values['sleep'] = timeline.sample('sleep', state, t, 0)
            if show:
                preview = im.copy() if check and realtime else im
                preview.thumbnail((720,440))
                display((preview, dict(values), t))
                last_display = t
            max_lag = max(max_lag, time.monotonic()-start-t)
            frames += 1
        if pending and pending[1] >= 0 and not pending[0].cancelled():
            outcome = pending[0].result()
            available = time.monotonic()-start
            remember(outcome, pending[1], available)
            expired += int(available - pending[1] > 2)
        if sleep.pending:
            sleep.pending[0].result()
            sleep.pending = None
    if not frames:
        raise ValueError('Không đọc được khung hình.')
    return {'schema':'kobi.crib-review.v1', 'source':'model-review', 'duration_analyzed_s':round(previous,3),
            'frames':frames, 'visual_samples':samples, 'eligible_samples':eligible_samples,
            'expired_visual_samples':expired, 'dropped_sleep_stacks':sleep.dropped-first_dropped,
            'i3d_stacks':sleep.stacks-initial_stacks, 'sleep_windows':sleep.windows-initial_windows,
            'elapsed_s':round(time.monotonic()-start,3),
            'maximum_lag_s':round(max_lag,3), 'intervals':timeline.rows, 'sampled_views':readings}


def viewer(path, engine, device, sleep_pooling='mean'):
    import tkinter as tk
    from tkinter import filedialog, ttk
    from PIL import ImageTk
    window = tk.Tk()
    window.title('KoBi · Rà soát dự đoán trên video')
    window.minsize(620, 300)
    if path is None:
        window.withdraw()
        path = filedialog.askopenfilename(title='Chọn video trên máy', filetypes=[('Video', '*.mp4 *.mov *.mkv *.webm *.avi *.ogv'), ('Tất cả', '*.*')])
        if not path:
            window.destroy()
            return
        window.deiconify()
    window.configure(bg='white')
    picture = ttk.Label(window)
    picture.pack(fill='both', expand=True, padx=12, pady=8)
    status = tk.StringVar(value='Đang mở mô hình trên máy…')
    ttk.Label(window, textvariable=status, padding=12, wraplength=700).pack()
    timeline = tk.Listbox(window, height=4, width=75)
    updates = queue.Queue(maxsize=1)
    stopped = threading.Event()

    def display(item):
        try:
            updates.get_nowait()
        except queue.Empty:
            pass
        updates.put_nowait(item)

    def run():
        try:
            with visual_engine(engine, device) as visual:
                result = track(path, visual, SleepWindow(sleep_pooling), True, display, stopped)
            display(result)
        except Exception as error:
            display(str(error))

    def refresh():
        try:
            value = updates.get_nowait()
            if isinstance(value, dict):
                items = value['intervals']
                status.set(f"Dự đoán theo khung hình · {value['visual_samples']} lần lấy mẫu trong {value['duration_analyzed_s']:.1f} giây")
                for row in value['sampled_views']:
                    timeline.insert('end', f"{row['captured_s']:.1f} s    {LABELS['face'][row['face']]} · {LABELS['posture'][row['posture']]}")
                for row in items:
                    if row['axis'] == 'sleep':
                        timeline.insert('end', f"{row['start_s']:.1f} – {row['end_s']:.1f} s    {LABELS['sleep'][row['label']]}")
                timeline.pack(fill='x', padx=12, pady=8)
            elif isinstance(value, str):
                status.set(value)
            else:
                im, states, t = value
                picture.image = ImageTk.PhotoImage(im)
                picture.configure(image=picture.image)
                status.set(f'{int(t)//60}:{int(t)%60:02d}    ' + '    '.join(
                    name + ' · ' + LABELS[axis][states[axis]]
                    for axis, name in [('face','Mặt'), ('posture','Tư thế'), ('sleep','Ngủ/thức')]))
        except queue.Empty:
            pass
        window.after(80, refresh)
    window.protocol('WM_DELETE_WINDOW', lambda: (stopped.set(), window.destroy()))
    # Let the worker exit its context and shut down the local inference server on close.
    threading.Thread(target=run).start()
    refresh()
    window.mainloop()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('video', nargs='?', type=Path)
    p.add_argument('--view', action='store_true')
    p.add_argument('--realtime', action='store_true')
    p.add_argument('--out', type=Path)
    p.add_argument('--engine', choices=['landmarks','qwen'], default='landmarks')
    p.add_argument('--sleep-pooling', choices=['mean','temporal'], default='mean')
    p.add_argument('--device', default='Vulkan1', help='llama.cpp device on this PC')
    args = p.parse_args()
    if args.view:
        return viewer(args.video, args.engine, args.device, args.sleep_pooling)
    if not args.video or not args.out:
        p.error('Supply a video and --out, or use --view')
    with visual_engine(args.engine,args.device) as visual:
        report = track(args.video, visual, SleepWindow(args.sleep_pooling), args.realtime)
    report['visual_engine'] = args.engine
    report['sleep_pooling'] = args.sleep_pooling
    args.out.write_text(json.dumps(report, indent=2), encoding='utf-8')
    print(report['frames'], 'frames;', report['visual_samples'], 'samples;', len(report['intervals']), 'intervals')


if __name__ == '__main__':
    main()
