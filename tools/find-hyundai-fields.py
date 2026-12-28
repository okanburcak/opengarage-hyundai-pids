#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Offline ranking of fixed-scale byte hypotheses, never proof of field identity."""
import json, math, statistics
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SCALES = {
 '0104': [(100/255, 0)], '0106': [(100/128, -100)], '0107': [(100/128, -100)],
 '010E': [(.5, -64), (.5, 0), (.25, 0), (1, -64)],
 '0114': [(.005, 0), (1/1024, 0), (1/1000, 0)],
 '0115': [(.005, 0), (1/1024, 0), (1/1000, 0)],
 '010C': [(.25, 0), (.125, 0), (.5, 0), (1, 0)],
 '010B': [(1, 0), (1/256, 0)],
 '0105': [(.75, -48), (1, -40)], '010F': [(.75, -48), (1, -40)],
 '0111': [(100/255, 0)],
}

def main():
    captures = []
    for folder, pattern in ((ROOT.parent/'evidence'/'captures', '*.json'), (ROOT.parent/'captures', '*/hyundai-*.json')):
        for path in folder.glob(pattern):
            report = json.loads(path.read_text())
            if 'exchanges' in report:
                captures.append((path, report))
    results = []
    for command in ('2102', '2103', '2104', '21A0'):
        for pid, scales in SCALES.items():
            samples = []
            for path, report in captures:
                exchanges = report['exchanges']
                for exchange in exchanges:
                    analysis = exchange.get('analysis', {})
                    if exchange['command'] != command or analysis.get('status') != 'positive_response':
                        continue
                    # Only compare matching cycle/ECU reference, within three seconds.
                    refs = [r for r in exchanges if r['command'] == pid and r.get('cycle') == exchange.get('cycle')
                            and r.get('analysis', {}).get('standard', {}).get('value') is not None
                            and abs(r['elapsed_seconds']-exchange['elapsed_seconds']) <= 3]
                    before = [r for r in refs if r['elapsed_seconds'] <= exchange['elapsed_seconds']]
                    after = [r for r in refs if r['elapsed_seconds'] >= exchange['elapsed_seconds']]
                    if not before:
                        continue
                    reference = max(before, key=lambda r:r['elapsed_seconds'])
                    value = reference['analysis']['standard']['value']
                    if after:
                        value = (value + min(after,key=lambda r:r['elapsed_seconds'])['analysis']['standard']['value'])/2
                    samples.append((bytes.fromhex(analysis['payload_hex'])[2:], value, path.name))
            if len(samples) < 5:
                continue
            baseline = statistics.mean(y for _,y,_ in samples)
            baseline_rmse = math.sqrt(statistics.mean((y-baseline)**2 for _,y,_ in samples))
            ranking = []
            for width in (1,2):
                for order in (('big',) if width == 1 else ('big','little')):
                    for offset in range(min(len(data) for data,_,_ in samples)-width+1):
                        for multiply, add in scales:
                            errors = [int.from_bytes(data[offset:offset+width],order)*multiply+add-y for data,y,_ in samples]
                            rmse = math.sqrt(statistics.mean(e*e for e in errors))
                            ranking.append(dict(offset=offset,width=width,byte_order=order,multiply=multiply,add=add,
                                                rmse=rmse,max_error=max(abs(e) for e in errors)))
            best = sorted(ranking,key=lambda r:r['rmse'])[:4]
            results.append(dict(command=command,reference=pid,samples=len(samples),
                                reference_range=[min(y for _,y,_ in samples),max(y for _,y,_ in samples)],
                                constant_predictor_rmse=baseline_rmse,sources=sorted({s for _,_,s in samples}),candidates=best))
    output = ROOT.parent/'captures'/'hyundai-field-hypotheses.json'
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(dict(status='Search hypotheses only; multiple testing, narrow operating range and sequential timing can produce false matches',
                                     offset_origin='zero-based first data byte after 61 xx',results=results),indent=2))
    for r in results:
        c=r['candidates'][0]
        if c['rmse'] < r['constant_predictor_rmse'] * .5:
            print(r['command'],r['reference'],'n=',r['samples'],'range=',r['reference_range'],
                  'best=',c,'constant RMSE=',round(r['constant_predictor_rmse'],4))
    print('Saved:',output)

if __name__ == '__main__':
    main()
