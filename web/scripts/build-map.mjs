// Builds src/charts/spain.json: one shape per electricity system, from the public
// boundaries of the Instituto Geográfico Nacional (CC BY 4.0) packaged by es-atlas.
import { readFile, writeFile } from 'node:fs/promises';

import { geoCentroid } from 'd3-geo';
import { feature, merge } from 'topojson-client';

const source = new URL('../node_modules/es-atlas/es/autonomous_regions.json', import.meta.url);
const target = new URL('../src/charts/spain.json', import.meta.url);
const topology = JSON.parse(await readFile(source, 'utf8'));
const regions = topology.objects.autonomous_regions.geometries;

const BALEARIC = '04';
const CANARY = '05';
const NOT_MAINLAND = new Set([BALEARIC, CANARY, '18', '19', '20']);

/** Eastern limit of each island's longitude, west to east. */
const ISLANDS = [
  { east: -17.6, zone: 'la_palma' },
  { east: -17.05, zone: 'la_gomera' },
  { east: -16, zone: 'tenerife' },
  { east: -15.2, zone: 'gran_canaria' },
  { east: 0, zone: 'lanzarote_fuerteventura' },
];

function islandOf([longitude, latitude]) {
  if (longitude < -17.6 && latitude < 28.2) return 'el_hierro';
  return ISLANDS.find((island) => longitude < island.east).zone;
}

const DIGITS = 1e4;
function round(value) {
  return Array.isArray(value) ? value.map(round) : Math.round(value * DIGITS) / DIGITS;
}
function shape(zone, coordinates) {
  return {
    type: 'Feature',
    properties: { zone },
    geometry: { type: 'MultiPolygon', coordinates: round(coordinates) },
  };
}

const mainland = merge(
  topology,
  regions.filter((region) => !NOT_MAINLAND.has(region.id)),
);
const balearic = feature(
  topology,
  regions.find((region) => region.id === BALEARIC),
);
const canary = feature(
  topology,
  regions.find((region) => region.id === CANARY),
);

const islands = new Map();
for (const polygon of canary.geometry.coordinates) {
  const zone = islandOf(geoCentroid({ type: 'Polygon', coordinates: polygon }));
  islands.set(zone, [...(islands.get(zone) ?? []), polygon]);
}

const features = [
  shape('peninsula', mainland.coordinates),
  shape('balearic', balearic.geometry.coordinates),
  ...[...islands].map(([zone, polygons]) => shape(zone, polygons)),
];
await writeFile(target, `${JSON.stringify({ type: 'FeatureCollection', features })}\n`);
for (const item of features) {
  const centre = geoCentroid(item).map((v) => v.toFixed(2));
  console.info(item.properties.zone, item.geometry.coordinates.length, centre.join(', '));
}
