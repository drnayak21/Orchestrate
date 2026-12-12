"""Generate submission CSV and per-case machine-readable agent traces."""
import argparse
import csv
import json
from pathlib import Path
from analysis_tools import comparison_tool, creative_tool, propose, recommendation
from decision import decide
from creative import inspect_asset
from evidence import load_case
from explanation import explain

HEADER='case_id allocations_json unallocated_budget_usd decision_metrics_json creative_recommendations_json comparisons_json evidence_refs_json rationale'.split()


def run_case(dataset,case,sample):
    packet=load_case(dataset,case,sample)
    before=inspect_asset.cache_info().misses
    obs=creative_tool(packet,dataset)
    media_calls=inspect_asset.cache_info().misses-before
    a,left,metrics,refs=decide(packet,obs)
    tests=comparison_tool(packet,refs)
    edit=recommendation(packet,obs,a,refs)
    future=propose(packet,edit,left)
    if future:
        tests.append(future)
        if 'source_id' in future:
            rule=next(x for x in packet['ad_limits'] if x['limit_id']==future['source_id'])
            refs[rule['limit_id']]=rule['reason']
    regions={s['scope_id']:s['region'] for s in packet['scopes']}
    summary=[]
    for x in a:
        ad=x['ad_variant_id']; scope=x['scope']['scope_id']
        m=next(m for m in metrics if m['scope']==x['scope'] and m['ad_variant_id']==ad)
        s=m['secondary']; p=m['primary']
        summary.append(f"{regions[scope]}: book {ad} for ${x['allocation_usd']:g}; {p['name']} "
                       f"{p['value']:g} {p['unit']}, {s['name']} {s['value']:g}% "
                       f"({s['operator']} {s['limit']:g}%).")
    if left:
        holds=list(dict.fromkeys(m['clearance_note'] for m in metrics if 'clearance_note' in m))
        summary.extend(holds)
        summary.append(f"Hold ${left:g}. Revisit when eligible capacity or settled qualifying evidence changes.")
    for seg in packet['video_segment_metrics']:
        starts=seg['playbacks_at_start']
        if starts:
            refs[seg['segment_report_id']]=(f"{seg['delivery_id']} {seg['segment_start_ms']}–{seg['segment_end_ms']}ms: "
                f"{100*seg['cta_clicks']/starts:.2f} CTA clicks per 100 starting playbacks.")
    summary.extend(explain(packet,metrics,a,tests,refs))
    evidence=[dict(source_id=k,detail=v) for k,v in refs.items()]
    row=dict(zip(HEADER,[case,a,left,metrics,[edit] if edit else [],tests,evidence,' '.join(summary)]))
    trace=dict(case_id=case,as_of=packet['request']['as_of'],objective=packet['request']['objective'],
               tools=['load_case','creative_tool','decide','comparison_tool','recommendation','propose'],
               retrieved={k:[r[next(iter(r))] for r in v] for k,v in packet.items() if isinstance(v,list)},
               media_inspections=media_calls,retrieval_fits=int(edit is not None),
               observations=obs,used_sources=list(refs),funded=a,unallocated=left)
    return row,trace


def run(dataset,output,traces,sample=False):
    source='sample_marketing_requests.csv' if sample else 'marketing_requests.csv'
    traces.parent.mkdir(parents=True,exist_ok=True)
    with (dataset/source).open() as requests,output.open('w',encoding='utf-8',newline='') as out,traces.open('w',encoding='utf-8') as log:
        writer=csv.DictWriter(out,HEADER,lineterminator='\n')
        writer.writeheader()
        for req in csv.DictReader(requests):
            row,trace=run_case(dataset,req['case_id'],sample)
            log.write(json.dumps(trace,ensure_ascii=False)+'\n')
            writer.writerow({k:json.dumps(v,ensure_ascii=False,separators=(',',':'),allow_nan=False)
                             if k.endswith('_json') else v for k,v in row.items()})


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--dataset',type=Path,default=Path('dataset'))
    parser.add_argument('--output',type=Path,default=Path('output.csv'))
    parser.add_argument('--traces',type=Path,default=Path(__file__).parent/'evaluation/scored.jsonl')
    parser.add_argument('--sample',action='store_true')
    args=parser.parse_args()
    run(args.dataset,args.output,args.traces,args.sample)
