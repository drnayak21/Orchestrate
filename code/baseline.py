"""Conservative baseline for comparable, single-delivery cost-per-outcome placements."""
from collections import Counter
from decimal import Decimal as D, ROUND_DOWN


def settled(rows, date):
    if len(rows) != 1:
        return None
    row = rows[0]
    return row if not row['settles_on'] or row['settles_on'] <= date else None


def plan(packet):
    req = packet['request']
    remaining = D(req['budget_usd'])
    allocations = []
    if req['objective'] != 'cost_per_outcome':
        return allocations, remaining
    scopes = {s['scope_id']: s for s in packet['scopes'] if s['eligible']}
    room = {k: D(str(s['max_spend_usd'])) for k,s in scopes.items() if s['max_spend_usd'] is not None}
    client = {a['ad_id'] for a in packet['ads'] if a['ad_source']=='campaign' and a['campaign_id']==req['campaign_id']}
    counts = Counter((d['scope_id'], d['ad_id']) for d in packet['deliveries'])
    candidates = []
    for d in packet['deliveries']:
        scope, ad, delivery = d['scope_id'], d['ad_id'], d['delivery_id']
        if scope not in room or ad not in client or counts[scope, ad] != 1:
            continue
        outcome = settled([r for r in packet['outcome_reports'] if r['delivery_id']==delivery
                           and r['stage']=='outcome' and r['event']==req['success_event']], req['as_of'])
        secondary = settled([r for r in packet['secondary_reports'] if r['delivery_id']==delivery
                             and r['metric']==req['secondary_metric']], req['as_of'])
        if not outcome or not outcome['count'] or not secondary or not secondary['denominator'] or secondary['numerator'] is None:
            continue
        rate = D(100)*secondary['numerator']/secondary['denominator']
        limit = D(req['secondary_limit_pct'])
        if not {'<=':rate<=limit, '>=':rate>=limit}.get(req['secondary_operator'], False):
            continue
        cost = D(str(d['spend_usd']))/outcome['count']
        cap = room[scope]
        for rule in packet['ad_limits']:
            if (rule['scope_id'], rule['ad_id']) == (scope, ad):
                if rule['max_spend_usd'] is not None:
                    cap = min(cap, D(str(rule['max_spend_usd'])))
                if rule['remaining_capacity'] is not None:
                    cap = min(cap, cost*D(str(rule['remaining_capacity'])))
        if cost > 0:
            candidates.append((cost, scope, ad, cap))
    for cost, scope, ad, cap in sorted(candidates):
        amount = min(remaining, room[scope], cap).quantize(D('.01'), rounding=ROUND_DOWN)
        if amount > 0:
            allocations.append((ad, scope, amount))
            remaining -= amount
            room[scope] -= amount
    return allocations, remaining
