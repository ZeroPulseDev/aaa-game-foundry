"""Small, executable Stage 3 examples attached to registry contracts."""

REF={'id':'hall','references':[{'id':'route-notes','purpose':'gameplay','category':'gameplay',
    'provenance':{'source':'Foundry original fixture notes','rights':'approved','license':'repository license'},
    'observations':[{'component':'corridor','feature':'path','kind':'fact','value':'entry to beacon','confidence':.9,
                     'statement':'The player starts at the entry and travels to a beacon.'}]}]}
BRIEF={'id':'hall','prompt':'Explore a pump hall in a browser.','profile':'prototype'}
CONTRACT={'id':'hall','profile':'prototype','applicable':['gameplay'],'requirements':[
    {'id':'route','component':'corridor','pillar':'gameplay','statement':'Reach the beacon.',
     'checks':[{'kind':'nav_path','params':{'start':[0,0],'goal':[2,0]}}]}]}
SETUP=[{'id':'quality','op':'intel.quality_contract','args':{'spec':CONTRACT}}]
EXAMPLES={
    'intel.reconcile':{'args':{'spec':REF}},
    'intel.direct':{'args':{'spec':{'id':'hall','decisions':{'palette':{'value':['#202f30','#935731'],'status':'proposal'}}}}},
    'intel.compile':{'args':{'spec':BRIEF}},
    'intel.quality_contract':{'args':{'spec':CONTRACT}},
    'intel.inspect':{'setup':SETUP,'args':{'spec':{'contract':'$quality','artifacts':{'corridor':{'grid':['...']}}}}},
    'intel.repair':{'setup':SETUP,'args':{'spec':{'contract':'$quality','components':[{'id':'corridor','cache':'corridor-nav'}],
        'artifacts':{'corridor':{'grid':['.#.']}},'replacement':{'corridor':{'grid':['...']}}}}},
    'intel.memory':{'args':{'spec':{'id':'hall','action':'preview','expected_revision':0,'data':{}}}},
}
