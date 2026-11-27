"""Summarize paired A/B/C/D comparison results from evaluate_lfm3_d1.py."""
import argparse
import csv
from pathlib import Path
import statistics


def load_rows(path):
    with Path(path).open(encoding='utf-8', newline='') as f:
        return list(csv.DictReader(f))


def median_range(vals):
    vals = [float(v) for v in vals if v not in ('', None)]
    if not vals:
        return 'N/A'
    s = sorted(vals)
    p95 = s[min(len(s) - 1, int(0.95 * len(s)))]
    return f'median={statistics.median(s):.0f} ms (range {s[0]:.0f}–{s[-1]:.0f}, p95={p95:.0f}, n={len(s)})'


def summarize_core(rows):
    groups = [
        ('CDC-roll (7 single frames)', lambda r: r['source'] == 'CDC-roll'),
        ('Control (2 adult/flower)', lambda r: r['source'] == 'control'),
        ('CribHD-C cover (5)', lambda r: r['source'] == 'CribHD-C' and r['reference'] == 'cover'),
        ('CribHD-C visible (5)', lambda r: r['source'] == 'CribHD-C' and r['reference'] == 'visible'),
        ('CribHD-C away (2)', lambda r: r['source'] == 'CribHD-C' and r['reference'] == 'away'),
        ('SMaL controls (27, supine/side)', lambda r: r['source'].startswith('SMaL/')),
        ('CDC-video (7 x 4 causal frames)', lambda r: r['source'] == 'CDC-video'),
    ]

    print('=== 1. MULTI-CLASS ACCURACY (Forward / Reversed) ===')
    print(f'{"Group":<34} | {"A (d1)":<11} | {"B (VL)":<11} | {"C (VL->d1)":<11} | {"D (crop+d1)":<11}')
    print('-' * 92)
    for label, pred in groups:
        sub = [r for r in rows if pred(r)]
        n = len(sub)
        cols = []
        for pfx in ('a', 'b', 'c', 'd'):
            ok_f = sum(1 for r in sub if r[f'{pfx}_choice'] == r['reference'])
            ok_r = sum(1 for r in sub if r[f'{pfx}_choice_rev'] == r['reference'])
            cols.append(f'{ok_f}/{n} ({ok_r}/{n})')
        print(f'{label:<34} | {cols[0]:<11} | {cols[1]:<11} | {cols[2]:<11} | {cols[3]:<11}')

    # SMaL false-prone rate specifically
    smal = [r for r in rows if r['source'].startswith('SMaL/')]
    print('\n=== 2. SMaL FALSE-PRONE (out of 27 supine/side controls, Forward / Reversed) ===')
    for name, pfx in [('A (d1)', 'a'), ('B (VL)', 'b'), ('C (VL->d1)', 'c'), ('D (crop+d1)', 'd')]:
        fp_f = sum(1 for r in smal if r[f'{pfx}_choice'] == 'prone')
        fp_r = sum(1 for r in smal if r[f'{pfx}_choice_rev'] == 'prone')
        print(f'  {name:<14}: {fp_f}/27 (rev: {fp_r}/27)')

    # Binary noul at 0.50 and 0.80 for A, C, D
    print('\n=== 3. BINARY NOUL (p_target >= thr AND p_cond >= thr) ===')
    for thr in (0.50, 0.80):
        print(f'  Threshold {thr:.2f}:')
        for name, pfx in [('A (d1)', 'a'), ('C (VL->d1)', 'c'), ('D (crop+d1)', 'd')]:
            def pos(r):
                return float(r[f'{pfx}_p_target']) >= thr and float(r[f'{pfx}_p_cond']) >= thr
            face_cov = [r for r in rows if r['source'] == 'CribHD-C' and r['reference'] == 'cover']
            face_neg = [r for r in rows if r['source'] == 'CribHD-C' and r['reference'] != 'cover']
            roll_pos = [r for r in rows if r['source'] == 'CDC-roll' and r['reference'] == 'prone']
            roll_neg = [r for r in rows if r['source'] == 'CDC-roll' and r['reference'] != 'prone']
            vid_pos = [r for r in rows if r['source'] == 'CDC-video' and r['reference'] == 'prone']
            vid_neg = [r for r in rows if r['source'] == 'CDC-video' and r['reference'] != 'prone']
            print(
                f'    {name:<12}: cover={sum(pos(r) for r in face_cov)}/5 (FP {sum(pos(r) for r in face_neg)}/7) | '
                f'SMaL FP={sum(pos(r) for r in smal)}/27 | '
                f'CDC-roll={sum(pos(r) for r in roll_pos)}/1 (FP {sum(pos(r) for r in roll_neg)}/6) | '
                f'CDC-video={sum(pos(r) for r in vid_pos)}/1 (FP {sum(pos(r) for r in vid_neg)}/6)'
            )

    # Paired case-by-case C vs A (and C vs B)
    print('\n=== 4. PAIRED C vs A (Exact fixes vs regressions, Forward choice) ===')
    fixed, broken, same_ok, same_err = [], [], [], []
    for r in rows:
        a_ok = (r['a_choice'] == r['reference'])
        c_ok = (r['c_choice'] == r['reference'])
        tag = f"{r['source']}/{r['sample']} (ref={r['reference']}: A={r['a_choice']} -> C={r['c_choice']}, B={r['b_choice']})"
        if not a_ok and c_ok:
            fixed.append(tag)
        elif a_ok and not c_ok:
            broken.append(tag)
        elif a_ok and c_ok:
            same_ok.append(tag)
        else:
            same_err.append(tag)
    print(f'  Fixed by C: {len(fixed)} | Broken by C: {len(broken)} | Both right: {len(same_ok)} | Both wrong: {len(same_err)}')
    for x in fixed:
        print(f'    + FIXED : {x}')
    for x in broken:
        print(f'    - BROKEN: {x}')

    # Reversed order flip rate (prompt sensitivity)
    print('\n=== 5. ORDER SENSITIVITY (Forward != Reversed out of 55) & FORMAT / TRACKER ===')
    for name, pfx in [('A (d1)', 'a'), ('B (VL)', 'b'), ('C (VL->d1)', 'c'), ('D (crop+d1)', 'd')]:
        flips = sum(1 for r in rows if r[f'{pfx}_choice'] != r[f'{pfx}_choice_rev'])
        print(f'  {name:<14}: {flips}/{len(rows)} changed when options reversed')
    b_err_f = sum(1 for r in rows if r['b_format_ok'] != 'True')
    b_err_r = sum(1 for r in rows if r['b_format_ok_rev'] != 'True')
    d_hits = [r for r in rows if r['yunet_found'] == 'True']
    d_fix = sum(1 for r in d_hits if r['a_choice'] != r['reference'] and r['d_choice'] == r['reference'])
    d_brk = sum(1 for r in d_hits if r['a_choice'] == r['reference'] and r['d_choice'] != r['reference'])
    print(f'  B raw format deviations: {b_err_f}/{len(rows)} fwd, {b_err_r}/{len(rows)} rev')
    print(f'  D YuNet tracker found face: {len(d_hits)}/{len(rows)} (missed {len(rows)-len(d_hits)}/{len(rows)}) | On tracked cases: D fixed {d_fix}, broke {d_brk}')

    print('\n=== 6. LATENCY (after model loaded, loopback) ===')
    print(f'  A (d1 choice)       : {median_range([r["a_ms"] for r in rows])}')
    print(f'  B (VL choice)       : {median_range([r["b_ms"] for r in rows])}')
    print(f'  C Stage 1 (VL obs)  : {median_range([r["vl_obs_ms"] for r in rows])}')
    print(f'  C Stage 2 (d1+obs)  : {median_range([r["c_d1_ms"] for r in rows])}')
    print(f'  C Total (VL + d1)   : {median_range([r["c_total_ms"] for r in rows])}')
    if d_hits:
        print(f'  D (d1+crop, hits)   : {median_range([r["d_ms"] for r in d_hits])}')


