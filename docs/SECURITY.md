# Security

## What there is to protect

GridCast Spain handles public data and stores nothing about its users. There are no accounts, no
cookies and no keys. The assets are the integrity of the forecasts, the availability of the service
and the computer it runs on.

## Threat model

| Threat (STRIDE) | Where | Control |
|---|---|---|
| Spoofing a data source | downloads | HTTPS with certificate checks; host names come from the code or from `GRIDCAST_CURVE_BASE_URL`, never from a request |
| Tampering with data | downloads | Pandera contracts reject duplicates, impossible values and wrong units before storage |
| Tampering with the build | dependencies | lockfiles for Python and JavaScript, frozen installs, `pip-audit` and `pnpm audit` in CI, CI actions pinned to a commit |
| Repudiation | scheduler | structured logs of every download, fold and publication |
| Information disclosure | repository | `gitleaks` on the whole history, a guard against private files, local paths and e-mail addresses |
| Information disclosure | API errors | messages name the unknown zone or day, never a path or a stack trace |
| Denial of service | API | answers come from memory; scenario inputs have limits (8 degrees either way, one day); the memory of the API and the scheduler is capped |
| Elevation of privilege | containers | user 10001, no capabilities, `no-new-privileges`, no build tools in the final image |
| Script injection | dashboard | content security policy with only its own origin, React escaping, no raw HTML |

## Exposure

The compose file binds the port to `127.0.0.1`. The API has no authentication, because it only reads
public forecasts. Put it behind a reverse proxy with TLS and rate limits before opening it to a
network.

## Known limits

- The operator's public curves have no signature. A wrong value inside the plausible range would pass
  the checks; the next daily download replaces it if the source corrects it.
- LightGBM 4.7.0, the newest release, has an open advisory (CVE-2026-92786): a crafted model file can
  write outside its memory during SHAP prediction. The application loads only the model file that it
  wrote itself and never asks for SHAP values. CI skips this one advisory until a fixed release exists.
- Inline styles are allowed in the content security policy because the chart library writes them.

## Reporting a problem

Open an issue without technical details and ask for a private channel.
