# 0008. The map is a projected drawing, not map tiles

Date checked: 2026-12-26. Status: accepted.

## Context

The overview colours the Spanish systems by demand against normal. The Canary Islands lie 1,000 km
to the south-west and are usually drawn in a frame of their own.

## Options considered

1. MapLibre GL with a tile server: panning and zooming, about 250 kB of script, an external service.
2. `d3-geo` with a small boundary file: no network requests, two projections in one drawing.

## Decision

Option 2. The question is "which system is unusual tomorrow", and nobody needs street level for it.
Small systems get a marker because Melilla and La Gomera are too small to click.

## Consequences

- The dashboard has no external requests, so the content security policy allows only its own origin.
- Boundaries come from the National Geographic Institute of Spain (CC BY 4.0) through `es-atlas`.
