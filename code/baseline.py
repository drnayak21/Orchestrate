"""Conservative baseline for comparable cost-per-outcome placements."""
from collections import defaultdict
from decimal import Decimal as D, ROUND_DOWN


def settled(rows, date):
    if len(rows) != 1:
        return None
    row = rows[0]
    return row if not row['settles_on'] or row['settles_on'] <= date else None


def pooled_metrics(packet, deliveries):
    """Combine counts only when every delivery has comparable settled evidence."""
    req = packet['request']
    definitions = set()
    seen = set()
    spend = D(0)
    outcomes = numerator = denominator = 0
    for delivery in deliveries:
        key = delivery['delivery_id']
        if key in seen:
            return None
        seen.add(key)
        outcome = settled([r for r in packet['outcome_reports']
                           if r['delivery_id'] == key and r['stage'] == 'outcome'
                           and r['event'] == req['success_event']], req['as_of'])
        secondary = settled([r for r in packet['secondary_reports']
                             if r['delivery_id'] == key and r['metric'] == req['secondary_metric']],
                            req['as_of'])
        if not outcome or not secondary or outcome['count'] is None:
            return None
        if secondary['numerator'] is None or not secondary['denominator']:
            return None
        definitions.add((outcome['measurement_definition'], secondary['window_days']))
        spend += D(str(delivery['spend_usd']))
        outcomes += outcome['count']
        numerator += secondary['numerator']
        denominator += secondary['denominator']
    if len(definitions) != 1 or not outcomes:
        return None
    return spend / outcomes, D(100) * numerator / denominator


def plan(packet):
    req = packet['request']
    remaining = D(req['budget_usd'])
    allocations = []
    if req['objective'] != 'cost_per_outcome':
        return allocations, remaining
    scopes = {s['scope_id']: s for s in packet['scopes'] if s['eligible']}
    room = {k: D(str(s['max_spend_usd'])) for k,s in scopes.items() if s['max_spend_usd'] is not None}
    client = {a['ad_id'] for a in packet['ads'] if a['ad_source']=='campaign' and a['campaign_id']==req['campaign_id']}
    groups = defaultdict(list)
    for delivery in packet['deliveries']:
        groups[delivery['scope_id'], delivery['ad_id']].append(delivery)
    candidates = []
    for (scope, ad), deliveries in groups.items():
        if scope not in room or ad not in client:
            continue
        totals = pooled_metrics(packet, deliveries)
        if totals is None:
            continue
        cost, rate = totals
        limit = D(req['secondary_limit_pct'])
        if not {'<=':rate<=limit, '>=':rate>=limit}.get(req['secondary_operator'], False):
            continue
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
