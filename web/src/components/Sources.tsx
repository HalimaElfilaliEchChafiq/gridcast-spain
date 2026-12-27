import { useIsFetching } from '@tanstack/react-query';

const LICENSE = 'https://creativecommons.org/licenses/by/4.0/';

/** Credits that the data licenses ask for. Appears with the content, so it never moves. */
export function Sources() {
  const waiting = useIsFetching({ predicate: ({ state }) => state.data === undefined });
  if (waiting > 0) return null;
  return (
    <footer className="sources">
      Demand and operator forecast: <a href="https://www.ree.es/en">Red Eléctrica de España</a>.
      Weather: <a href="https://open-meteo.com">Open-Meteo</a>,{' '}
      <a href={LICENSE}>CC&nbsp;BY&nbsp;4.0</a>. Map:{' '}
      <a href="https://www.ign.es">Instituto Geográfico Nacional</a>,{' '}
      <a href={LICENSE}>CC&nbsp;BY&nbsp;4.0</a>. Independent project, not linked to Red Eléctrica.
    </footer>
  );
}
