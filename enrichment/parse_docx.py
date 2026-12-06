#!/usr/bin/env python3
"""Parse the co-organizer's 'Applicant companies & LinkedIn' .docx into structured JSON."""
import json, re, sys, zipfile, xml.etree.ElementTree as ET
W = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
R = '{http://schemas.openxmlformats.org/officeDocument/2006/relationships}'

def paras(cell, rels):
    """-> list of paragraphs; each paragraph = list of (text, url|None) segments"""
    out = []
    for p in cell.iter(W + 'p'):
        segs = []
        for ch in p:
            if ch.tag == W + 'r':
                segs.append((''.join(t.text or '' for t in ch.iter(W + 't')), None))
            elif ch.tag == W + 'hyperlink':
                url = rels.get(ch.get(R + 'id'))
                segs.append((''.join(t.text or '' for t in ch.iter(W + 't')), url))
        out.append(segs)
    return out

def ptext(p): return ''.join(t for t, _ in p).strip()
def links(ps): return [{'label': t.strip(), 'url': u} for p in ps for t, u in p if u]

def conf(ps, field_text):
    t = ' '.join(ptext(p) for p in ps)
    if 'Unresolved' in t: return 'unresolved'
    if 'Probable' in t: return 'probable'
    return 'supported'

def main(path):
    z = zipfile.ZipFile(path)
    rels = {r.get('Id'): r.get('Target') for r in ET.fromstring(z.read('word/_rels/document.xml.rels'))}
    body = ET.fromstring(z.read('word/document.xml')).find(W + 'body')
    meta = {'title': None, 'research_date': None}
    for p in body.findall(W + 'p'):
        t = ''.join(x.text or '' for x in p.iter(W + 't'))
        m = re.search(r'Research date\s+(.*)', t)
        if m: meta['research_date'] = m.group(1).strip()
    people = []
    for tbl in body.iter(W + 'tbl'):
        rows = tbl.findall(W + 'tr')
        head = [ptext(paras(c, rels)[0]) if paras(c, rels) else '' for c in rows[0].findall(W + 'tc')]
        if not head or not head[0].startswith('Person'):
            continue
        for tr in rows[1:]:
            c = [paras(tc, rels) for tc in tr.findall(W + 'tc')]
            person, company, li, talk = c
            texts = [ptext(p) for p in person if ptext(p)]
            name = texts[0]
            likely = next((re.sub(r'^Likely\s+', '', t) for t in texts if t.startswith('Likely ')), None)
            sheet_name = next((re.sub(r'^Sheet name:\s*', '', t) for t in texts if t.startswith('Sheet name:')), None)
            sheet_rows = [{'row': t.strip(' ,'), 'url': u} for p in person for t, u in p if u]
            comp_txt = [ptext(p) for p in company if ptext(p) and ptext(p) not in ('Probable', 'Unresolved')]
            comp_txt = [re.sub(r'(Probable|Unresolved)$', '', t).strip() for t in comp_txt]
            comp_txt = [t for t in comp_txt if t and t != 'Unresolved']
            comp_name = comp_txt[0] if comp_txt else None
            comp_detail = ' / '.join(comp_txt[1:]) or None
            li_links = links(li)
            talk_ps = [p for p in talk if ptext(p)]
            # talk cell: first paragraph(s) = title(s) (plain text), then a note, then evidence links
            plain = [ptext(p) for p in talk_ps if not any(u for _, u in p)]
            ev = links(talk_ps)
            titles, note = [], None
            if plain:
                if len(plain) == 1: titles = [plain[0]]
                else:
                    *titles, note = plain
            titles = [re.sub(r'^(\d+\.\s*|Title:\s*)', '', t).strip() for t in titles]
            people.append({
                'name': name, 'likely_name': likely, 'sheet_name': sheet_name, 'sheet_rows': sheet_rows,
                'company': comp_name, 'company_detail': comp_detail, 'company_confidence': 'unresolved' if not comp_name else conf(company, comp_name),
                'linkedin': li_links[0]['url'] if li_links else None,
                'linkedin_confidence': 'unresolved' if not li_links else conf(li, ''),
                'talk_titles': titles, 'note': note, 'evidence': ev,
            })
    return {'source': path.rsplit('/', 1)[-1], **meta, 'people': people}

if __name__ == '__main__':
    json.dump(main(sys.argv[1]), sys.stdout, ensure_ascii=False, indent=1)
