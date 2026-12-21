"""Append maintenance headers atomically, retaining the site's existing editors."""
import secrets
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from cscore import config, schema, setup
from cscore.google import GoogleSheets


def changes(api, sid):
    sheets = {s['title']:s for s in api.get_meta(sid)['sheets']}
    requests = []
    for name in ('사이트', '커스터마이징', '설치이력'):
        head = schema.TABS[name]
        if name not in sheets:
            if name != '설치이력':
                raise ValueError(name)
            index = secrets.randbelow(2000000000) + 1
            requests.append({'addSheet':{'properties':{'sheetId':index,'title':name,'gridProperties':{'frozenRowCount':1}}}})
            requests.append({'addProtectedRange':{'protectedRange':{
                'range':{'sheetId':index,'startColumnIndex':0,'endColumnIndex':len(head)},
                'editors':editors,'description':'설치이력 CS','warningOnly':False}}})
            requests.append(setup._validation_request(index, head.index('종류'), schema.INSTALL_KINDS))
            cur = []
        else:
            sheet = sheets[name]
            index = sheet['sheetId']
            cur = api.values_get(sid, name)[0]
            if not cur or head[:len(cur)] != cur:
                raise ValueError(name)
            p, = sheet['protectedRanges']
            rg = p['range']
            if rg.get('startColumnIndex',0) or rg.get('endColumnIndex') != len(cur) or p.get('warningOnly') or 'endRowIndex' in rg:
                raise ValueError('unexpected protection')
            if name == '사이트':
                editors = p['editors']
            if len(cur) == len(head):
                continue
            requests.append({'updateProtectedRange':{'protectedRange':{
                'protectedRangeId':p['protectedRangeId'],'range':dict(rg,endColumnIndex=len(head))},'fields':'range'}})
        requests.append({'updateCells':{'start':{'sheetId':index,'rowIndex':0,'columnIndex':len(cur)},
            'rows':[{'values':[{'userEnteredValue':{'stringValue':v}} for v in head[len(cur):]]}],
            'fields':'userEnteredValue'}})
    return requests


if __name__ == '__main__':
    api, sid = GoogleSheets(), config.load(required=True)['sheet_id']
    batch = changes(api, sid)
    if batch and sys.argv[1:] == ['--apply']:
        api.batch_update(sid, batch)
        batch = changes(api, sid)
    print('remaining', [next(iter(r)) for r in batch])
