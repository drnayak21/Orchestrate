"""Retrieve relevant creative evidence and interpret run-time comparisons."""
from collections import defaultdict
from pathlib import Path
import re

from sklearn.feature_extraction.text import TfidfVectorizer

from creative import inspect_asset
from decision import metric
from experiment import feasibility


def relevance(query, texts):
    if not texts:
        return []
    model = TfidfVectorizer(analyzer='char_wb', ngram_range=(3,5), sublinear_tf=True)
    matrix = model.fit_transform([query, *texts])
    return (matrix[1:] @ matrix[0].T).toarray().ravel().tolist()


def creative_tool(packet, dataset):
    question=packet['request']['question']
    ads=packet['ads']
    observations={}
    for ad in ads:
        key=ad['ad_id']
        linked=ad['media_path']
        if not linked:
            continue
        ids={d['delivery_id'] for d in packet['deliveries'] if d['ad_id']==key}
        segments=[s for s in packet['video_segment_metrics'] if s['delivery_id'] in ids]
        seconds={0}
        for s in segments:
            seconds.add(round((s['segment_start_ms']+s['segment_end_ms'])/2000,2))
        observations[key]=[]
        for asset in linked.splitlines():
            path=(dataset/asset.strip()).resolve()
            if not path.is_relative_to((dataset/'media').resolve()):
                continue
            times=sorted(seconds) if path.suffix.lower() in {'.mp4','.webm','.mov'} else [0]
            for t in times:
                observations[key].append(dict(inspect_asset(path,t),asset=asset.strip()))
    return observations


def comparison_tool(packet, refs):
    groups=defaultdict(lambda:defaultdict(list))
    deliveries={d['delivery_id']:d for d in packet['deliveries']}
    for row in packet['ab_tests']:
        groups[row['comparison_id']][row['arm_id']].append(row)
    comparisons=[]
    for key,arms in groups.items():
        results=[]
        for arm,rows in sorted(arms.items()):
            ds=[deliveries[k] for k in dict.fromkeys(x['delivery_id'] for x in rows)]
            m,_,_,sources=metric(packet,ds)
            refs.update(sources)
            results.append(dict(arm_id=arm,ad_variant_ids=sorted({x['ad_id'] for x in ds}),
                                **{k:m[k] for k in ['delivery_ids','spend_usd','qualifying_outcomes','primary','secondary']}))
        varied=list(dict.fromkeys(x['changed_element'] for rows in arms.values() for x in rows if x['changed_element']))
        fixed=list(dict.fromkeys(x['held_fixed'] for rows in arms.values() for x in rows if x['held_fixed']))
        notes=[]
        for a in results:
            p,s=a['primary'],a['secondary']
            outcome={True:'passes',False:'fails',None:'unresolved'}[s['meets_limit']]
            notes.append(f"{a['arm_id']}: {p['name']} {p['value'] if p['value'] is not None else p['status']}; "
                         f"{s['name']} {s['value'] if s['value'] is not None else s['status']} ({outcome}).")
        decision='Compare the delivered packages; attribute an individual change only where assignment isolated it.'
        refs[key]='Recorded assignment and delivery membership for '+', '.join(arms)
        comparisons.append(dict(status='analyzed',comparison_id=key,arms=list(arms),held_fixed=fixed,
                                varied=varied,arm_results=results,finding=' '.join(notes+[decision])))
    return comparisons


def propose(packet, creative, left):
    req=packet['request']; q=req['question']
    if not re.search(r'\b(test|follow.up|experiment|what to change|result by|A/B)\b',q,re.I) and not any('day zero' in x['reason'] for x in packet['ad_limits']):
        return None
    prompts=[s.strip() for s in re.split(r'(?<=[.?!])\s+',q)
             if re.search(r'propose|design|hypothesis|draft creative question|recommend a test|test whether',s,re.I)]
    change=next(iter(prompts),creative['proposed_change'] if creative else 'Lead with the qualifying action from the brief.')
    test=dict(status='proposed',comparison_id=None,arms=['current approved version','one edited version'],
              varied=[change],held_fixed=['eligible audience','placement','offer','spend per arm','attribution and review window'],
              decision_rule=f"Switch only if {req['objective']} improves after both arms settle and "
                            f"{req['secondary_metric']} {req['secondary_operator']} {req['secondary_limit_pct']}%.")
    test.update(feasibility(packet,left))
    return test


def recommendation(packet, observations, allocations, refs):
    q=packet['request']['question']
    if not re.search(r'creative|artwork|copy|opening|test\b|edit|footage|image|video|peer',q,re.I):
        return None
    peer=bool(re.search(r'peer creative|idea from the peer',q,re.I))
    funded={a['ad_variant_id'] for a in allocations}
    options=[]
    for a in packet['ads']:
        if peer == (a['ad_source']=='campaign'): continue
        for line in (a['ad_copy'] or '').splitlines():
            if line.strip(): options.append((a['ad_id'],'copy',line[:350]))
        for obs in observations.get(a['ad_id'],[]):
            if len(obs.get('ocr',''))>=5:
                detail=obs['ocr'][:180]
                if obs['second'] is not None: detail=f"{obs['second']:.2f}s: {detail}"
                detail=f"{Path(obs['asset']).name} — {detail}" 
                options.append((a['ad_id'],'on-screen text',detail))
    if not options: return None
    scores=relevance(q,[x[2] for x in options])
    i=max(range(len(options)),key=lambda i:scores[i]+0.05*(options[i][0] in funded)
          +0.08*(options[i][1]=='on-screen text'))
    ad,element,detail=options[i]
    refs[ad]=f'{element} in supplied creative: {detail}'
    event=packet['request']['success_event'].replace('_',' ')
    return dict(ad_variant_id=None if peer else ad,element=element,reference=detail,source_id=ad,
                proposed_change=f'Test a first line that states the next step toward {event}. '
                                f'Use this excerpt from {ad} as the control reference: “{detail}”.')
