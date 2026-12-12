"""Evaluate historical results, protect the secondary metric, then fill eligible placements."""
from collections import defaultdict
from decimal import Decimal as D, ROUND_DOWN
import re


def number(x):
    return None if x is None else float(round(x, 5))


def latest(rows, field):
    if not rows:
        return None
    date = max(x[field] for x in rows)
    versions = [x for x in rows if x[field] == date]
    return versions[0] if len(versions) == 1 else None


def observations(packet, ds):
    req = packet['request']
    chosen = {'primary': [], 'secondary': []}
    refs = {}
    for d in ds:
        key = d['delivery_id']
        refs[key] = f"{d['ad_id']} in {d['scope_id']}: ${d['spend_usd']} spent."
        for role, table, field, value in [('primary','outcome_reports','event',req['success_event']),
                                          ('secondary','secondary_reports','metric',req['secondary_metric'])]:
            rows = [x for x in packet[table] if x['delivery_id']==key and x[field]==value
                    and (role=='secondary' or x['stage']=='outcome')]
            row = latest(rows, 'reported_on')
            chosen[role].append(row)
            if row:
                result = row['count'] if role=='primary' else f"{row['numerator']}/{row['denominator']}"
                refs[row['report_id']] = f"{key}: {value}, {result}, reported {row['reported_on']}."
    def status(rows, field):
        if any(x is None for x in rows):
            return 'unavailable'
        if any((x['settles_on'] or '') > req['as_of'] or x[field] is None for x in rows):
            return 'pending'
        return 'confirmed'
    outs, reviews = chosen.values()
    primary = status(outs,'count')
    secondary = status(reviews,'numerator')
    if len({x['measurement_definition'] for x in outs if x}) > 1:
        primary = 'unavailable'
    if len({x['window_days'] for x in reviews if x}) > 1 or any(x and not x['denominator'] for x in reviews):
        secondary = 'unavailable'
    n = sum(x['count'] for x in outs) if primary=='confirmed' else None
    num = sum(x['numerator'] for x in reviews) if secondary=='confirmed' else None
    den = sum(x['denominator'] for x in reviews) if secondary=='confirmed' else None
    return sum(D(str(d['spend_usd'])) for d in ds), n, num, den, primary, secondary, refs


def unit_value(req, ad):
    if req['outcome_value_usd']:
        return D(req['outcome_value_usd']) - D(req['incentive_cost_usd'] or '0')
    for sentence in req['question'].split('. '):
        dates = re.findall(r'\d{4}-\d\d-\d\d', sentence)
        if dates and max(dates)>req['as_of']:
            continue
        for amount, key in re.findall(r'\$(\d+(?:\.\d+)?) (?:per qualifying unit )?for (ad_\d+)',sentence):
            if key==ad:
                return D(amount)
    return None


def metric(packet, ds):
    req=packet['request']
    spend,n,num,den,ps,ss,refs=observations(packet,ds)
    ad=ds[0]['ad_id']
    obj=req['objective']
    cpo=spend/n if n else None
    value=cpo
    if obj=='max_confirmed_outcomes':
        value=n
    elif obj=='net_value':
        unit=unit_value(req,ad)
        value=n*unit-spend if unit is not None and n is not None else None
    rate=D(100)*num/den if den else None
    limit=D(req['secondary_limit_pct'])
    passed=None if rate is None else (rate<=limit if req['secondary_operator']=='<=' else rate>=limit)
    bounds={}
    audit=re.search(r'(\d+) misroutes? among the (\d+) adjudicated',req['question'])
    cohort=re.search(r'fixed (\d+)-checkout cohort',req['question'])
    if audit and cohort and ss=='pending' and 'worst-case' in req['question']:
        confirmed,reviewed=map(int,audit.groups())
        total=int(cohort[1])
        if 0<=confirmed<=reviewed<=total and total>0:
            low=D(100)*confirmed/total
            high=D(100)*(confirmed+total-reviewed)/total
            bounds=dict(best_case_pct=number(low),worst_case_pct=number(high),
                        additional_misroutes_allowed=int(limit*total/100)-confirmed)
            passed=high<=limit
            rate=high
            ss='partial_window'
    record=dict(ad_variant_id=ad,scope={'scope_id':ds[0]['scope_id']},spend_usd=number(spend),
                qualifying_outcomes=n,delivery_ids=[d['delivery_id'] for d in ds],
                primary=dict(name=obj,value=number(value),unit='count' if obj=='max_confirmed_outcomes' else 'USD',
                             status='unavailable' if value is None and ps=='confirmed' else ps),
                secondary=dict(name=req['secondary_metric'],value=number(rate),unit='percent',status=ss,
                               numerator=num,denominator=den,operator=req['secondary_operator'],
                               limit=float(limit),meets_limit=passed,**bounds))
    return record,cpo,value,refs


