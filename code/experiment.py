"""Resolve priced test slots from dated, signed terms and the request."""
from datetime import date, datetime, timedelta
from math import ceil
import re


def first_number(pattern,text):
    found=re.search(pattern,text,re.I)
    return float(found[1]) if found else None


def calendar_date(text,year):
    match=re.search(r'\b\d{4}-\d{2}-\d{2}\b',text)
    if match: return date.fromisoformat(match[0])
    match=re.search(r'\b(January|February|March|April|May|June|July|August|September|October|November|December) (\d{1,2})\b',text)
    if match: return datetime.strptime(f'{match[0]} {year}','%B %d %Y').date()
    return None


def feasibility(packet,balance):
    req=packet['request']
    question=req['question']
    rules=sorted(packet['ad_limits'],key=lambda x:(x['effective_on'],x['reported_on']),reverse=True)
    signed=next((r for r in rules if 'day zero' in r['reason'].lower()),None)
    text=signed['reason'] if signed else question
    year=int(req['as_of'][:4])
    start=calendar_date(text,year) if signed else None
    deadline=calendar_date(question,year) if signed else None
    options=[]
    offers=re.findall(r'(Standard|Accelerated) costs (.*?)(?=\. |$)',text)
    for label,clause in offers or [('proposed',text)]:
        cost=first_number(r'\$(\d+(?:\.\d+)?) total',clause) if offers else None
        price=first_number(r'\$(\d+(?:\.\d+)?) (?:of media )?(?:per|for each) arm',clause)
        if price is not None:
            fee=first_number(r'(?:one.time |setup is |setup costs )\$(\d+)',clause) or 0
            cost=price*2+fee
        if cost is None: continue
        slot=dict(slot=label,estimated_cost_usd=cost,available_for_test_usd=balance,fits_budget=cost<=balance)
        n=first_number(r'(?:needs|must book|slot takes) (\d+)',clause)
        inventory=first_number(r'(\d+) (?:available|approved unique users) per arm',clause)
        daily=first_number(r'(\d+) (?:assigned )?per arm (?:each|per) day',clause)
        if n and inventory is not None:
            slot.update(required_per_arm=int(n),available_per_arm=int(inventory),fits_inventory=n<=inventory)
        if start and n and daily and re.search(r'two (?:more )?days after delivery',text,re.I):
            finish=start+timedelta(days=ceil(n/daily)+2)
            slot.update(start_date=str(start),delivery_days=ceil(n/daily),review_days=2,result_date=str(finish))
            if deadline: slot.update(result_deadline=str(deadline),fits_deadline=finish<=deadline)
        options.append(slot)
    if not options: return {}
    def fits(x):
        return all(x.get(k,True) for k in ('fits_budget','fits_inventory','fits_deadline'))
    best=max(options,key=lambda x:(fits(x),x.get('required_per_arm',0)))
    details=dict(best)
    if signed: details['source_id']=signed['limit_id']
    if offers: details.update(slot_options=options,selected_slot=best['slot'] if fits(best) else None)
    return details
