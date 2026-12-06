"""Attribution, calibrated orthographic measurements and multi-view reconciliation."""
from __future__ import annotations

from collections import defaultdict
from itertools import combinations
import math

from .intelligence_common import hash_value, intel, integer, key, mapping, receipt, require, rows, word
from .native_assets import REFERENCE_KINDS, provenance

CATEGORIES = ('automotive','mechanical','character','creature','architecture','natural_environment','urban_environment',
              'interior','material','texture','interface','motion','gameplay')
CLAIMS = ('fact','inference','preference','unknown','assumption')
PROJECTIONS = ('orthographic','perspective')
AXES = ('x','y','z')


def finite(value, label, low=0., high=1.):
    require(type(value) in (int,float) and math.isfinite(value) and low<=value<=high,f'{label} outside [{low}, {high}]')
    return value


def mask_metrics(mask, size):
    width,height=size
    require(width<=128 and height<=128,'binary mask budget is 128×128')
    require(isinstance(mask,list) and len(mask)==height and all(isinstance(row,str) and len(row)==width and set(row)<={'0','1'} for row in mask),
            'mask must be width×height rows of 0 and 1')
    on={(x,y) for y,row in enumerate(mask) for x,v in enumerate(row) if v=='1'}
    require(on,'silhouette mask has no foreground pixels')
    xs,ys=zip(*on)
    box=[min(xs),min(ys),max(xs)+1,max(ys)+1]
    reflection={(box[0]+box[2]-1-x,y) for x,y in on}
    return on,{'source':'binary-mask','foreground_px':len(on),'bounds_px':box,
               'centroid_px':[round(sum(xs)/len(on)+.5,6),round(sum(ys)/len(on)+.5,6)],
               'bounding_aspect':round((box[2]-box[0])/(box[3]-box[1]),6),
               'horizontal_mirror_iou':round(len(on&reflection)/len(on|reflection),6)}


def view_report(raw):
    view=mapping(raw,'view'); name=key(view.get('id'),'view ID')
    projection=view.get('projection')
    require(projection in PROJECTIONS,'view needs orthographic or perspective projection')
    orientation=word(view.get('orientation'),'view orientation',64)
    size=rows(view.get('size_px',[]),'view dimensions',2)
    require(len(size)==2,'view needs width and height')
    size=[integer(x,'image dimension',1,32768) for x in size]
    landmarks={}
    for landmark in rows(view.get('landmarks',[]),'landmarks',64):
        item=mapping(landmark,'landmark'); lid=key(item.get('id'),'landmark ID')
        xy=rows(item.get('px'),'landmark position',2)
        require(len(xy)==2 and lid not in landmarks,'duplicate landmark or invalid position')
        landmarks[lid]={'component':key(item.get('component'),'landmark component'),
                        'px':[finite(coord,'landmark pixel',0,limit-1) for coord,limit in zip(xy,size)],
                        'confidence':finite(item.get('confidence'),'landmark confidence')}
    boundaries={}
    for item in rows(view.get('boundaries',[]),'projected component boundaries',64):
        item=mapping(item,'boundary'); component=key(item.get('component'),'boundary component')
        box=rows(item.get('bounds_px'),'component bounds',4)
        require(len(box)==4 and component not in boundaries,'duplicate component or invalid box')
        bounds=[finite(v,'projected bound',0,n) for v,n in zip(box,size*2)]
        require(bounds[0]<bounds[2] and bounds[1]<bounds[3],'projected bounds must have positive area')
        boundaries[component]=bounds
    out={'id':name,'projection':projection,'orientation':orientation,'size_px':size,
         'landmarks':landmarks,'boundaries_px':boundaries,'dimensions':[]}
    group=view.get('alignment_group')
    if group is not None: out['alignment_group']=key(group,'alignment group')
    if 'time_s' in view: out['time_s']=finite(view['time_s'],'view sample time',0,86400)
    mask=None
    if 'mask' in view:
        mask,out['silhouette']=mask_metrics(view['mask'],size)
    anchors={}
    for item in rows(view.get('anchors',[]),'scale anchors',8):
        a=mapping(item,'anchor'); aid=key(a.get('id'),'anchor ID')
        require(projection=='orthographic' and aid not in anchors,'scale anchors must be unique and orthographic')
        require(a.get('world_axis') in AXES and a.get('image_axis') in ('u','v'),'anchor requires physical and projected axes')
        metres=finite(a.get('metres'),'technical anchor metres',1e-6,1e6)
        marks=rows(a.get('landmarks'),'anchor landmarks',2)
        require(len(marks)==2 and all(mark in landmarks for mark in marks),'scale anchor must reference two existing landmarks')
        pos=0 if a['image_axis']=='u' else 1
        p,q=(landmarks[mark]['px'] for mark in marks)
        require(abs(p[1-pos]-q[1-pos])<=.5 and abs(p[pos]-q[pos])>=1.,'anchor must span at least one pixel along its stated axis')
        anchors[aid]={'axis':a['world_axis'],'image_axis':pos,'metres_per_px':metres/abs(p[pos]-q[pos]),
                      'source':word(a.get('source'),'scale anchor source')}
    out['anchors']=anchors
    for item in rows(view.get('measurements',[]),'view measurements',32):
        m=mapping(item,'measurement'); marks=rows(m.get('landmarks'),'measurement landmarks',2)
        require(len(marks)==2 and all(mark in landmarks for mark in marks) and m.get('anchor') in anchors,
                'calibrated measurement needs two landmarks and a same-view anchor')
        anchor=anchors[m['anchor']]
        p,q=(landmarks[mark]['px'] for mark in marks)
        axis=anchor['image_axis']
        require(abs(p[1-axis]-q[1-axis])<=.5 and abs(p[axis]-q[axis])>=1.,
                'measured segment must be parallel to the calibrated axis')
        pixels=abs(p[axis]-q[axis])
        out['dimensions'].append({'component':key(m.get('component'),'measured component'),
            'feature':key(m.get('feature'),'measured feature'),'axis':anchor['axis'],'anchor':m['anchor'],'pixels':pixels,
            'metres':round(pixels*anchor['metres_per_px'],9),
            'confidence':min(landmarks[mark]['confidence'] for mark in marks)})
    return out,mask


