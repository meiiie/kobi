"""Compare audio, video and fused MMInfant features on the authors' subject-held-out folds."""
import argparse
import csv
from pathlib import Path
import subprocess
import sys

import numpy as np
from sklearn.metrics import confusion_matrix, f1_score


REVISION = '45c708b29b66fc7bd91d5dd188b47ee3ecf146d4'


def run(checkout, output, availability_output=None):
    if subprocess.check_output(['git', '-C', str(checkout), 'rev-parse', 'HEAD'], text=True).strip() != REVISION:
        raise ValueError('Expected the audited MMInfant revision ' + REVISION)
    subprocess.run(['git', '-C', str(checkout), 'diff', '--quiet', 'HEAD', '--', 'code', 'dataset'], check=True)
    sys.path.insert(0, str(checkout / 'code'))
    from evaluator import ModelEvaluator
    from outer_folds import MANIFEST_NAME, load_outer_splits

    rows = []
    availability = []
    for cohort in ['NEWBORN200', 'NICU50']:
        folder = checkout / 'dataset' / cohort
        labels, records = [], []
        modalities = {key: [] for key in ('acoustic', 'motion', 'face')}
        for name in (folder / 'sample_manifest.txt').read_text().splitlines():
            with np.load(folder / 'Features' / (name + '_metadata.npz'), allow_pickle=False) as archive:
                target = archive['label'].reshape(-1)
            labels.extend(target)
            records.extend([name] * len(target))
            for key, batches in modalities.items():
                with np.load(folder / 'Features' / (name + '_' + key + '.npz'), allow_pickle=False) as archive:
                    x = archive[key]
                if x.ndim != 2 or len(x) != len(target):
                    raise ValueError('Features and labels are not aligned')
                batches.append(x[:, :5] if key == 'face' else x)
        y = np.asarray(labels)
        audio, motion, face = [np.concatenate(batches) for batches in modalities.values()]
        splits = load_outer_splits(folder / MANIFEST_NAME, records, y, 10)
        evaluator = ModelEvaluator(splits)
        visual = np.column_stack((motion, face))
        for mode, features, missing in [
            ('audio', audio, []), ('video', visual, range(0, visual.shape[1], 5)),
            ('audio+video', np.column_stack((audio, visual)), range(audio.shape[1], audio.shape[1]+visual.shape[1], 5))
        ]:
            for fold, (train, test) in enumerate(splits):
                a, b = evaluator._impute_with_indicators(features[train], features[test], missing)
                model = evaluator.create_model('lgbm').set_params(n_jobs=3)
                model, scaler = evaluator._train_model(a, y[train], model)
                pred = model.predict(scaler.transform(b))
                if availability_output:
                    mouth_visible = np.isfinite(face[test,0])
                    for state, subset in [('measured',mouth_visible), ('missing',~mouth_visible)]:
                        counts = confusion_matrix(y[test][subset], pred[subset], labels=[0,1]).ravel()
                        availability.append(dict(cohort=cohort, mode=mode, fold=fold, mouth=state,
                                                 windows=int(subset.sum()), tn=counts[0], fp=counts[1],
                                                 fn=counts[2], tp=counts[3]))
                tn, fp, fn, tp = confusion_matrix(y[test], pred, labels=[0,1]).ravel()
                rows.append(dict(cohort=cohort, mode=mode, fold=fold, windows=len(test), tn=tn, fp=fp,
                                 fn=fn, tp=tp, macro_f1=f1_score(y[test], pred, average='macro')))
            results = rows[-10:]
            assert sum(r['windows'] for r in results) == len(y)
            print(cohort, mode, np.mean([r['macro_f1'] for r in results]), flush=True)
    with output.open('w', encoding='utf-8', newline='') as handle:
        writer = csv.DictWriter(handle, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)
    if availability_output:
        with availability_output.open('w', encoding='utf-8', newline='') as handle:
            writer = csv.DictWriter(handle, fieldnames=availability[0].keys())
            writer.writeheader()
            writer.writerows(availability)


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('checkout', type=Path)
    p.add_argument('--out', type=Path, required=True)
    p.add_argument('--availability', type=Path, help='Report each held-out fold with and without measured mouth features')
    args = p.parse_args()
    run(args.checkout.resolve(), args.out, args.availability)
