"""Emit a procedural engineering material pack with original PNGs and embedded glTF."""
import argparse
import base64
import json
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[3]))

from foundry.modeling.registry import OpError
from foundry.production.pbr import PRESETS,pbr_gltf,surface_preset,texture_manifest
from foundry.resources import guard


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--preset',choices=PRESETS,default='asphalt')
    cli.add_argument('--size',type=int,default=32)
    cli.add_argument('--seed',type=int,default=11)
    cli.add_argument('--out',type=Path,required=True)
    args=cli.parse_args()
    decision=guard('Graphics skill swatch export',need_gb=.15)
    if not decision['ok']:
        print(json.dumps({'status':'deferred','reason':decision['reason']}))
        return 2
    try:
        swatch=surface_preset({'preset':args.preset,'size':args.size,'seed':args.seed})
        material=swatch['material']
        ids={slot:f'{material["id"]}:{slot}' for slot in swatch['maps']}
        entries={ids[slot]:{'raster':p,'provenance':swatch['provenance']} for slot,p in swatch['maps'].items()}
        manifest=texture_manifest({'textures':entries})
        exported=pbr_gltf(material,manifest)
        args.out.mkdir(parents=True,exist_ok=True)
        outputs=[]
        for slot,tid in ids.items():
            path=args.out/f'{slot}.png'
            path.write_bytes(base64.b64decode(manifest['textures'][tid]['uri'].partition(',')[2],validate=True))
            outputs.append(path.name)
        for name,value in (('manifest.json',manifest),('material.gltf',exported['gltf'])):
            (args.out/name).write_text(json.dumps(value,indent=1)+'\n',encoding='utf-8')
            outputs.append(name)
        print(json.dumps({'status':'pass','quality':swatch['quality'],'outputs':outputs,
                          'estimated_decoded_bytes':manifest['estimated_decoded_bytes']}))
        return 0
    except (OpError,OSError) as exc:
        error=exc.as_dict() if isinstance(exc,OpError) else {'code':'E_IO','message':str(exc),'hint':'choose a writable output directory'}
        print(json.dumps({'status':'error','error':error}))
        return 2


if __name__=='__main__':
    raise SystemExit(main())
