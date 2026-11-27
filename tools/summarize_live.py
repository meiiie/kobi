"""Join completed WebRTC replays to the existing per-video references and export the observed results."""
import argparse
import csv
import json
from pathlib import Path
from statistics import median


def summarize(reference, runs, output):
    with reference.open(encoding='utf-8-sig', newline='') as source:
        labels = list(csv.DictReader(source))
    by_id = {row['video_id']: row for row in labels}
    selected = {}
    attempts = {}
    for path in runs:
        for row in json.loads(path.read_bytes()):
            key = row['id']
            if key not in by_id and 'expected_faces' in row:
                continue
            assert row['sha256'] == by_id[key]['media_sha256']
            attempts[key] = attempts.get(key, 0) + 1
            if row['realtime'] and not row['http_errors'] and all(row['calls'].values()):
                selected.setdefault(key, row)
    missing = set(by_id) - set(selected)
    if missing:
        raise ValueError('Missing completed replays: ' + ', '.join(sorted(missing)))
    fields = ['video_id','dataset','label','sha256','duration_s','elapsed_s','source_start_s','source_end_s',
              'cry_journal','observed_toasts_s','first_in_interval_delay_s','outcome','attempts',
              'yamnet_requests','beats_requests','movenet_requests','yunet_requests']
    latencies, totals = [], {}
    with output.open('w', encoding='utf8', newline='') as target:
        writer = csv.writer(target)
        writer.writerow(fields)
        for label in labels:
            key = label['video_id']
            row = selected[key]
            times = row['alerts_s']
            journal = any(event in ('cry','crySustained') for event in row['journal'])
            start, end = label['source_start_s'], label['source_end_s']
            delay = ''
            if label['source_label'] == 'Baby cry, infant cry':
                inside = [t for t in times if float(start) <= t <= float(end)]
                if inside:
                    delay = round(min(inside) - float(start), 3)
                    latencies.append(delay)
                outcome = 'inside' if inside else 'outside' if times else 'miss'
            elif label['corpus'] == 'ave':
                outcome = 'control-alert' if times else 'control-quiet'
            else:
                outcome = 'toast' if times else 'journal-only' if journal else 'quiet'
            totals[outcome] = totals.get(outcome, 0) + 1
            writer.writerow([key,label['corpus'],label['source_label'],row['sha256'],round(row['duration'],3),
                             round(row['elapsed'],3),start,end,int(journal),'|'.join(map(str,times)),delay,
                             outcome,attempts[key],*(row['calls'][kind] for kind in ('cry','beats','pose','face'))])
    print(json.dumps(dict(videos=len(selected),outcomes=totals,median_inside_delay_s=median(latencies) if latencies else None,
                          source_seconds=round(sum(r['duration'] for r in selected.values()),2)),indent=2))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('runs', type=Path, nargs='+')
    parser.add_argument('--reference', type=Path, default=Path('docs/real-video-results.csv'))
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    summarize(args.reference,args.runs,args.out)
