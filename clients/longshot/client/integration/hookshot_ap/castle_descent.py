"""Route the post-Ganondorf transfer through the stock final-arena entrance."""
from hashlib import sha256
from pathlib import Path

from .access_contract import require
from .chest_marker import patch_sizes
from .victory_marker import FLOW
from .victory_sources import SOURCES

OPTION = 'skip_ganon_castle_descent'
ESCAPE = 'EscapeFromCrumblingGanonCastle'
ENTRANCE = 'FinalBattleField_Entrance'
ARRIVAL = 'InsideGanonCaslte_Dungeon_Escape'  # Spelling in the remake's event registry.
DESTINATION = dict(NextBanc='FinalBattleField', NextStartPos=ENTRANCE,
                   EventStarterName=ENTRANCE, BootEventName=ARRIVAL)


def selected(plan):
    options, slot = plan.get('options', {}), plan.get('slot_data', {})
    if OPTION not in options and OPTION not in slot:
        return False
    values = [section.get(OPTION) for section in (options, slot)]
    require(all(type(v) in (bool, int) and v in (0, 1) for v in values)
            and values[0] == values[1], 'Invalid or mismatched castle descent setting. Regenerate the seed.')
    return bool(values[0])


def route(flow):
    """Return the four new actions only if the complete custom route is present."""
    n = flow.event(54)['next']
    if n == 34:
        return []
    tail = []
    for template, params in (
        (89, {'ChallengeName': ESCAPE, 'StepName': 'Step01'}),
        (27, {'ChallengeName': ESCAPE, 'StepName': 'Complete', 'IsIgnoreChallengeProgressUI': True}),
        (29, {'GameDataName': 'FinalBattleField_ChangeENVForBeforeBattle', 'Value': True}),
        (34, DESTINATION),
    ):
        require(0 <= n < flow.n_events, 'Invalid castle descent event index')
        event, original = flow.event(n), flow.event(template)
        require(event['type'] == 'action' and (event['actor'], event['action']) ==
                (original['actor'], original['action']), 'Unexpected castle descent event')
        actual = flow.params(event['params'])
        expected = {**flow.params(original['params']), **params}
        for k, v in params.items():
            if type(v) is bool:
                expected[k] = {'type_code': 3, 'raw_u32': 0x80000001 if v else 0}
        require(actual == expected, 'Unexpected castle descent action parameters')
        tail.append(n)
        n = event['next']
    require(n == 65535, 'Unexpected event after final arena transfer')
    return tail


def compile_descent(romfs, reader, outputs, inputs, plan):
    from evfl import Flow
    from evfledit import FlowEditor
    enabled = selected(plan)
    report = dict(enabled=enabled, runtime_verified=False)
    root = Path(romfs)
    if not enabled and not any(rel in outputs for rel in (FLOW, 'Event/'+FLOW)):
        return report
    paths = [root / rel for rel in (FLOW, 'Event/'+FLOW) if (root / rel).is_file()]
    require(len(paths) == 1, 'Expected one final-boss event file')
    path = paths[0]
    rel = path.relative_to(root).as_posix()
    original = path.read_bytes()
    require(sha256(reader.decompress(original)).hexdigest() == SOURCES[FLOW], 'Unsupported final-boss event file')
    raw = reader.decompress(outputs.get(rel, original))
    ed = FlowEditor(raw)
    f = ed.f
    existing = route(f)
    require(enabled or not existing, 'Input profile already skips the castle descent. Prepare from the base game.')
    if not enabled or existing:
        return report
    require(f.event(67)['next'] == 59 and f.event(59)['next'] == 54 and
            f.params(f.event(34)['params'])['NextBanc'] == 'CrumblingGanonCastle' and
            f.entry_points()[ARRIVAL][0] == 131, 'Unrecognized Ganondorf or final-arena route')

    def action(template, overrides, next_event):
        event = f.event(template)
        return ed.add_action(event['actor'], event['action'], ed.params_like(template, overrides), next_event)

    warp = action(34, DESTINATION, 65535)
    environment = action(29, dict(GameDataName='FinalBattleField_ChangeENVForBeforeBattle', Value=True), warp)
    complete = action(27, dict(ChallengeName=ESCAPE, StepName='Complete', IsIgnoreChallengeProgressUI=True), environment)
    start = action(89, {}, complete)
    ed.set_next(54, start)
    changed = ed.build()
    require(route(Flow(changed)) == [start, complete, environment, warp], 'Castle descent round-trip failed')
    tables = list(root.glob('System/Resource/ResourceSizeTable.Product.*.rsizetable.zs'))
    require(len(tables) == 1, 'Expected one resource size table')
    table = tables[0].relative_to(root).as_posix()
    table_source = tables[0].read_bytes()
    budget = patch_sizes(reader.decompress(outputs.get(table, table_source)),
                         {('Event/'+FLOW).removesuffix('.zs'): len(changed)-len(raw)}, {})
    compressor = reader.zstd.ZstdCompressor(level=10)
    outputs.update({rel: compressor.compress(changed), table: compressor.compress(budget)})
    inputs.update({rel: SOURCES[FLOW], table: sha256(reader.decompress(table_source)).hexdigest()})
    return report
