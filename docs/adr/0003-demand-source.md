# 0003. Demand comes from the public curves of the grid operator

Date checked: 2026-12-26. Status: accepted.

## Context

The project needs at least six years of hourly demand for twelve series of very different sizes, and
it must run without an account.

## Options considered

1. ESIOS API. Long history, but it needs a personal token requested by e-mail.
2. REData API (`apidatos.ree.es`). No token. Hourly demand is served for the national system only.
3. The curves behind the operator's public demand page (`demanda.ree.es`). No token, one request per
   day and system, five-minute resolution, every island system included.

## Decision

Option 3. Days are requested one by one in local time, which rules out the usual pagination error
of losing the last day of every month. Raw answers are cached once they are final: a complete
day after ten days, a day with a gap after sixty. A second run downloads nothing twice.

A day counts as complete when it has 23, 24 or 25 local hours, depending on the clock change.
Incomplete days are requested again and stay flagged when the source has a gap. Missing hours are
never filled with zero.

## Consequences

- No key is needed for anything.
- The operator's [legal notice](https://www.ree.es/en/legal-notice-privacy-policy) allows information
  and academic use, not commercial use, and asks to name the source and the date of the data. The
  repository therefore holds no copy of the data.
- The source also holds a forecast by the operator. It is revised during the day itself; see 0004.
- A first full download takes a few hours because of the one-day requests.
