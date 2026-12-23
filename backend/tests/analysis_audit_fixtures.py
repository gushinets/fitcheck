"""Prepare explicit mock evidence, never classify job language or priority.

Callers supply the inventory. This test helper only locates verbatim quotations
and supplies the mandatory v2 source/link fields for prepared provider replies.
"""
from copy import deepcopy


def audit_evidence(value, audit):
    audit = deepcopy(audit)
    if 'englishRequirements' not in audit:
        return audit
    job = value.vacancy.model_dump(mode='json', by_alias=True) if hasattr(value, 'vacancy') else value
    sources = {'title': job['title'], 'description': job['description'],
        **{f'skills.{index}': skill for index, skill in enumerate(job.get('skills', []))}}
    items = audit['englishRequirements']
    for item in items:
        if 'taskSource' not in item:
            item['taskSource'] = next((field for field, text in sources.items() if text == item['taskQuote']),
                next((field for field, text in sources.items() if item['taskQuote'] in text), 'description'))
    anchor = next((item['languageContext'] for item in items if item.get('languageContext')), None)
    if anchor is None and items:
        first = items[0]
        anchor = {'source': first['taskSource'], 'quote': first['taskQuote']}
        if anchor['source'] not in sources or anchor['quote'] not in sources[anchor['source']]:
            anchor = {'source': 'title', 'quote': sources['title']}
    for item in items:
        if 'languageContext' not in item:
            item['languageContext'] = deepcopy(anchor)
    return audit