def claim(raw, reference, views):
    raw=mapping(raw,'observation'); kind=raw.get('kind'); unit=raw.get('unit','text')
    require(kind in CLAIMS and unit in ('text','ratio','metres','seconds','count'),'unrecognized claim kind or unit')
    value=raw.get('value'); source='agent-observation'
    if kind=='unknown':
        require(value is None,'an unknown observation cannot carry a value')
    elif unit=='text':
        value=word(value,'observation value')
    else:
        value=finite(value,'numeric observation',0,1e7)
        require(unit!='count' or type(value) is int,'counts must be integers')
    if unit=='metres' and kind=='fact':
        require(reference['purpose']=='technical' and raw.get('basis')=='documented' and isinstance(raw.get('evidence'),str),
                'observed metres require a documented technical source or a calibrated view measurement')
        source='attributed-technical-dimension'
    decision=None
    if kind=='assumption':
        require(raw.get('authority')=='owner','record unresolved assumptions as inferences until owner approval')
        decision=key(raw.get('decision'),'owner decision ID')
    if raw.get('view') is not None:
        require(raw['view'] in views,'observation names an unknown view')
    return {'reference':reference['id'],'priority':reference['priority'],'component':key(raw.get('component'),'component'),
            'feature':key(raw.get('feature'),'feature'),'kind':kind,'unit':unit,'value':value,
            'basis':source,'confidence':finite(raw.get('confidence'),'observation confidence'),
            'statement':word(raw.get('statement'),'observation statement'),**({'decision':decision} if decision else {}),
            **({'evidence':word(raw['evidence'],'documentary evidence')} if source=='attributed-technical-dimension' else {}),
            **({'view':raw['view']} if raw.get('view') else {})}


@intel('reconcile','Reconcile attributed multi-view references and measure bounded silhouettes or calibrated spans.',
       '{id,references,claims,resolutions,conflicts,correspondences,silhouette_comparisons,sha256}',
       ['perspective landmarks cannot yield physical dimensions','priority proposes a candidate without erasing disagreement'])
