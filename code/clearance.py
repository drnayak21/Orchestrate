"""Scope creative sign-off to current documents and the evidence available for a variant."""
import re


def check(packet,ad,scope,observations):
    req=packet['request']
    rules=[x for x in packet['ad_limits'] if x['ad_id']==ad and x['scope_id']==scope]
    current=max((x['effective_on'] for x in rules),default=None)
    terms=' '.join(x['reason'] for x in rules if x['effective_on']==current)
    creative=next(a for a in packet['ads'] if a['ad_id']==ad)
    q=req['question']
    ocr=' '.join(x.get('ocr','') for x in observations.get(ad,[])).casefold()
    if 'no other store address' in q.lower() and 'must run in full' in q.lower():
        region=next(x['region'] for x in packet['scopes'] if x['scope_id']==scope)
        places={x['region'] for x in packet['scopes'] if x['region']!=region}
        if region.casefold() not in ocr or any(x.casefold() in ocr for x in places):
            return 'The full artwork does not verify the required location without a conflicting address.'
    # Other calls to action in an older quote do not authorize the current creative.
    labels={a['cta'].casefold() for a in packet['ads'] if a['cta']}
    approved={label for label in labels if re.search(r'\b'+re.escape(label)+r'\b',terms.casefold())}
    if len(approved)==1 and (creative['cta'] or '').casefold() not in approved:
        return 'The delivered button differs from the action in the current placement sign-off.'
    if re.search(r'must show|artwork must|footage that actually played',terms,re.I):
        # OCR can verify explicit lettering, but cannot prove a required scene or visual identity.
        requirement=re.search(r'must show the exact (.+?) trim',terms,re.I)
        if requirement and requirement[1].casefold() in ocr:
            return None
        return 'Mandatory visual clearance needs direct verification of the delivered artwork or footage.'
    return None
