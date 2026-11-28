"""Start native field rotation for compatible AP pickup models."""
from hookshot_ap.shop_shelves import component


def start_ground_rotation(info, graph, projects):
    # The silver rupee and the business scrub's seed both autoplay Rotate_Obj
    # using these graphs and the shared item animation resource.
    if (graph in ('AS/Item_Rupee_Green.root.asb', 'AS/Item_Common.root.asb')
            and 'Item_Common_Animation' in projects
            and info.get('AutoPlayASName') == ''):
        info['AutoPlayASName'] = 'Rotate_Obj'
        return True
    return False


def rotation_edit(files, name):
    from bymlw import loads, dumps
    own = 'Actor/' + name + '.engine__actor__ActorParam.bgyml'
    try:
        graph = component(files, own, 'ASRef')
        anim = component(files, own, 'AnimationRef')
        info = component(files, own, 'ASInfoRef')
    except ValueError:
        return None
    # Only the generated actor's private visual descriptor may be edited.
    if not info.startswith('Component/ASInfo/' + name + '_Visual') or anim not in files:
        return None
    settings, meta = loads(files[info])
    resources = loads(files[anim])[0].get('AnimationResources', [])
    if start_ground_rotation(settings, graph, [r.get('ModelProjectName') for r in resources]):
        return info, dumps(settings, **meta)
    return None
