"""Bounded tabular ingestion and deterministic descriptive analysis."""
import io
import math
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd

MAX_BYTES = 5 * 1024 * 1024
MAX_ROWS = 10_000
MAX_COLUMNS = 50


def load_table(content: bytes, name: str, *, max_bytes=MAX_BYTES,max_rows=MAX_ROWS,max_columns=MAX_COLUMNS,beta=False) -> pd.DataFrame:
    if not content or len(content) > max_bytes:
        raise ValueError(f"Choose a non-empty file of at most {max_bytes//(1024*1024)} MB.")
    suffix = Path(name).suffix.lower()
    if suffix not in {".csv", ".xlsx"}:
        raise ValueError("Choose a CSV or Excel (.xlsx) file.")
    try:
        if suffix == ".csv":
            frame = pd.read_csv(io.BytesIO(content), nrows=max_rows + 1, encoding="utf-8-sig")
        else:
            with zipfile.ZipFile(io.BytesIO(content)) as archive:
                if sum(item.file_size for item in archive.infolist()) > (8 if beta else 40) * 1024 * 1024:
                    raise ValueError("This Excel workbook expands beyond the safe size limit.")
            frame = pd.read_excel(io.BytesIO(content), nrows=max_rows + 1, engine="openpyxl")
    except ValueError as exc:
        raise ValueError("Could not read this file. " + str(exc)) from exc
    except Exception as exc:
        raise ValueError("Could not read this spreadsheet. Check its format.") from exc
    if frame.empty or not 1 <= len(frame.columns) <= max_columns or len(frame) > max_rows:
        raise ValueError(f"Use 1–{max_rows:,} records with no more than {max_columns} columns.")
    frame.columns = [str(c).strip() for c in frame.columns]
    if any(not c or len(c)>120 for c in frame.columns) or len(set(frame.columns)) != len(frame.columns):
        raise ValueError("Column names must be unique, non-empty, and under 121 characters.")
    frame=frame.replace([np.inf, -np.inf], np.nan)
    if beta:
        if frame.memory_usage(deep=True).sum()>4*1024*1024:
            raise ValueError("This spreadsheet needs too much memory for the beta. Reduce rows or text fields.")
        for c in frame.select_dtypes(exclude="number"):
            if frame[c].dropna().astype(str).str.len().gt(1024).any():
                raise ValueError("Keep individual text values under 1,025 characters.")
        for c in frame.select_dtypes(include="number"):
            if frame[c].astype(float).abs().gt(1e12).any():
                raise ValueError("Numbers outside ±1 trillion are not supported in this beta.")
    return frame


def scalar(value):
    if pd.isna(value):
        return None
    if isinstance(value, np.generic):
        return value.item()
    if isinstance(value, (pd.Timestamp, pd.Timedelta)):
        return str(value)
    if isinstance(value, (str, int, float, bool)):
        return value
    return str(value)


def records(frame):
    return [{str(k): scalar(v) for k, v in row.items()} for row in frame.to_dict("records")]


def profile(frame: pd.DataFrame) -> dict:
    cols = []
    insights = []
    missing = int(frame.isna().sum().sum())
    dupes = int(frame.duplicated().sum())
    for name in frame:
        s = frame[name]
        clean = s.dropna()
        numeric = pd.api.types.is_numeric_dtype(s) and not pd.api.types.is_bool_dtype(s)
        counts = clean.astype(str).value_counts().head(7)
        col = dict(name=name, kind="number" if numeric else "category",
                   missing=int(s.isna().sum()), unique=int(s.nunique()),
                   examples=[scalar(v) for v in clean.head(4)],
                   categories=[{"label": str(k), "count": int(v)} for k,v in counts.items()])
        if numeric and not clean.empty:
            col["summary"] = {"min": float(clean.min()), "max": float(clean.max()),
                              "median": float(clean.median()), "mean": float(clean.mean())}
        cols.append(col)
    if missing:
        biggest = max(cols, key=lambda c: c["missing"])
        insights.append({"title": "Some information is missing", "text": f"{missing:,} cells are blank. {biggest['name']} has the most missing entries ({biggest['missing']:,}). Leave unknown values blank rather than guessing them."})
    else:
        insights.append({"title": "No blank cells found", "text": "Every cell in the imported records contains a value. This does not guarantee the values are correct."})
    if dupes:
        insights.append({"title": "Repeated records detected", "text": f"{dupes:,} rows repeat earlier rows exactly. Review them before removing any; repeat events can be legitimate."})
    numeric = frame.select_dtypes(include="number")
    if numeric.shape[1] >= 2:
        corr = numeric.corr(min_periods=8)
        pairs = [(abs(float(corr.iloc[i,j])), str(corr.index[i]), str(corr.columns[j]), float(corr.iloc[i,j]))
                 for i in range(len(corr)) for j in range(i) if pd.notna(corr.iloc[i,j])]
        if pairs:
            strongest = max(pairs)
            insights.append({"title": "Two measurements move together", "text": f"{strongest[1]} and {strongest[2]} have Pearson correlation {strongest[3]:+.2f} in these records. Correlation alone does not establish cause and effect."})
    return {"rows": len(frame), "columns": len(cols), "missing": missing, "duplicates": dupes,
            "fields": cols, "preview": records(frame.head(8)), "insights": insights}


def export_csv(frame):
    # Protect spreadsheet consumers from CSV formula injection in text values.
    safe = frame.copy()
    safe.columns = [("'" + c) if c.lstrip().startswith(("=", "+", "-", "@")) else c for c in safe.columns]
    for c in safe.select_dtypes(exclude="number").columns:
        safe[c] = safe[c].map(lambda v: "'" + v if isinstance(v, str) and v.lstrip("\t\r\n ").startswith(("=", "+", "-", "@")) else v)
    return safe.to_csv(index=False)
