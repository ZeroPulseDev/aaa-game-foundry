"""Opt-in vehicle contact diagnostics and opponent route decisions."""
from __future__ import annotations

import math

from .functional_assets import box, displacement, overlaps, swept, vector
from .intelligence_common import intel, integer, mapping, require, rows
from .navigation import progress, road_route
from .reference_intelligence import finite
from .vehicle import DEFAULTS, G, new_state, step, validate_params


@intel('vehicle','Run the opt-in dynamic axle load reference with contact, suspension and impact telemetry.',
       '{state,samples,collision_events,damage,scope}', ['maintain total axle load and friction limits',
        'legacy single-track Python, JS and C++ use their original default'],
       namespace='stage6',lane='Y')
def simulate(spec):
    raw=mapping(spec.get('params',{}),'vehicle parameters')
    require(raw.keys()<=DEFAULTS.keys(),'unknown single-track vehicle parameter')
    validation=validate_params(raw)
    require(validation['valid'],'invalid single-track vehicle parameters')
    p={**DEFAULTS,**raw}
    tune=mapping(spec.get('contact',{}),'contact model')
    height=finite(tune.get('cg_height_m',.53),'CG height',.1,1.5)
    spring=finite(tune.get('spring_npm',59000),'spring stiffness',15000,250000)
    damper=finite(tune.get('damper_nspm',4800),'damper stiffness',500,20000)
    long=finite(tune.get('longitudinal_stiffness_n',120000),'longitudinal axle stiffness',2000,400000)
    restitution=finite(tune.get('impact_restitution',.2),'impact restitution',0,.6)
    body=box(spec.get('collider',{'min':[-.8,-.65,0],'max':[.8,.65,1.1]}))
    walls=[box(raw) for raw in rows(spec.get('obstacles',[]),'impact colliders',32)]
    x,y=vector(spec.get('spawn',[0,0]),'vehicle spawn',2,low=-1000,high=1000)
    require(not any(overlaps(displacement(body,[x,y,0]),bad) for bad in walls),'vehicle spawn overlaps an obstacle')
    state=new_state(x,y)
    suspension=[p['mass_kg']*G*(p['wheelbase_m']-p['cg_to_front_m'])/p['wheelbase_m']/spring,
                p['mass_kg']*G*p['cg_to_front_m']/p['wheelbase_m']/spring]
    velocity=[0.,0.]; acceleration=0.; damage=0.; events=[]; report=[]
    dt=1/120
    for segment in rows(spec.get('inputs'),'reference inputs',40):
        throttle=finite(segment.get('throttle',0),'throttle'); brake=finite(segment.get('brake',0),'brake')
        steer=finite(segment.get('steer',0),'steer',-1,1); mu=finite(segment.get('grip',p['mu']),'surface grip',.05,2)
        for _ in range(integer(segment.get('ticks',1),'vehicle ticks',1,480)):
            previous={k:state[k] for k in ('x','y','yaw','vx','vy','yaw_rate','odometer')}
            diag=step(p,state,throttle,brake,steer,mu,dt,extended={'acceleration':acceleration,'cg_height_m':height})
            acceleration=.93*acceleration+.07*diag['a_long']
            lo=displacement(body,[previous['x'],previous['y'],0]); hi=displacement(body,[state['x'],state['y'],0])
            if any(overlaps(swept(lo,hi),wall) for wall in walls):
                speed=math.hypot(state['vx'],state['vy'])
                energy=.5*p['mass_kg']*speed**2*(1-restitution**2)
                state.update(previous)
                state.update(vx=0.,vy=0.,yaw_rate=0.)
                acceleration=0.
                if speed>.07:
                    damage=min(1.,damage+energy/(p['mass_kg']*50))
                    events.append({'time_s':state['t'],'impact_mps':speed,'dissipated_j':energy,'damage':damage})
            for i,load in enumerate(diag['axle_load_n']):
                sprung_mass=p['mass_kg']*.4
                velocity[i]+=(load-spring*suspension[i]-damper*velocity[i])*dt/sprung_mass
                suspension[i]=max(0.,min(.65,suspension[i]+velocity[i]*dt))
        slip=[math.atanh(max(-.995,min(.995,f/max(1.,mu*n))))*mu*n/long
              for f,n in zip(diag['long_force_n'],diag['axle_load_n'])]
        report.append({'state':dict(state),'contact':diag,'grip':mu,'estimated_longitudinal_slip':slip,
                       'suspension_travel_m':suspension.copy(),'suspension_velocity_mps':velocity.copy()})
    return {'state':state,'samples':report,'collision_events':events,'damage':damage,
            'scope':'axle load and axle spring/damper reference; force-inferred slip, planar contact and stop-on-impact',
            'limits':['no wheel inertia, differential locking, wheel lift or empirically fitted tire curve',
                      'axis-aligned body proxy; energy is a gameplay damage interface, not chassis deformation']}


