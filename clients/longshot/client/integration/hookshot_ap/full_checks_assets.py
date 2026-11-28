"""Compose the receipt observer's save-binding and victory fields with staged rewards.

This does not enable the full-world installer or general incoming item delivery.
"""
from pathlib import Path
from .access_contract import require

def compile_reporting(romfs,reader,outputs,inputs,plan):
    from .victory_contract import validate
    from .victory_marker import compile_victory
    from .victory_client import marker_names,hashes
    from .reward_receipts import add_receipts
    from .chest_marker import patch_sizes
    validate(plan);work=dict(outputs);sources=dict(inputs)
    victory=compile_victory(romfs,reader,work,sources,plan['goal'])
    root=Path(romfs);gd=next(root.glob('GameData/GameDataList.Product.*.byml.zs')).relative_to(root).as_posix()
    table=next(root.glob('System/Resource/ResourceSizeTable.Product.*.rsizetable.zs')).relative_to(root).as_posix()
    names=marker_names(plan)
    marks=[dict(flag=n,expression=n+'_Exp',hash=h) for n,h in zip(names,hashes(names))]
    before=reader.decompress(work[gd]);after=add_receipts(before,marks)
    budget=patch_sizes(reader.decompress(work[table]),{gd.removesuffix('.zs'):len(after)-len(before)},{})
    for rel,data in ((gd,after),(table,budget)):
        work[rel]=reader.zstd.ZstdCompressor(level=10).compress(data)
        require(reader.decompress(work[rel])==data,'Receipt observer compression failed')
    outputs.clear();outputs.update(work);inputs.clear();inputs.update(sources)
    return dict(client='hookshot_ap.full_checks.FullCollectionClient',reader='hookshot_ap.reader.FullCollectionReader',
                command='oot_ap_snapshot',snapshot_protocol=1,maximum_flags=4096,binding_fields=names,
                victory=victory,general_incoming_delivery=False,runtime_verified=False,native_installable=False)
