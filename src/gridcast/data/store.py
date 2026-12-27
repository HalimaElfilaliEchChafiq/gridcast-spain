"""Parquet storage partitioned by zone and year, queried through DuckDB."""

import json
from pathlib import Path

import duckdb
import polars as pl


class Store:
    """Reads and writes the processed series."""

    def __init__(self, root: Path) -> None:
        self.root = root

    def write_series(self, kind: str, zone: str, frame: pl.DataFrame) -> None:
        """Merge new hours into one file per UTC year; new values win over stored ones."""
        for (year,), part in frame.with_columns(year=pl.col("ts").dt.year()).group_by("year"):
            path = self.root / kind / f"zone={zone}" / f"year={year}" / "part.parquet"
            path.parent.mkdir(parents=True, exist_ok=True)
            merged = part.drop("year")
            if path.exists():
                merged = pl.concat([pl.read_parquet(path), merged]).unique(
                    "ts", keep="last", maintain_order=True
                )
            partial = path.with_suffix(".tmp")
            merged.sort("ts").write_parquet(partial)
            partial.replace(path)

    def read_series(self, kind: str, zone: str) -> pl.DataFrame:
        """Return the full series of one zone, sorted by time."""
        pattern = self.root / kind / f"zone={zone}" / "*" / "part.parquet"
        if not list((self.root / kind / f"zone={zone}").glob("*/part.parquet")):
            raise FileNotFoundError(
                f"No {kind} data for zone '{zone}' in {self.root}. Run `gridcast data` first."
            )
        return pl.read_parquet(str(pattern), hive_partitioning=False).sort("ts")

    def zones(self, kind: str) -> list[str]:
        """Return the zones that have at least one stored file."""
        return sorted(
            {
                p.parent.parent.name.removeprefix("zone=")
                for p in self.root.glob(f"{kind}/*/*/*.parquet")
            }
        )

    def write_table(self, name: str, frame: pl.DataFrame) -> None:
        """Write a table that is not partitioned."""
        self.root.mkdir(parents=True, exist_ok=True)
        path = self.root / f"{name}.parquet"
        partial = path.with_suffix(".tmp")
        frame.write_parquet(partial)
        partial.replace(path)

    def merge_table(self, name: str, frame: pl.DataFrame, keys: list[str]) -> None:
        """Add rows to a table; new rows replace stored ones with the same keys."""
        path = self.root / f"{name}.parquet"
        if path.exists():
            stored = pl.read_parquet(path)
            frame = pl.concat([stored, frame.select(stored.columns)])
        self.write_table(name, frame.unique(keys, keep="last", maintain_order=True))

    def has_table(self, name: str) -> bool:
        """Tell whether a table has been written."""
        return (self.root / f"{name}.parquet").exists()

    def read_table(self, name: str) -> pl.DataFrame:
        """Return a table that is not partitioned."""
        return pl.read_parquet(self.root / f"{name}.parquet")

    def query(self, sql: str) -> pl.DataFrame:
        """Run SQL over the demand series exposed as the view ``demand``."""
        with duckdb.connect() as connection:
            glob = (self.root / "demand" / "*" / "*" / "part.parquet").as_posix()
            connection.execute(
                "CREATE VIEW demand AS SELECT * FROM "  # noqa: S608 - path from configuration
                f"read_parquet('{glob}', hive_partitioning = true)"
            )
            result = pl.from_arrow(connection.sql(sql).to_arrow_table())
            return result if isinstance(result, pl.DataFrame) else result.to_frame()

    def write_report(self, name: str, content: object) -> Path:
        """Write a JSON report next to the data."""
        path = self.root / "reports" / f"{name}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(content, indent=2, default=str), encoding="utf-8")
        return path
