"""Add case-specific decision context without treating descriptive correlations as causal."""
import re


def explain(packet,metrics,allocations,comparisons,refs):
    req=packet['request']
    q=req['question'].lower()
    notes=[]
    picked={(a['ad_variant_id'],a['scope']['scope_id']) for a in allocations}
    alts=[m for m in metrics if (m['ad_variant_id'],m['scope']['scope_id']) not in picked]
    failed=[m for m in alts if m['secondary']['meets_limit'] is False and m['primary']['value'] is not None]
    if failed:
        m=min(failed,key=lambda m:m['primary']['value'] if req['objective']=='cost_per_outcome' else -m['primary']['value'])
        s=m['secondary']
        notes.append(f"{m['ad_variant_id']} in {m['scope']['scope_id']} misses the limit at {s['value']:g}% "
                     f"against {s['limit']:g}%.")
    pending=[m for m in alts if m['secondary']['status']=='pending' or m['primary']['status']=='pending']
    if pending:
        m=pending[0]
        notes.append(f"{m['ad_variant_id']} in {m['scope']['scope_id']} still has an open reporting window.")
    references=re.findall(r'\bdelivery_\d+\b',q)
    if references:
        scope_map={s['scope_id']:s for s in packet['scopes']}
        for key in references:
            d=next((d for d in packet['deliveries'] if d['delivery_id']==key),None)
            if not d:
                notes.append(f"{key} is unavailable in the scoped cutoff records.")
                continue
            scope=scope_map[d['scope_id']]
            outcomes=[o for o in packet['outcome_reports'] if o['delivery_id']==key and o['stage']=='outcome']
            events=', '.join(sorted({o['event'] for o in outcomes}))
            for o in outcomes: refs[o['report_id']]=f"{key} reports {o['event']}: {o['count']}, {o['measurement_definition'] or 'no further definition'}."
            notes.append(f"Benchmark {key} reached {scope['audience']} in {scope['region']}; "
                         f"its outcome is {events or 'unreported'}. Apply a numeric benchmark only if "
                         f"the audience and review window match and it measures {req['success_event']}.")
    if 'install' in q or 'click' in q or 'funnel' in q:
        for m in metrics:
            if (m['ad_variant_id'],m['scope']['scope_id']) not in picked: continue
            stages=[x for x in packet['outcome_reports'] if x['delivery_id'] in m['delivery_ids']
                    and x['stage']=='funnel' and x['count'] is not None]
            if stages:
                f=max(stages,key=lambda x:x['count'])
                refs[f['report_id']]=f"{f['delivery_id']} recorded {f['count']} at {f['event']}."
                notes.append(f"{f['delivery_id']} recorded {f['count']} {f['event']}; the funded placement "
                             f"had {m['qualifying_outcomes']} qualifying outcomes across its cited deliveries.")
                break
    for c in comparisons:
        if c['status']=='proposed' and 'fits_budget' in c:
            notes.append(f"The proposed test costs ${c['estimated_cost_usd']:g} against ${c['available_for_test_usd']:g} left.")
    return notes
