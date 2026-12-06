/* Reference-counted resources and cancellable world asset loading. */
const cancelled = () => new DOMException('Asset ownership was released', 'AbortError');

export class Resources {
  constructor() { this.owners = new Map(); this.entries = new Map(); this.disposed = 0; }

  keep(owner, resource, kind, release = value => value.dispose()) {
    let owned = this.owners.get(owner);
    if (!owned) this.owners.set(owner, owned = new Set());
    if (owned.has(resource)) return resource;
    let entry = this.entries.get(resource);
    if (!entry) this.entries.set(resource, entry = {kind, release, count: 0});
    if (entry.kind !== kind) throw new Error(`Conflicting ownership types for ${kind}`);
    owned.add(resource);
    entry.count++;
    return resource;
  }

  release(owner) {
    const owned = this.owners.get(owner);
    if (!owned) return;
    this.owners.delete(owner);
    const errors = [];
    for (const resource of owned) {
      const entry = this.entries.get(resource);
      if (--entry.count) continue;
      this.entries.delete(resource);
      this.disposed++;
      try { entry.release(resource); } catch (error) { errors.push(error); }
    }
    if (errors.length) throw new AggregateError(errors, 'Resource release failed');
  }

  counters() {
    const live = {};
    for (const {kind} of this.entries.values()) live[kind] = (live[kind] ?? 0)+1;
    return {live, owners: this.owners.size, disposed: this.disposed};
  }
}

export class AssetScheduler {
  constructor(load, dispose, {concurrency=3, retries=1, cache_entries:cacheEntries=4}={}) {
    if (![concurrency,retries,cacheEntries].every(Number.isSafeInteger) || concurrency<1 || concurrency>16 ||
        retries<0 || retries>4 || cacheEntries<0 || cacheEntries>64) throw new Error('Invalid asset scheduling limits');
    Object.assign(this,{load,dispose,concurrency,retries,cacheEntries});
    this.entries = new Map(); this.active=0; this.sequence=0; this.started=0; this.cancelled=0;
    this.failures=0; this.hits=0; this.disposals=0;
  }

  request(id, owner, priority=0) {
    if (!Number.isFinite(priority)) throw new Error('Asset priority must be finite');
    let entry = this.entries.get(id);
    if (!entry) {
      entry = {id, owners:new Map(), phase:'queued', attempts:0, order:this.sequence++, controller:new AbortController()};
      entry.promise = new Promise((resolve,reject) => Object.assign(entry,{resolve,reject}));
      this.entries.set(id,entry);
    } else this.hits++;
    entry.owners.set(owner,priority);
    queueMicrotask(() => this.pump());
    return entry.promise;
  }

  setPriority(owner, priority) {
    for (const entry of this.entries.values()) if (entry.owners.has(owner)) entry.owners.set(owner,priority);
  }

  discard(value) { this.disposals++; this.dispose(value); }

  release(owner) {
    for (const entry of this.entries.values()) {
      if (!entry.owners.delete(owner) || entry.owners.size) continue;
      if (entry.phase==='ready') { entry.released=this.sequence++; continue; }
      this.entries.delete(entry.id);
      entry.controller.abort();
      entry.reject(cancelled());
      this.cancelled++;
    }
    this.evict();
    this.pump();
  }

  evict() {
    const free=[...this.entries.values()].filter(e => e.phase==='ready' && !e.owners.size).sort((a,b)=>a.released-b.released);
    for (const entry of free.slice(0,Math.max(0,free.length-this.cacheEntries))) {
      this.entries.delete(entry.id);
      this.discard(entry.value);
    }
  }

  clear() {
    const activeOwners = new Set([...this.entries.values()].flatMap(entry => [...entry.owners.keys()]));
    this.cacheEntries = 0;
    for (const owner of activeOwners) this.release(owner);
    this.evict();
  }

  pump() {
    const priority=e => Math.min(...e.owners.values());
    const next=[...this.entries.values()].filter(e=>e.phase==='queued').sort((a,b)=>priority(a)-priority(b)||a.order-b.order);
    for (const entry of next.slice(0,this.concurrency-this.active)) {
      entry.phase='loading'; entry.attempts++; this.active++; this.started++;
      Promise.resolve().then(() => {
        if (entry.controller.signal.aborted) throw cancelled();
        return this.load(entry.id,{signal:entry.controller.signal,attempt:entry.attempts});
      }).then(value => {
        if (this.entries.get(entry.id)!==entry || entry.controller.signal.aborted) {
          this.discard(value); return;
        }
        entry.phase='ready'; entry.value=value; entry.resolve(value);
      },error => {
        if (this.entries.get(entry.id)!==entry) return;
        if (entry.attempts<=this.retries && error?.name!=='AbortError' && error?.retryable!==false) entry.phase='queued';
        else { this.failures++; this.entries.delete(entry.id); entry.reject(error); }
      }).finally(() => { this.active--; this.pump(); });
    }
  }

  counters() {
    const es=[...this.entries.values()];
    return {active:this.active, queued:es.filter(e=>e.phase==='queued').length,
      cached:es.filter(e=>e.phase==='ready' && !e.owners.size).length, resident:es.filter(e=>e.phase==='ready').length,
      references:es.reduce((n,e)=>n+e.owners.size,0), started:this.started, cancelled:this.cancelled,
      cacheHits:this.hits, failures:this.failures, disposals:this.disposals};
  }
}

export class ChunkAssets {
  constructor(scheduler, attach, detach, error) {
    Object.assign(this,{scheduler,attach,detach,error});
    this.pending=new Map();
  }

  async reconcile(chunks) {
    const desired=new Set(chunks.map(c=>c.id));
    for (const [id,record] of this.pending) if (!desired.has(id)) {
      this.pending.delete(id);
      try { if (record.attached) this.detach(id,record.value); }
      finally { this.scheduler.release(record); }
    }
    const pending=[];
    for (const [i,{id,assets}] of chunks.entries()) {
      let record=this.pending.get(id);
      if (record) { this.scheduler.setPriority(record,i); pending.push(record.promise); continue; }
      record={}; this.pending.set(id,record);
      const ids=[...new Set(assets)];
      record.promise=Promise.all(ids.map(asset=>this.scheduler.request(asset,record,i))).then(values => {
        if (this.pending.get(id)!==record) return;
        record.value=this.attach(id,new Map(ids.map((asset,j)=>[asset,values[j]])));
        record.attached=true;
      }).catch(error => {
        if (this.pending.get(id)!==record) return;
        this.scheduler.release(record);
        // Keep the failure attached to this generation until the chunk leaves the desired set.
        this.error?.(id,error);
      });
      pending.push(record.promise);
    }
    await Promise.all(pending);
  }
}
