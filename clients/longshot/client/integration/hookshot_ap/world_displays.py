"""Compose assigned pickup/shop models and names with the generated reward assets."""
from .remote_visuals import visual_item
from .reward_visuals import compile_visuals,model_for
from .shop_names import compile_names

def compile_displays(romfs,reader,outputs,rows,plan=None):
    selected=[];pending=[]
    for row in rows:
        if row.get('category')!='shop' and not row.get('pickup'):continue
        try:model_for(visual_item(row))
        except ValueError as error:
            pending.append(dict(location=row['location'],item=row['item'],reason=str(error)));continue
        selected.append(row)
    # Work on a copy so a malformed donor cannot leave half-renamed shelves.
    staged=dict(outputs)
    visuals=compile_visuals(romfs,reader,staged,selected,allow_remote=True) if selected else {}
    shops=[r for r in selected if r['category']=='shop']
    names=compile_names(romfs,reader,staged,shops) if shops else {}
    emblems = []
    if plan is not None:
        from .remote_visuals import apply_models
        emblems = apply_models(romfs,reader,staged,selected,plan)
        from .shelf_text import compile_text
        names['player_labels'] = compile_text(romfs,reader,staged,[r for r in rows if r.get('category')=='shop'],plan)
    outputs.clear();outputs.update(staged)
    return dict(visuals=visuals,remote_models=emblems,shop_names=names,pending=pending,runtime_verified=False)
