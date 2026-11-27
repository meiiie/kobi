"""Research-only MoveNet -> SyRIP 2-D posture classifier."""
import argparse
import hashlib
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps

CHECKPOINT = '91420b810b9e40ab4bcb596e0fc1ab8f0e23dfc7c39880823a62c4fead19a048'


class Posture:
    def __init__(self, movenet, head):
        from ai_edge_litert.interpreter import Interpreter
        from cry_yamnet import POSE_HASH
        if hashlib.sha256(movenet.read_bytes()).hexdigest() != POSE_HASH:
            raise ValueError('Unexpected MoveNet weights')
        self.pose = Interpreter(model_path=str(movenet), num_threads=2)
        self.pose.allocate_tensors()
        self.inp = self.pose.get_input_details()[0]['index']
        self.out = self.pose.get_output_details()[0]['index']
        with np.load(head, allow_pickle=False) as data:
            self.params = dict(data)

    def score(self, picture):
        image = ImageOps.pad(picture.convert('RGB'), (192, 192), method=Image.Resampling.BILINEAR)
        self.pose.set_tensor(self.inp, np.asarray(image, np.uint8)[None])
        self.pose.invoke()
        # Use original image coordinates like the reference SyRIP loader.
        points = self.pose.get_tensor(self.out).reshape(17, 3)[5:]
        wh = np.array(picture.size)
        fit = np.rint(wh * 192 / max(wh))
        xy = (points[:, [1,0]] * 192 - np.rint((192-fit)/2)) / fit
        visible = (points[:, 2] >= .35) & np.all((xy >= 0) & (xy <= 1), axis=1)
        if visible.sum() < 8 or visible[[0, 1, 6, 7]].sum() < 3:
            return None
        xy[~visible] = 0  # The SyRIP loader uses (0,0) for missing joints.
        span = np.ptp(xy, axis=0)
        if np.any(span <= .01):
            return None
        x = (xy / span - .5).ravel()
        for linear, bn in [(0, 2), (4, 6), (8, 10)]:
            x = np.maximum(self.params[f'{linear}.weight'] @ x + self.params[f'{linear}.bias'], 0)
            x = ((x-self.params[f'{bn}.running_mean']) / np.sqrt(self.params[f'{bn}.running_var']+1e-5)
                 * self.params[f'{bn}.weight'] + self.params[f'{bn}.bias'])
        logits = self.params['11.weight'] @ x + self.params['11.bias']
        exp = np.exp(logits - logits.max())
        return float(exp[1] / exp.sum())  # Supine, prone, sitting, standing. No side class.


def main():
    import torch
    from cry_corpus import fetch
    p = argparse.ArgumentParser(description='Prepare the pinned research-only SyRIP head')
    p.add_argument('folder', type=Path)
    folder = p.parse_args().folder
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / 'kpts_ckpt.pth'
    data = path.read_bytes() if path.exists() else fetch('https://raw.githubusercontent.com/ostadabbas/Infant-Posture-Estimation/1bd704333a4a0b2f10dd1eec10658a69778d7d8e/ckpts/2D_pose_based_model/kpts_ckpt.pth')
    if hashlib.sha256(data).hexdigest() != CHECKPOINT:
        raise ValueError('Unexpected SyRIP checkpoint')
    if not path.exists():
        path.write_bytes(data)
    state = torch.load(path, map_location='cpu', weights_only=True)['net']
    np.savez(folder / 'posture-head.npz', **{k.removeprefix('module.fc_layer.'): v.numpy() for k, v in state.items()})


if __name__ == '__main__':
    main()
