import { useEffect, useRef } from 'react';
import { NavLink, Outlet, useLocation } from 'react-router';

import { reveal } from '../lib/reveal';
import { useView } from '../lib/view';
import { CommandPalette } from './CommandPalette';
import { DayStepper } from './DayStepper';
import { PAGES } from './pages';
import { Sources } from './Sources';
import { SystemsBoard } from './SystemsBoard';

const DAILY_PAGES = ['/', '/forecast', '/what-if'];

export function Shell() {
  const { params } = useView();
  const { pathname } = useLocation();
  const tabs = useRef<HTMLElement>(null);
  useEffect(() => {
    reveal(tabs.current, '.active');
  }, [pathname]);
  return (
    <div className="shell">
      <a className="skip-link" href="#main">
        Skip to content
      </a>
      <header className="topbar">
        <NavLink to={{ pathname: '/', search: params.toString() }} className="brand">
          <img src={`${import.meta.env.BASE_URL}icon.svg`} alt="" width="24" height="24" />
          GridCast Spain
        </NavLink>
        <nav ref={tabs} className="tabs" aria-label="Pages">
          {PAGES.map((page) => (
            <NavLink
              key={page.path}
              to={{ pathname: page.path, search: params.toString() }}
              end={page.path === '/'}
            >
              {page.label}
            </NavLink>
          ))}
        </nav>
        <div className="topbar-tools">
          <CommandPalette />
          {DAILY_PAGES.includes(pathname) && <DayStepper />}
        </div>
      </header>
      <SystemsBoard />
      <main id="main" tabIndex={-1}>
        <Outlet />
        <Sources />
      </main>
    </div>
  );
}