def summarize_transfer(rows):
    print('\n=== TRANSFER SET (45 labelled posture photos: CDC-posture + CribHD-C-posture) ===')
    cdc_p = [r for r in rows if r['source'] == 'CDC-posture' and r['reference'] == 'prone']
    cdc_n = [r for r in rows if r['source'] == 'CDC-posture' and r['reference'] != 'prone']
    crib_p = [r for r in rows if r['source'] == 'CribHD-C-posture' and r['reference'] == 'prone']
    crib_n = [r for r in rows if r['source'] == 'CribHD-C-posture' and r['reference'] != 'prone']
    for name, pfx in [('A (d1)', 'a'), ('B (VL)', 'b'), ('C (VL->d1)', 'c'), ('D (crop+d1)', 'd')]:
        ok_f = sum(1 for r in rows if r[f'{pfx}_choice'] == r['reference'])
        ok_r = sum(1 for r in rows if r[f'{pfx}_choice_rev'] == r['reference'])
        cp = sum(1 for r in cdc_p if r[f'{pfx}_choice'] == 'prone')
        cn = sum(1 for r in cdc_n if r[f'{pfx}_choice'] == 'prone')
        kp = sum(1 for r in crib_p if r[f'{pfx}_choice'] == 'prone')
        kn = sum(1 for r in crib_n if r[f'{pfx}_choice'] == 'prone')
        print(f'  {name:<12}: total={ok_f}/45 (rev {ok_r}/45) | CDC prone={cp}/4 FP={cn}/3 | CribHD prone={kp}/4 FP={kn}/34')
    for thr in (0.50, 0.80):
        print(f'  Binary noul @ {thr:.2f}:')
        for name, pfx in [('A (d1)', 'a'), ('C (VL->d1)', 'c'), ('D (crop+d1)', 'd')]:
            def pos(r):
                return float(r[f'{pfx}_p_target']) >= thr and float(r[f'{pfx}_p_cond']) >= thr
            print(f'    {name:<12}: CDC={sum(pos(r) for r in cdc_p)}/4 (FP {sum(pos(r) for r in cdc_n)}/3) | CribHD={sum(pos(r) for r in crib_p)}/4 (FP {sum(pos(r) for r in crib_n)}/34)')
    fixed = [r for r in rows if r['a_choice'] != r['reference'] and r['c_choice'] == r['reference']]
    broken = [r for r in rows if r['a_choice'] == r['reference'] and r['c_choice'] != r['reference']]
    d_hits = [r for r in rows if r['yunet_found'] == 'True']
    d_fix = sum(1 for r in d_hits if r['a_choice'] != r['reference'] and r['d_choice'] == r['reference'])
    d_brk = sum(1 for r in d_hits if r['a_choice'] == r['reference'] and r['d_choice'] != r['reference'])
    print(f'  Paired C vs A (fwd): fixed={len(fixed)}, broken={len(broken)} | D YuNet hits={len(d_hits)}/45 (fixed={d_fix}, broken={d_brk})')


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('csv_path', type=Path)
    ap.add_argument('--transfer', action='store_true')
    args = ap.parse_args()
    rows = load_rows(args.csv_path)
    if args.transfer:
        summarize_transfer(rows)
    else:
        summarize_core(rows)
