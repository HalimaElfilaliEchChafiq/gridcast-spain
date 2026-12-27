# 0005. Direct forecasts of a ratio, one row per target hour

Status: accepted.

## Context

A model can forecast hour after hour and feed its own answers back (recursive), or answer every hour
of the target day at once (direct). It can predict megawatts, or something with the same scale in
every zone. Demand spans four orders of magnitude between El Hierro and the national system.

## Decision

- **Direct.** Each target hour is one row whose features were known at the issue time. Errors do not
  feed on themselves, and the leakage test can inspect a plain table.
- **Relative target.** Tabular models predict `log(demand / reference)`. The reference is the mean of
  the latest four same weekdays, skipping public holidays. Trees cannot extrapolate, and the ratio
  keeps a growing system inside the range they have seen.
- **Weather against the reference days.** The key inputs are the changes in temperature, sunshine and
  cloud cover since those four days. Rooftop solar panels hide demand around noon, so a reference from
  cloudy weeks is too high for a sunny day.
- **Recent response.** A small discounted regression per clock hour estimates how strongly demand has
  reacted to weather in the latest weeks. Its slopes are features, so newly installed panels are
  picked up without waiting for a year of data.
- Neural and pretrained models read the raw series, normalised per window.

## Consequences

- Week-ahead forecasts train one model per lead time.
- The library `mlforecast` was considered. Its features are built around lags of one series; the
  issue-time rule for weather by publication date had to be written here anyway.
