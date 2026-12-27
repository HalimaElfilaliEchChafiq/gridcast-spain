import { geoConicConformal, geoMercator, geoPath, type GeoProjection } from 'd3-geo';
import { useNavigate } from 'react-router';

import type { ZoneOverview } from '../lib/api';
import { megawatts, versusNormal } from '../lib/format';
import { useView } from '../lib/view';
import { DIVERGING_STEPS, needsLightText, versusNormalColour } from './scales';
import shapes from './spain.json';

type Feature = GeoJSON.Feature<GeoJSON.Geometry, { zone: string }>;
const FEATURES = (shapes as unknown as GeoJSON.FeatureCollection).features as Feature[];
const WIDTH = 1000;
const HEIGHT = 700;
const CANARY_BOX = { x: 640, y: 500, width: 350, height: 168 };

const CANARY = new Set([
  'gran_canaria',
  'tenerife',
  'lanzarote_fuerteventura',
  'la_palma',
  'la_gomera',
  'el_hierro',
]);

function collection(features: Feature[]): GeoJSON.FeatureCollection {
  return { type: 'FeatureCollection', features };
}

/** The two cities in North Africa are too small to see, so they get a marker. */
const MARKERS = [
  { zone: 'ceuta', at: [-5.32, 35.89] },
  { zone: 'melilla', at: [-2.94, 35.29] },
] as const;

function asPoint({ zone, at }: (typeof MARKERS)[number]): Feature {
  return {
    type: 'Feature',
    properties: { zone },
    geometry: { type: 'Point', coordinates: [at[0], at[1]] },
  };
}

const mainland = FEATURES.filter((f) => !CANARY.has(f.properties.zone));
const islands = FEATURES.filter((f) => CANARY.has(f.properties.zone));
const mainProjection = geoConicConformal()
  .parallels([37, 43])
  .rotate([3, 0])
  .fitExtent(
    [
      [10, 10],
      [WIDTH - 30, HEIGHT - 48],
    ],
    collection([...mainland, ...MARKERS.map(asPoint)]),
  );
const canaryProjection = geoMercator().fitExtent(
  [
    [CANARY_BOX.x + 16, CANARY_BOX.y + 30],
    [CANARY_BOX.x + CANARY_BOX.width - 16, CANARY_BOX.y + CANARY_BOX.height - 16],
  ],
  collection(islands),
);

const LABELS: Record<string, { dx: number; dy: number; anchor: 'start' | 'middle' | 'end' }> = {
  peninsula: { dx: 0, dy: 0, anchor: 'middle' },
  balearic: { dx: 20, dy: -84, anchor: 'middle' },
  ceuta: { dx: -12, dy: 5, anchor: 'end' },
  melilla: { dx: 12, dy: 5, anchor: 'start' },
};

function regionColour(data: ZoneOverview | undefined): string {
  return data?.versus_normal == null ? 'var(--sunken)' : versusNormalColour(data.versus_normal);
}

function Region({
  feature,
  projection,
  data,
  onSelect,
}: {
  feature: Feature;
  projection: GeoProjection;
  data: ZoneOverview | undefined;
  onSelect: (zone: string) => void;
}) {
  const path = geoPath(projection)(feature) ?? '';
  return (
    <path
      d={path}
      className="map-region"
      fill={regionColour(data)}
      onClick={() => {
        onSelect(feature.properties.zone);
      }}
    >
      {data && (
        <title>
          {`${data.name}: ${versusNormal(data.versus_normal)} against normal, peak ${megawatts(data.peak)} MW`}
        </title>
      )}
    </path>
  );
}

export function SpainMap({ zones }: { zones: ZoneOverview[] }) {
  const navigate = useNavigate();
  const { params } = useView();
  const byKey = new Map(zones.map((zone) => [zone.key, zone]));
  const canary = byKey.get('canary');
  const known = zones.some((zone) => zone.versus_normal !== null);
  const open = (zone: string) => {
    const next = new URLSearchParams(params);
    next.set('zone', zone);
    void navigate({ pathname: '/forecast', search: next.toString() });
  };
  const summary = zones.map((z) => `${z.name} ${versusNormal(z.versus_normal)}`).join(', ');

  const label = (zone: string, x: number, y: number) => {
    const data = byKey.get(zone);
    const place = LABELS[zone];
    if (!data || !place) return null;
    const onDark =
      zone === 'peninsula' && data.versus_normal !== null && needsLightText(data.versus_normal);
    return (
      <text
        key={zone}
        x={x + place.dx}
        y={y + place.dy}
        textAnchor={place.anchor}
        className={onDark ? 'map-label map-label-light' : 'map-label'}
      >
        <tspan>{data.name}</tspan>
        <tspan x={x + place.dx} dy="1.25em" className="map-value">
          {data.versus_normal !== null && versusNormal(data.versus_normal)}
        </tspan>
      </text>
    );
  };

  return (
    <figure className="map">
      <svg
        viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
        role="img"
        aria-label={`Forecast demand against the seasonal normal: ${summary}`}
      >
        {mainland.map((feature, i) => (
          <Region
            key={i}
            feature={feature}
            projection={mainProjection}
            data={byKey.get(feature.properties.zone)}
            onSelect={open}
          />
        ))}
        {['peninsula', 'balearic'].map((zone) => {
          const centre = zone === 'peninsula' ? [-3.9, 40.6] : [2.95, 39.6];
          const [x, y] = mainProjection(centre as [number, number]) ?? [0, 0];
          return label(zone, x, y);
        })}
        {MARKERS.map(({ zone, at }) => {
          const [x, y] = mainProjection([at[0], at[1]]) ?? [0, 0];
          const data = byKey.get(zone);
          return (
            <g key={zone}>
              <circle
                cx={x}
                cy={y}
                r="7"
                className="map-region"
                fill={regionColour(data)}
                onClick={() => {
                  open(zone);
                }}
              />
              {label(zone, x, y)}
            </g>
          );
        })}
        <rect {...CANARY_BOX} className="map-inset" />
        <text x={CANARY_BOX.x + 12} y={CANARY_BOX.y + 22} className="map-label">
          Canary Islands
          <tspan className="map-value" dx="8">
            {canary?.versus_normal != null && versusNormal(canary.versus_normal)}
          </tspan>
        </text>
        {islands.map((feature, i) => (
          <Region
            key={i}
            feature={feature}
            projection={canaryProjection}
            data={byKey.get(feature.properties.zone)}
            onSelect={open}
          />
        ))}
      </svg>
      <figcaption>
        <span>
          {known
            ? 'Forecast energy against the normal level for this time of the year'
            : 'The normal level for this time of the year needs a year of history: use the full option'}
        </span>
        <ul className="legend-steps">
          {DIVERGING_STEPS.map((step) => (
            <li key={step.name}>
              <i style={{ background: `var(--${step.name})` }} />
              {step.label}
            </li>
          ))}
        </ul>
      </figcaption>
    </figure>
  );
}
