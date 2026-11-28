"""One paid AP check per physical main-world seller, isolated from trade and shelf events."""
import binascii
import copy
import hashlib
import json
import struct
from pathlib import Path

from .access_contract import require
from .event_effects import emit_effect
from .reward_compiler import receipt, resolve_reward
from .reward_events import clone_parameters, editor_class

SITES=json.loads(Path(__file__).with_name('vendor_sites.json').read_text())
PINS=json.loads(Path(__file__).with_name('vendor_sources.json').read_text())
SCRUB='Enemy_Scrub_Business_Common'
GRANNY='Npc_Hylia_053_Adult'
MESSAGE_FILE='EventFlowMsg/'+GRANNY
END=65535


def sale_graph(raw, donors, row, repeat=END):
    """Build an isolated confirmation, payment, item effect and permanent receipt."""
    from .dungeon_items import event_grant
    ed=editor_class()(raw)
    def node(flow,index,overrides,next_node,speaker=None):
        event=flow.event(index)
        actor=flow.actors()[event['actor']]
        ai=ed.system_actor(flow,speaker or actor['name'])
        switch=event['type']=='switch'
        member=actor['queries' if switch else 'actions'][event['query' if switch else 'action']]
        method=ed.add_switch if switch else ed.add_action
        params=clone_parameters(ed,flow,event['params'],overrides) if event['params'] else 0
        return method(ai,ed.member(ai,member,switch),params,next_node)
    granny=donors[GRANNY]
    pouch=donors['GetPouchContent']
    setter=donors['Defeat_Ganon']
    shop=donors['SimpleShop']
    def flag(name,yes,no):
        return node(pouch,16,{'GameDataName':name+'_Exp'},[(0,yes),(1,no)])
    def mark(name,nxt):
        return node(setter,29,{'GameDataName':name,'Value':True},nxt)
    def grant(actor,count,nxt):
        return node(pouch,0,dict(Actor=actor,Num=count,IsGetEvent=False,IsEquipDIrect=False,
                                 IsSetMessageTargetActorName=False),nxt)
    def owned(name,yes,no):
        return node(donors['Animal_Cow'],35,{'GameDataName':name},[(0,yes),(1,no)])
    speaker='Enemy_Scrub_Business' if row['category']=='scrub' else 'Npc_EventStarter'
    def say(label,next_node,choice=False):
        overrides={'MessageId':MESSAGE_FILE+':'+label}
        if choice:overrides.update(ChoiceCancelNo=1,ChoiceDefaultNo=1)
        return node(granny,83 if choice else 11,overrides,next_node,speaker)
    close=node(shop,38,{},node(shop,1,{},END))
    complete=node(shop,19,{},END)
    success=node(shop,38,{},node(shop,1,{},complete))
    done=mark(row['flag'],success)
    effect=emit_effect(row['actor'],row['amount'],done,grant,owned,
                       lambda descriptor,nxt:event_grant(ed,descriptor,setter,nxt))
    charge=node(shop,40,{},effect)
    price=node(granny,151,{'Value':row['vendor_price']},charge)
    enough=node(granny,13,{'Value':row['vendor_price']},
                [(0,mark(row['intent'],price)),(1,say('APVendorFunds',close))])
    choice=node(granny,10,{},[(0,enough),(1,close)])
    offer=say('APVendor'+str(row['id']),choice,True)
    sold=say('APVendorSold',close) if repeat==END else repeat
    guard=flag(row['flag'],sold,flag(row['intent'],say('APVendorInterrupted',close),offer))
    return ed,guard


def rename_chart(raw,name):
    """Rename a one-chart BFEVFL and update its single-key Patricia dictionary."""
    from evfledit import FlowEditor
    from evfl import Flow
    ed=FlowEditor(raw)
    table=struct.unpack_from('<Q',raw,0x30)[0]
    require(raw[table:table+8]==b'DIC \x01\0\0\0','Expected one scrub chart')
    bit=struct.unpack_from('<I',raw,table+24)[0]
    require(bit<8 and (ord(name[-1]) & ((1<<(bit+1))-1))==1<<bit,'Incompatible chart lookup key')
    pointer=ed.string(name)
    out=bytearray(ed.build())
    for pos in (ed.fc+32,table+32):struct.pack_into('<Q',out,pos,pointer)
    struct.pack_into('<I',out,16,pointer+2)
    require(Flow(out).name==name,'Private scrub chart name mismatch')
    return bytes(out)


