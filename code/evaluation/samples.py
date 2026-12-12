"""Compare only the allocation component against organizer-provided worked plans."""
import argparse
import csv
import json
from decimal import Decimal


def load(path):
    with open(path) as f:
        records={}
        for r in csv.DictReader(f):
            allocations=json.loads(r['allocations_json'],parse_float=Decimal)
            records[r['case_id']]=(sorted((a['ad_variant_id'],a['scope']['scope_id'],a['allocation_usd'])
                                         for a in allocations),Decimal(r['unallocated_budget_usd']))
        return records


if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('predictions')
    ap.add_argument('reference')
    args=ap.parse_args()
    pred,ref=load(args.predictions),load(args.reference)
    misses={case for case in pred.keys()|ref.keys() if pred.get(case)!=ref.get(case)}
    print(f'{len(ref)-len(misses)}/{len(ref)} matching allocation sets and unallocated balances.')
    if misses: print('Review:',', '.join(sorted(misses)))
    raise SystemExit(bool(misses))
