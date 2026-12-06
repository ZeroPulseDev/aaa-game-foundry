"""Compile attributed observations into component-specific production requirements."""
from .native_assets import identifier, provenance, records, reference_spec, text
from .native_engines import OBJ, ids, native_op, numeric, object_value, require

CLASSES=('vehicle','character','building','mechanical','environment','prop','modular_geometry')
METHODS={
    'precision_surface':('geometry.precision_surfaces','continuous designed skin with authored section curves'),
    'subdivision':('geometry.subdivision_cages','controlled curvature around an organic or sculpted silhouette'),
    'procedural':('geometry.procedural_parts','repeatable parametric parts or explicitly dimensioned profiles'),
    'blender_mesh':('aaa-game-director','editable mesh authoring for irregular assemblies and interiors'),
    'unreal_geometry':('GeometryScripting','native finalization such as collision, UVs or Static Mesh conversion'),
    'unity_mesh':('Unity Mesh API','native finalization using project-scoped mesh construction'),
    'licensed_asset':('approved provenance','reuse a rights-cleared asset with compatible scope'),
    'local_reconstruction':('opt-in local reconstruction','use only when independent geometry evidence and rights are available'),
}
OBSERVATIONS=('visible_geometry','silhouette','relative_proportion','landmark','material_region','surface_detail',
              'function','artistic_constraint','technical_constraint','unknown_dimension','unseen_geometry')
SHAPES={'designed_skin':'precision_surface','organic':'subdivision','repeatable':'procedural','irregular':'blender_mesh',
        'supplied':'licensed_asset','reconstructed':'local_reconstruction'}


@native_op('compile_asset','Compile model-supplied visual observations and choose an authoring method per component.',{'spec':OBJ},
           '{schema,id,category,brief,components,limitations}', ['trace observations to references','unknown geometry stays unresolved'])
def compile_asset(spec):
    spec=object_value(spec,'spec'); key=identifier(spec.get('id'),'asset ID'); category=spec.get('category')
    require(category in CLASSES,'unknown asset category')
    brief=reference_spec(spec.get('brief'))
    source={r['id']:r for r in brief['references']}
    constraints=object_value(spec.get('constraints',{}),'constraints')
    target=constraints.get('engine','unreal')
    require(target in ('unity','unreal','threejs'),'unsupported target')
    available=set(ids(constraints.get('available_methods',list(METHODS)[:3]),'available methods'))
    require(available<=METHODS.keys(),'unknown available construction method')
    allow_local=constraints.get('allow_local_reconstruction',False)
    require(isinstance(allow_local,bool),'local reconstruction opt-in must be boolean')
    components=[]; seen=set()
    for raw in records(spec.get('components',[]),'components',64):
        cid=identifier(raw.get('id'),'component ID'); shape=raw.get('shape')
        require(cid not in seen and shape in SHAPES,'duplicate component or unknown shape class')
        seen.add(cid); requirements=[]; unknown=[]
        for item in records(raw.get('observations',[]),'observations',96):
            kind=item.get('kind'); ref=item.get('reference'); statement=text(item.get('statement'),'observation',800)
            require(kind in OBSERVATIONS and ref in source,'unknown observation kind or reference ID')
            record={'kind':kind,'statement':statement,'reference':ref}
            if kind in ('unknown_dimension','unseen_geometry'):
                require('value' not in item,'uncertain observations cannot carry a measured value')
                unknown.append(record); continue
            if kind=='relative_proportion':
                record['ratio']=numeric(item.get('value'),'relative ratio',.001,100)
            elif 'value' in item:
                require(False,'absolute dimensions belong in attributed technical reference measurements')
            requirements.append(record)
        require(requirements or unknown,f'{cid} needs at least one attributed observation')
        method=SHAPES[shape]; blockers=[]
        if method=='licensed_asset':
            license_=provenance(raw.get('source_asset'))
            if license_['rights']!='approved' or not license_.get('license'):
                blockers.append('source asset needs license and approved scope')
        if method=='local_reconstruction' and (not allow_local or not any(x['kind']=='technical' for x in source.values())):
            blockers.append('local reconstruction needs opt-in and technical reference evidence')
        if method not in available:
            blockers.append('required authoring method is unavailable')
        finalizer={'unreal':'unreal_geometry','unity':'unity_mesh'}.get(target)
        components.append({'id':cid,'parent':raw.get('parent'),'requirements':requirements,'unresolved':unknown,
                           'authoring':{'method':method,'dependency':METHODS[method][0],'reason':METHODS[method][1],
                                        'status':'blocked' if blockers else 'planned','blockers':blockers},
                           'native_finalization':{'method':finalizer,'status':'planned' if finalizer in available else 'deferred'}
                           if finalizer else None})
    require(components,'provide at least one component')
    parents={c['id']:c['parent'] for c in components}
    for cid,parent in parents.items():
        visited={cid}
        while parent is not None:
            require(isinstance(parent,str) and parent in parents and parent not in visited,'missing component parent or hierarchy cycle')
            visited.add(parent); parent=parents[parent]
    return {'schema':'aaa-foundry/reference-asset/1','id':key,'category':category,'target':target,'brief':brief,
            'components':components,'limitations':['agent-supplied observations','construction and native review need separate receipts']}