def compile_vendors(root,reader,outputs,inputs,plan):
    report={'compiled':[],'pending':[],'languages':[]}
    selected=[r for r in plan['placements'] if r['location'] in SITES]
    if not selected:return report
    from bymlw import loads,dumps
    from evfl import Flow
    from hashes import murmur3
    from reader import parse_sarc
    import vendor_msbt
    from .chest_marker import patch_sizes
    from .collection_effects import validate_effect_fields
    from .native_resources import replace_pack_members
    from .reward_receipts import add_receipts
    from .reward_contract import validate_rewards
    from .dungeon_chests import SOURCES as tables

    validate_rewards(plan)
    root=Path(root)
    updates,pins,growth,additions={},{},{},{}
    def read(rel,pin=None):
        original=reader.decompress((root/rel).read_bytes())
        pins[rel]=hashlib.sha256(original).hexdigest()
        require(pin is None or pin==pins[rel],'Vendor source changed: '+rel)
        return reader.decompress(outputs[rel]) if rel in outputs else original
    def save(rel,raw,new):
        updates[rel]=new
        key=rel.removesuffix('.zs')
        if key.startswith('EventFlow/'):key='Event/'+key
        growth[key]=len(new)-len(raw)
    def flowpath(name):
        rel='EventFlow/'+name+'.bfevfl.zs'
        return rel if (root/rel).is_file() else 'Event/'+rel
    donors={n:Flow(read(flowpath(n),PINS[n])) for n in PINS}
    budget_path=next(root.glob('System/Resource/ResourceSizeTable.Product.*.rsizetable.zs')).relative_to(root).as_posix()
    budget=read(budget_path)
    sizes=dict(struct.iter_unpack('<II',budget[22:22+8*struct.unpack_from('<I',budget,14)[0]]))
    selected_names={r['location'] for r in selected}
    maps,registers,marks={},{},[]
    def table(rel,pin):
        raw=read(rel,pin)
        data,fmt=loads(raw)
        return raw,data,fmt
    if any(SITES[r['location']]['category']=='scrub' for r in selected):
        for typ in ('EventSetting','GameAnalyzedEventInfo'):
            rel='RSDB/'+typ+'.Product.111.rstbl.byml.zs'
            registers[typ]=(rel,*table(rel,tables[rel]))
    messages={'APVendorSold':b'This Archipelago offer is sold out.',
              'APVendorFunds':b'You need more rupees for this offer.',
              'APVendorInterrupted':b'This purchase is pending. No further payment will be taken.'}
    for placement in selected:
        name=placement['location']
        spec=SITES[name]
        require('vendor_price' in placement,'Vendor price missing: '+name)
        local=placement['recipient']==plan['slot']
        try:effect,amount=resolve_reward(placement['item'],local)
        except ValueError as err:
            report['pending'].append(dict(location=name,reason=str(err)))
            continue
        rec=receipt(plan,placement)
        row=dict(placement,**rec,intent=rec['flag']+'_Intent',actor=effect,amount=amount,
                 category=spec['category'],delivery='native_local' if local else 'remote_check_only',
                 runtime_verified=False)
        label='APVendor'+str(row['id'])
        item=''.join(c for c in row['item'] if c.isprintable())
        from .presentation import owner
        recipient=owner(row,plan)
        messages[label]=f"Buy {item} for {recipient}?\nPrice: {row['vendor_price']} rupees.".encode()
        if spec['category']=='merchant':
            rel=flowpath(spec['chart'])
            raw=read(rel,PINS[spec['chart']])
            ed,guard=sale_graph(raw,donors,row)
            if name=='GC Medigoron':
                # A randomized Giant's Knife or Biggoron Sword can be owned
                # first. Keep the Sage dialogue, then use the seeded sale.
                require(ed.redirect(17,14)==1,'Medigoron normal talk route changed')
            for target in spec['targets']:
                require(ed.redirect(target,guard)>0,'Merchant offer has no caller: '+name)
            save(rel,raw,ed.build())
        else:
            # Distinct actors can use identical retail flow and native sold flags.
            # Give each one a private event registration; age copies share the receipt.
            raw=donors[SCRUB].d
            instances=spec['instances']
            # Both stick-pouch spawns use the same retail sold flag. In SoH
            # one-time mode they are alternate entrances to the single offer.
            # All-scrubs mode gives each map its own generated purchase.
            if name=='LW Deku Scrub Near Bridge' and 'KF Stick Pouch Business Scrub' not in selected_names:
                instances=instances+SITES['KF Stick Pouch Business Scrub']['instances']
            for serial,event in enumerate(sorted({s['event'] for s in instances})):
                key='APScrub'+str(row['id'])+'V'+str(serial)
                chart=key+SCRUB[-1]
                for typ,(_,_,records,_) in registers.items():
                    sources=[r for r in records if r['__RowId']==event]
                    require(len(sources)==1 and all(r['__RowId']!=key for r in records),'Scrub registration changed: '+event)
                    clone=copy.deepcopy(sources[0]);clone['__RowId']=key
                    if typ=='EventSetting':
                        require(clone['FlowchartFileName'].endswith('/'+SCRUB+'.evfc'),'Scrub chart changed')
                        entry=clone['EntryPointName']
                        clone['FlowchartFileName']='Work/Event/EventFlow/'+chart+'.evfc'
                    records.append(clone)
                start,pos=donors[SCRUB].entry_points()[entry]
                ed,guard=sale_graph(raw,donors,row,END if spec['single'] else start)
                ed.patches[pos]=guard
                blob=rename_chart(ed.build(),chart)
                rel=flowpath(SCRUB).replace(SCRUB,chart)
                require(rel not in outputs and not (root/rel).exists(),'Scrub chart collision')
                updates[rel]=blob
                base='Event/EventFlow/'
                additions[base+chart+'.bfevfl']=sizes[binascii.crc32((base+SCRUB+'.bfevfl').encode())]+len(blob)-len(raw)+65536
                for s in instances:
                    if s['event']!=event:continue
                    rel=s['map']
                    if rel not in maps:maps[rel]=table(rel,s['sha'])
                    actors=[a for a in maps[rel][1]['Actors'] if str(a['Hash'])==s['hash']]
                    require(len(actors)==1 and actors[0]['Translate']==s['position'] and actors[0]['Gyaml']=='Enemy_Scrub_Business','Scrub identity changed')
                    dyn=actors[0]['Dynamic']
                    require(dyn['TalkEventName']==event,'Conflicting scrub dialogue')
                    dyn['TalkEventName']=key
                    if dyn.get('AttackedEventName')==event:dyn['AttackedEventName']=key
        marks.extend(dict(flag=k,expression=k+'_Exp',hash=murmur3(k.encode())) for k in (row['flag'],row['intent']))
        report['compiled'].append(row)
    if not marks:return report
    for rel,(raw,data,fmt) in maps.items():save(rel,raw,dumps(data,**fmt))
    for rel,raw,data,fmt in registers.values():
        data.sort(key=lambda r:r['__RowId'].encode())
        save(rel,raw,dumps(data,**fmt))
    gd=next(root.glob('GameData/GameDataList.Product.*.byml.zs')).relative_to(root).as_posix()
    raw=read(gd)
    validate_effect_fields(raw,[r['actor'] for r in report['compiled']])
    save(gd,raw,add_receipts(raw,marks))
    for path in sorted((root/'Mals').glob('*.sarc.zs')):
        rel=path.relative_to(root).as_posix()
        raw=read(rel)
        built_text=root.parent/'texts'/path.name.lower()
        if rel not in outputs and built_text.is_file():
            raw=reader.decompress(built_text.read_bytes())
        member=MESSAGE_FILE+'.msbt'
        old=parse_sarc(raw)[member]
        new=vendor_msbt.add_messages(old,messages)
        before=reader.decompress(outputs[rel]) if rel in outputs else reader.decompress(path.read_bytes())
        save(rel,before,replace_pack_members(raw,{member:new}))
        report['languages'].append(path.name.split('.')[0])
    report['dialogue_ready']=bool(report['languages'])
    updates[budget_path]=patch_sizes(budget,growth,additions)
    packed={k:reader.zstd.ZstdCompressor(level=10).compress(v) for k,v in updates.items()}
    require(all(reader.decompress(packed[k])==v for k,v in updates.items()),'Vendor asset roundtrip failed')
    outputs.update(packed);inputs.update(pins)
    return report
