"""Convert the released SoH AP display lists to indexed OBJ geometry and materials."""
import argparse
from pathlib import Path
from xml.etree import ElementTree as XML
from zipfile import ZipFile

DIRECTORY = 'objects/object_archipelago_item/'
MODELS = {'progression':'gArchipelagoProgressiveDL','standard':'gArchipelagoItemDL','junk':'gArchipelagoJunkDL'}


def mesh(archive, model):
    def nodes(path, root):
        if not path.startswith(DIRECTORY) or '/' in path[len(DIRECTORY):]:
            raise ValueError('Unexpected SoH resource reference')
        tree = XML.fromstring(archive.read(path))
        if tree.tag != root or tree.get('Version') != '0':
            raise ValueError('Unsupported SoH resource version')
        return tree

    draws = nodes(DIRECTORY+model, 'DisplayList')
    lines, materials = [], {}
    cache = {}
    vertex_count = triangles = 0
    material = None
    for call in draws:
        if call.tag == 'EndDisplayList':
            break
        if call.tag != 'CallDisplayList':
            raise ValueError('Unknown SoH draw command: '+call.tag)
        path = call.attrib['Path']
        block = nodes(path, 'DisplayList')
        if Path(path).name.startswith('mat_'):
            prim, = block.iter('SetPrimColor')
            material = Path(path).name
            materials[material] = tuple(int(prim.attrib[k])/255 for k in 'RGB')
            lines.append('usemtl '+material)
            continue
        if not material:
            raise ValueError('Missing SoH material')
        for op in block:
            if op.tag == 'LoadVertices':
                v = nodes(op.attrib['Path'], 'Vertex')
                # SoH's loader takes source vertices at VertexOffset and writes them
                # into the RSP vertex cache starting at VertexBufferIndex.
                src, start, count = (int(op.attrib[k]) for k in ('VertexOffset','VertexBufferIndex','Count'))
                if src < 0 or start < 0 or start+count > 32 or src+count > len(v):
                    raise ValueError('Vertex load exceeds source or cache')
                for index in range(count):
                    a = v[src+index].attrib
                    pos = [int(a[k]) for k in 'XYZ']
                    normal = [((int(a[k])+128)%256-128)/127 for k in 'RGB']
                    lines.append('v '+' '.join(str(n) for n in pos))
                    lines.append('vn '+' '.join(f'{n:.6f}' for n in normal))
                    vertex_count += 1
                    cache[start+index] = vertex_count
            elif op.tag == 'Triangle1':
                face = [cache[int(op.attrib[k])] for k in ('V00','V01','V02')]
                lines.append('f '+' '.join(f'{n}//{n}' for n in face))
                triangles += 1
            elif op.tag != 'EndDisplayList':
                raise ValueError('Unknown SoH geometry command: '+op.tag)
    if not triangles:
        raise ValueError('Empty SoH mesh')
    return lines, materials, triangles


def export(source, target):
    target.mkdir(parents=True,exist_ok=True)
    with ZipFile(source) as archive:
        for kind, name in MODELS.items():
            lines, materials, triangles = mesh(archive, name)
            (target/(kind+'.obj')).write_text('mtllib '+kind+'.mtl\n'+'\n'.join(lines)+'\n', encoding='ascii')
            text = ''.join(f'newmtl {m}\nKd {r:.6f} {g:.6f} {b:.6f}\n\n' for m,(r,g,b) in materials.items())
            (target/(kind+'.mtl')).write_text(text,encoding='ascii')
            print(f'{kind}: {triangles} triangles, {len(materials)} materials')


if __name__ == '__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('soh_o2r', type=Path)
    p.add_argument('output', type=Path)
    a=p.parse_args()
    export(a.soh_o2r,a.output)
