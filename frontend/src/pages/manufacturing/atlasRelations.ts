import type {Catalog, FactoryEquipment, FactoryProcess} from '../../api/manufacturing'
export type AtlasGroup = {id:string; process:FactoryProcess|null; equipment:FactoryEquipment[]; production:number; inspection:number; zones:string[]}
export function processAtlas(catalog:Catalog):AtlasGroup[] {
  const known=new Set(catalog.processes.map(p=>p.id))
  const group=(id:string,process:FactoryProcess|null,equipment:FactoryEquipment[]):AtlasGroup=>({id,process,equipment,production:equipment.filter(e=>e.category==='production').length,inspection:equipment.filter(e=>e.category==='inspection').length,zones:[...new Set(equipment.map(e=>e.zoneId))]})
  return [...catalog.processes.map(p=>group(p.id,p,catalog.equipment.filter(e=>e.sopId===p.id))),group('unassigned',null,catalog.equipment.filter(e=>!e.sopId||!known.has(e.sopId)))]
}
export function atlasEquipment(group:AtlasGroup,query:string,catalog:Catalog) {
  const zones=new Map(catalog.zones.map(z=>[z.id,z.name]))
  const tokens=query.trim().toLocaleLowerCase().split(/\s+/).filter(Boolean)
  return group.equipment.filter(e=>tokens.every(t=>[e.id,e.name,e.brand,e.model,e.zoneId,zones.get(e.zoneId)||''].join(' ').toLocaleLowerCase().includes(t)))
}