@intel('driving_plan','Plan a route-aware speed envelope and gap-qualified opponent lane intention.',
       '{line,route_length_m,decision,progress,scope}', ['braking profile anticipates curvature',
        'no lane request without forward and rear clearance'],namespace='stage6',lane='Y')
def driving_plan(spec):
    route=road_route(spec['network'],spec['start'],spec['goal'],metric=spec.get('metric','distance'))
    points=route['polyline']
    require(3<=len(points)<=400,'road route needs at least three samples and a bounded size')
    grip=finite(spec.get('grip',.9),'surface grip',.05,2)
    decel=finite(spec.get('brake_mps2',5),'braking envelope',.5,15)
    vmax=finite(spec.get('max_speed_mps',22),'speed cap',1,80)
    require(points[0]!=points[-1],'joining closed racing line requires an explicit start and finish cut')
    distance=[0.]
    for a,b in zip(points,points[1:]):
        change=math.dist(a,b)
        require(change>1e-6,'duplicate points on driving polyline')
        distance.append(distance[-1]+change)
    caps=[vmax]*len(points)
    for i,(a,b,c) in enumerate(zip(points,points[1:],points[2:]),1):
        u=[b[j]-a[j] for j in range(2)]; v=[c[j]-b[j] for j in range(2)]
        l=math.hypot(*u)*math.hypot(*v)*math.hypot(c[0]-a[0],c[1]-a[1])
        curvature=2*abs(u[0]*v[1]-u[1]*v[0])/max(l,1e-8)
        caps[i]=min(vmax,math.sqrt(grip*G/max(curvature,1e-8)))
    if spec.get('stop_at_goal',True): caps[-1]=0.
    speeds=caps.copy()
    for i in reversed(range(len(points)-1)):
        speeds[i]=min(speeds[i],math.sqrt(speeds[i+1]**2+2*decel*(distance[i+1]-distance[i])))
    position=vector(spec.get('position',points[0]),'opponent position')
    route_state=progress(points,position,off_route_m=finite(spec.get('off_route_m',3),'recovery threshold',.25,20))
    current=integer(spec.get('lane',0),'current lane',0,5)
    count=integer(spec.get('lane_count',1),'lane count',1,6)
    require(current<count,'current lane exceeds the road lane budget')
    traffic=rows(spec.get('traffic',[]),'nearby traffic observations',32)
    gaps={}
    for i in range(count):
        occupied=[]
        for t in traffic:
            lane=integer(t['lane'],'observed lane',0,count-1)
            offset=finite(t['offset_m'],'relative route distance',-200,200)
            if lane==i: occupied.append(offset)
        gaps[i]=[min([x for x in occupied if x>=0]+[200]),min([-x for x in occupied if x<0]+[200])]
    speed=finite(spec.get('speed_mps',0),'opponent speed',0,80)
    headway=max(6.,speed*1.35)
    options=[i for i in (current-1,current+1) if i in gaps and gaps[i][0]>headway*1.4 and gaps[i][1]>headway*1.1]
    mode='follow'; lane=current
    if route_state['off_route']:
        mode='recover'
    elif gaps[current][0]<headway:
        if options: mode='request_pass'; lane=max(options,key=lambda i:(gaps[i][0],-i))
        else: mode='yield'
    return {'line':[{'position':p,'s_m':d,'target_mps':v,'braking_zone':v<cap-1e-6}
                    for p,d,v,cap in zip(points,distance,speeds,caps)],'route_length_m':distance[-1],
            'decision':{'mode':mode,'lane':lane,'gaps_m':{str(i):v for i,v in gaps.items()}},
            'progress':route_state,'scope':'road centerline speed envelope and lane intention; racing-line optimization and traffic actuation pending'}
