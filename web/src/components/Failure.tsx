import { Link, useRouteError } from 'react-router';

/** Last resort when a page fails to render. */
export function Failure() {
  const error = useRouteError();
  return (
    <main className="failure">
      <h1>This page could not be drawn</h1>
      <p>{error instanceof Error ? error.message : 'An unexpected error occurred.'}</p>
      <button
        type="button"
        className="button"
        onClick={() => {
          window.location.reload();
        }}
      >
        Reload the page
      </button>
      <p>
        <a href={import.meta.env.BASE_URL}>Go to the overview</a>
      </p>
    </main>
  );
}

export function NotFound() {
  return (
    <article className="page">
      <h1>No page at this address</h1>
      <p>
        Go back to the <Link to="/">overview</Link> or choose a system from the list.
      </p>
    </article>
  );
}
