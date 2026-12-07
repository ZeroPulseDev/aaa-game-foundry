import fs from 'node:fs';
import {Rig,lbs} from '../foundry-character.mjs';
const {skeleton,mesh,pose}=JSON.parse(fs.readFileSync(0,'utf8'));
const result=lbs(new Rig(skeleton),mesh,pose);
console.log(JSON.stringify(result));
