"""Seed-specific saved receipt fields shared by scripted and physical checks."""
import copy
from .access_contract import require


def add_receipts(raw, compiled):
    if not compiled:return raw
    from bymlw import loads,dumps,U64
    from hashes import murmur3
    data,meta=loads(raw);before=copy.deepcopy(data)
    hashes={int(r['Hash']) for rows in data['Data'].values() if isinstance(rows,list) for r in rows if isinstance(r,dict) and 'Hash' in r}
    template=next(r for r in data['Data']['Bool'] if r['Hash']==murmur3(b'IsGet.Item_Boomerang'))
    require(template['SaveFileIndex']==0 and template['ResetTypeValue']==8,'Saved check semantics changed')
    expression=next(r for r in data['Data']['BoolExp'] if r['Hash']==murmur3(b'DodongoCavern_OpenedDodongoMouth'))
    require(expression['Values']==[[0,1082656410],[0,2461077734],[3]] and expression['SaveFileIndex']==-1 and expression['ResetTypeValue']==0,'Receipt predicate template changed')
    for rec in compiled:
        for key in ('flag','expression'):
            h=murmur3(rec[key].encode());require(h and h not in hashes,'Reward marker hash collision');hashes.add(h)
            row=copy.deepcopy(template if key=='flag' else expression);row['Hash']=type(row['Hash'])(h)
            if key=='flag':row['DefaultValue']=False
            else:row['Values']=[[U64(0),U64(rec['hash'])]]
            data['Data']['Bool' if key=='flag' else 'BoolExp'].append(row)
    changed=dumps(data,**meta);decoded,_=loads(changed);require(decoded==data,'Reward GameData roundtrip failed')
    for key in ('Bool','BoolExp'):del decoded['Data'][key][-len(compiled):]
    require(decoded==before,'Existing save fields changed')
    return changed
