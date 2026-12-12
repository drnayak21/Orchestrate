"""Audit serialized decisions and runtime traces against raw release records."""
import argparse
from collections import Counter
import csv
from decimal import Decimal as D
import json
from pathlib import Path
import sqlite3

COLUMNS='case_id allocations_json unallocated_budget_usd decision_metrics_json creative_recommendations_json comparisons_json evidence_refs_json rationale'.split()


def lookup(dataset):
    tables={}
    for path in dataset.glob('*.sqlite'):
        with sqlite3.connect(f'{path.resolve().as_uri()}?mode=ro',uri=True) as db:
            db.row_factory=sqlite3.Row
            rows=db.execute(f'SELECT * FROM "{path.stem}"')
            tables[path.stem]=[dict(r) for r in rows]
    return tables


def verify(req,row,trace,tables):
    problems=[]
    def check(ok,note):
        if not ok: problems.append(note)
    case=req['case_id']
    cutoff=req['as_of']
    scopes={s['scope_id']:s for s in tables['case_scopes'] if s['case_id']==case}
    deliveries={d['delivery_id']:d for d in tables['delivery_report'] if d['scope_id'] in scopes and d['delivery_date']<=cutoff}
    ads={a['ad_id']:a for a in tables['ads'] if a['ad_id'] in {d['ad_id'] for d in deliveries.values()}}
    valid={case,*scopes,*deliveries,*ads}
    sources={}
    arms={}
    for table in ['outcome_reports','secondary_reports','ab_tests','video_segment_metrics','ad_limits']:
        for item in tables[table]:
            if item['reported_on']>cutoff: continue
            if table=='ad_limits':
                if item['scope_id'] not in scopes or item['effective_on']>cutoff: continue
            elif item['delivery_id'] not in deliveries: continue
            key=item[next(iter(item))]
            valid.add(key)
            sources[key]=item
            if table=='ab_tests':
                arms.setdefault(key,{}).setdefault(item['arm_id'],set()).add(item['delivery_id'])
    ids={x['source_id'] for x in row['evidence_refs_json']}
    check(ids<=valid,'unknown or out-of-cutoff citation')
    check(trace['as_of']==cutoff and set(trace['used_sources'])==ids,'trace mismatch')
    check(set(trace['retrieved']['deliveries'])==set(deliveries),'retrieved deliveries differ from cutoff query')
    for keys in trace['retrieved'].values(): check(set(keys)<=valid,'unscoped retrieval')
    money=D(str(row['unallocated_budget_usd']))
    check(money>=0,'negative balance')
    booked=Counter()
    for x in row['allocations_json']:
        scope,ad=x['scope']['scope_id'],x['ad_variant_id']
        amount=D(str(x['allocation_usd']))
        money+=amount;booked[scope]+=amount
        check(amount>0 and scopes[scope]['eligible'] and ads[ad]['ad_source']=='campaign'
              and ads[ad]['campaign_id']==req['campaign_id'],'ineligible allocation')
        m=next((m for m in row['decision_metrics_json'] if m['ad_variant_id']==ad and m['scope']['scope_id']==scope),None)
        check(m and m['secondary']['meets_limit'] is True,'unproven secondary limit')
        rules=[v for v in sources.values() if v.get('limit_id') and v['scope_id']==scope and v['ad_id']==ad]
        current=max((v['effective_on'] for v in rules),default=None)
        for v in rules:
            if v['effective_on']==current and v['max_spend_usd'] is not None:
                check(amount<=D(str(v['max_spend_usd'])),'exceeds current ad cap')
    check(money==D(req['budget_usd']),'budget mismatch')
    for k,v in booked.items(): check(v<=D(str(scopes[k]['max_spend_usd'])),'shared scope cap exceeded')
    for m in row['decision_metrics_json']:
        ds=m['delivery_ids']
        check(all(k in deliveries and deliveries[k]['ad_id']==m['ad_variant_id']
                  and deliveries[k]['scope_id']==m['scope']['scope_id'] for k in ds),'metric joins')
        check(abs(sum(deliveries[k]['spend_usd'] for k in ds)-m['spend_usd'])<1e-5,'incorrect spend')
        reviewed=[sources[k] for k in ids if k in sources and sources[k].get('delivery_id') in ds
                  and sources[k].get('metric')==req['secondary_metric']]
        s=m['secondary']
        if s['status']=='confirmed':
            n=sum(v['numerator'] for v in reviewed);d=sum(v['denominator'] for v in reviewed)
            rate=D(n*100)/d
            passes=rate<=D(req['secondary_limit_pct']) if req['secondary_operator']=='<=' else rate>=D(req['secondary_limit_pct'])
            check(abs(float(rate)-s['value'])<0.00001 and passes==s['meets_limit'],'secondary arithmetic')
        if m['qualifying_outcomes'] is not None:
            reported=[sources[k] for k in ids if k in sources and sources[k].get('delivery_id') in ds
                      and sources[k].get('event')==req['success_event'] and sources[k].get('stage')=='outcome']
            count=sum(v['count'] for v in reported)
            check(count==m['qualifying_outcomes'],'qualifying outcomes')
            if count and req['objective']=='cost_per_outcome':
                check(abs(m['spend_usd']/count-m['primary']['value'])<1e-5,'primary arithmetic')
    for edit in row['creative_recommendations_json']:
        source=edit['source_id']
        check(source in ids and source in ads,'creative source is not cited')
        detail=edit['reference']
        if edit['element']=='copy':
            check(detail in (ads[source]['ad_copy'] or ''),'copy excerpt mismatch')
        elif edit['element']=='on-screen text':
            observations=trace['observations'].get(source,[])
            check(any(o.get('ocr') and o['ocr'][:180] in detail for o in observations),'OCR excerpt mismatch')
    compared=set()
    for t in row['comparisons_json']:
        if t['status']=='analyzed':
            key=t['comparison_id'];compared.add(key)
            check({x['arm_id']:set(x['delivery_ids']) for x in t['arm_results']}==arms[key],'arm membership')
        if 'estimated_cost_usd' in t:
            check(t['fits_budget']==(t['estimated_cost_usd']<=float(row['unallocated_budget_usd'])),'test affordability')
    check(compared==set(arms),'omitted completed comparison')
    return sorted(set(problems))