def reconcile(spec):
    subject=key(spec.get('id'),'reference bundle ID')
    grouped=defaultdict(list); landmarks=defaultdict(list); masks=[]; references={}; pixels=0
    for raw in rows(spec.get('references',[]),'references',24):
        raw=mapping(raw,'reference')
        rid=key(raw.get('id'),'reference ID')
        require(rid not in references and raw.get('purpose') in REFERENCE_KINDS and raw.get('category') in CATEGORIES,'duplicate or unknown reference type')
        medium=raw.get('medium','synthetic')
        require(medium in ('synthetic','document','image','sequence','footage'),'unsupported reference medium')
        origin=provenance(raw.get('provenance'))
        ref={'id':rid,'purpose':raw['purpose'],'category':raw['category'],'medium':medium,
             'priority':integer(raw.get('priority',50),'reference priority',0,100),'provenance':origin,'views':[]}
        if medium!='synthetic' or 'sha256' in raw: ref['source_sha256']=hash_value(raw.get('sha256'),'reference media hash')
        refs=set()
        for v in rows(raw.get('views',[]),'views',12):
            view,mask=view_report(v); vid=view['id']
            require(vid not in refs,'duplicate view ID')
            refs.add(vid)
            ref['views'].append(view)
            if mask:
                pixels+=view['size_px'][0]*view['size_px'][1]
                require(pixels<=262144,'combined silhouette measurement budget exceeded')
            for lid,lmark in view['landmarks'].items():
                landmarks[(lmark['component'],lid)].append({'reference':rid,'view':vid,**lmark})
            if mask and view.get('alignment_group'): masks.append((rid,view,mask))
            for dimension in view['dimensions']:
                require(ref['purpose']=='technical','metric calibration requires a technical reference')
                feature=dimension['feature']
                grouped[(dimension['component'],feature)].append({
                    'reference':rid,'priority':ref['priority'],'component':dimension['component'],'feature':feature,
                    'kind':'fact','unit':'metres','value':dimension['metres'],'basis':'orthographic-pixel-anchor','view':vid,
                    'axis':dimension['axis'],'confidence':dimension['confidence'],'statement':'Calibrated axis-aligned landmark span'})
        for item in rows(raw.get('observations',[]),'observations',128):
            observation=claim(item,ref,refs)
            grouped[(observation['component'],observation['feature'])].append(observation)
        references[rid]=ref
    require(sum(map(len,grouped.values()))<=512 and all(len(group)<=32 for group in grouped.values()),
            'reference bundle exceeds the observation or same-feature comparison budget')
    chosen=mapping(spec.get('resolutions',{}),'owner resolutions')
    tolerances=mapping(spec.get('absolute_tolerances',{}),'feature tolerances')
    for feature,tolerance in tolerances.items():
        word(feature,'tolerance target',129)
        finite(tolerance,'absolute tolerance',0,1e6)
    pairs=[]; resolved=[]; conflicts=[]
    for (component,feature), group in sorted(grouped.items()):
        tag=component+'/'+feature
        order=sorted(group,key=lambda r:(-r['priority'],-r['confidence'],r['reference'],r.get('view','')))
        values=[row for row in order if row['kind']!='unknown']
        disagree=[]
        for a,b in combinations(values,2):
            # Different axes and representations cannot be treated as the same physical measurement.
            relative=a['unit']==b['unit'] and (not a.get('axis') or not b.get('axis') or a['axis']==b['axis'])
            same=relative and (a['value']==b['value'] if a['unit']=='text' else abs(a['value']-b['value'])<=tolerances.get(tag,0))
            if not same:
                disagree.append({'references':[a['reference'],b['reference']],
                                 'views':[a.get('view'),b.get('view')],
                                 'reason':'different claims' if relative else 'incomparable units or axes'})
        candidate=values[0] if values else None
        if disagree:
            decision=chosen.get(tag)
            if decision:
                decision=mapping(decision,'owner resolution')
                require(decision.get('authority')=='owner','reference conflict requires an explicit owner decision')
                matches=[v for v in values if v['reference']==decision.get('reference') and
                         (decision.get('view') is None or v.get('view')==decision['view'])]
                require(len(matches)==1,'owner resolution must select exactly one attributed claim')
                selected=matches[0]
                resolved.append({'feature':tag,'state':'owner-resolved','claim':selected,'decision':key(decision.get('decision'))})
            conflicts.append({'feature':tag,'preferred_candidate':candidate,'disagreements':disagree,'status':'owner-resolved' if decision else 'open'})
        elif candidate:
            resolved.append({'feature':tag,'state':'supported-claim','claim':candidate})
        pairs.extend(order)
    require(set(chosen)<={row['feature'] for row in conflicts},'owner resolution references an unknown conflict')
    comparisons=[]
    for (ra,va,ma),(rb,vb,mb) in combinations(masks,2):
        if all(va.get(k)==vb.get(k) for k in ('alignment_group','projection','orientation','size_px')):
            comparisons.append({'views':[f'{ra}/{va["id"]}',f'{rb}/{vb["id"]}'],'iou':round(len(ma&mb)/len(ma|mb),6),
                                'basis':'same registered pixel frame'})
    tracks=[]
    for rid,ref in references.items():
        streams=defaultdict(list)
        for view in ref['views']:
            if 'time_s' not in view or 'alignment_group' not in view: continue
            for mark,landmark in view['landmarks'].items():
                stream=(view['alignment_group'],view['projection'],view['orientation'],tuple(view['size_px']),landmark['component'],mark)
                streams[stream].append((view['time_s'],view['id'],landmark['px']))
        for stream,samples in sorted(streams.items()):
            samples.sort()
            for (t0,v0,p0),(t1,v1,p1) in zip(samples,samples[1:]):
                require(t1>t0,'registered time series needs distinct timestamps')
                tracks.append({'reference':rid,'component':stream[-2],'landmark':stream[-1],'views':[v0,v1],
                               'duration_s':round(t1-t0,9),'distance_px':round(math.dist(p0,p1),6),
                               'basis':'agent landmarks in a declared, registered pixel frame'})
    return receipt('reference-reconciliation',{'id':subject,'references':list(references.values()),'claims':pairs,
        'resolutions':resolved,'conflicts':conflicts,'silhouette_comparisons':comparisons,
        'temporal_landmarks':tracks,
        'correspondences':[{'component':cmp,'landmark':name,'occurrences':values} for (cmp,name),values in sorted(landmarks.items()) if len(values)>1],
        'limits':['semantic observations supplied by an agent or author','same-view metric calibration only','no hidden geometry recovery']})