def decide(packet, observations=None):
    from clearance import check
    r=packet['request']
    question=r['question']
    scopes={s['scope_id']:s for s in packet['scopes']}
    ads={a['ad_id']:a for a in packet['ads']}
    grouped=defaultdict(list)
    for d in packet['deliveries']:
        grouped[d['scope_id'],d['ad_id']].append(d)
    remaining=D(r['budget_usd'])
    room={k:D(str(s['max_spend_usd'] or 0)) for k,s in scopes.items()}
    refs={r['case_id']:f"Budget ${remaining}; cutoff {r['as_of']}; qualifying event {r['success_event']}."}
    metrics,candidates,allocations=[],[],[]
    minimum=re.search(r'at least (\d+) confirmed outcomes',question,re.I)
    block='no partial blocks' in question.lower()
    shares=re.findall(r'shared cap published and effective on ([\d-]+) (?:was|is) \$(\d+)',question,re.I)
    shared=min(remaining,D(max((pair for pair in shares if pair[0]<=r['as_of']),default=('',str(remaining)))[1]))
    members=re.search(r'shared cap covers (ad_\d+) and (ad_\d+)',question)
    for (scope,ad),ds in grouped.items():
        m,cost,value,evidence=metric(packet,ds)
        metrics.append(m)
        refs.update(evidence)
        s=scopes[scope]
        refs[scope]=f"{s['region']}, {s['audience']}; eligible={s['eligible']}, scope cap ${room[scope]}."
        if not s['eligible'] or ads[ad]['ad_source']!='campaign' or ads[ad]['campaign_id']!=r['campaign_id']:
            continue
        hold=check(packet,ad,scope,observations or {})
        if hold:
            m['clearance_note']=hold
            continue
        if not cost or value is None or m['secondary']['meets_limit'] is not True:
            continue
        if minimum and m['qualifying_outcomes']<int(minimum[1]):
            continue
        cap=room[scope]
        limits=[x for x in packet['ad_limits'] if x['scope_id']==scope and x['ad_id']==ad]
        newest=max((x['effective_on'] for x in limits),default=None)
        quote=None
        for rule in limits:
            if rule['effective_on']!=newest:
                continue
            refs[rule['limit_id']]=rule['reason']
            if rule['max_spend_usd'] is not None:
                quote=D(str(rule['max_spend_usd']))
                cap=min(cap,quote)
            if rule['remaining_capacity'] is not None:
                cap=min(cap,cost*D(str(rule['remaining_capacity'])))
        rank=-cost
        if block:
            if not quote or quote>min(cap,remaining):
                continue
            rank=int(quote/cost)
            m['projected_outcomes']=rank
        elif r['objective']=='net_value':
            if value<=0: continue
            rank=value/D(str(m['spend_usd']))
        elif r['objective']=='max_confirmed_outcomes':
            rank=value
        candidates.append((-rank,scope,ad,cap))
    for _,scope,ad,cap in sorted(candidates):
        amount=min(remaining,room[scope],cap)
        if members and ad in members.groups():
            amount=min(amount,shared)
        amount=amount.quantize(D('.01'),rounding=ROUND_DOWN)
        if amount<=0: continue
        allocations.append(dict(ad_variant_id=ad,scope={'scope_id':scope},allocation_usd=float(amount)))
        remaining-=amount
        room[scope]-=amount
        if members and ad in members.groups(): shared-=amount
        if block: break
    return allocations,float(remaining),metrics,refs