def evaluate(dataset,output,trace_path,destination,sample=False):
    with (dataset/('sample_marketing_requests.csv' if sample else 'marketing_requests.csv')).open() as f:
        requests={r['case_id']:r for r in csv.DictReader(f)}
    traces={r['case_id']:r for r in map(json.loads,trace_path.read_text().splitlines())}
    tables=lookup(dataset)
    results=[];seen=set()
    with output.open() as f:
        reader=csv.DictReader(f)
        if reader.fieldnames!=COLUMNS: raise ValueError('Incorrect header')
        for row in reader:
            case=row['case_id']
            if case in seen: raise ValueError(f'Duplicate {case}')
            seen.add(case)
            for k in COLUMNS:
                if k.endswith('_json'):
                    row[k]=json.loads(row[k])
                    if not isinstance(row[k],list) or not all(isinstance(v,dict) for v in row[k]):
                        raise ValueError(f'{case}: {k} must contain an object array')
            try:
                issues=verify(requests[case],row,traces[case],tables)
            except (ValueError,KeyError,TypeError,ArithmeticError) as exc:
                issues=[f'{type(exc).__name__}: {exc}']
            verdict='FAIL' if issues else 'PASS'
            results.append(f"| {case} | {verdict} | "+('; '.join(issues) if issues else
                         f"{len(row['decision_metrics_json'])} placement metrics, {len(row['allocations_json'])} bookings, "
                         f"{len(row['evidence_refs_json'])} scoped citations; checked budget, joins and comparisons.")+' |')
    if seen!=set(requests) or seen!=set(traces): raise ValueError('Case coverage mismatch')
    failed=sum('| FAIL |' in s for s in results)
    destination.write_text(f'# Evaluation\n\n{len(seen)-failed}/{len(seen)} passed the implemented checks. '
                           'These checks do not grade creative quality, every natural-language contract term, or optimality.\n\n'
                           '| Case | Verdict | Evidence and decision checks |\n|---|---|---|\n'+'\n'.join(results)+'\n')
    return failed


if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('--dataset',type=Path,default=Path('dataset'))
    ap.add_argument('--output',type=Path,default=Path('output.csv'))
    ap.add_argument('--trace',type=Path,default=Path(__file__).with_name('scored.jsonl'))
    ap.add_argument('--report',type=Path,default=Path(__file__).with_name('evaluation.md'))
    ap.add_argument('--sample',action='store_true')
    args=ap.parse_args()
    raise SystemExit(bool(evaluate(args.dataset,args.output,args.trace,args.report,args.sample)))
