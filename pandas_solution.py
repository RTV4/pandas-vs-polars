from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

DATASET_PATH = Path(__file__).with_name("dataset.csv")


NUMERIC_TEXT_COLUMNS = ["lamp_distance_cm", "temperature_c", "voltage_v", "current_a"]
NUMERIC_COLUMNS = [
    "angle_deg",
    "light_intensity_lux",
    "power_w",
]


def _normalize_numeric_text(series: pd.Series) -> pd.Series:
    """Convert values like '100 cm', '50cm', '4,9', '0,76' to float."""
    cleaned = (
        series.astype("string")
        .str.strip()
        .str.replace(",", ".", regex=False)
        .str.replace(r"[^0-9\.-]", "", regex=True)
    )
    return pd.to_numeric(cleaned, errors="coerce")


def clean_data(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()

    # --- text cleanup ---
    object_cols = df.select_dtypes(include="object").columns
    for col in object_cols:
        df[col] = df[col].astype("string").str.strip()
        df[col] = df[col].replace({"nan": pd.NA, "None": pd.NA, "": pd.NA, "not recorded": pd.NA})

    df["team"] = df["team"].replace({
        "Tesla ": "Tesla",
        " Tesla": "Tesla",
        "Nova ": "Nova",
        " Aquila": "Aquila",
    })
    df["room"] = df["room"].replace({"Roof ": "Roof", "lab-1": "Lab-1"})
    df["weather"] = df["weather"].replace({
        "partly-cloudy ": "partly-cloudy",
        " cloudy": "cloudy",
        " indoor-lamp": "indoor-lamp",
        "indoor lamp": "indoor-lamp",
        "suny": "sunny",
        "sunny ": "sunny",
    })
    df["panel_id"] = df["panel_id"].replace({"SP_201": "SP-201"})
    df["operator"] = df["operator"].replace({"David ": "David", "Klára ": "Klára", " Anna": "Anna"})

    # --- type conversion ---
    for col in NUMERIC_TEXT_COLUMNS:
        df[col] = _normalize_numeric_text(df[col])

    for col in NUMERIC_COLUMNS:
        df[col] = pd.to_numeric(df[col], errors="coerce")

    df["timestamp"] = pd.to_datetime(df["timestamp"], errors="coerce")

    # --- invalid values -> NaN ---
    df.loc[df["lamp_distance_cm"] < 0, "lamp_distance_cm"] = np.nan
    df.loc[(df["angle_deg"] < 0) | (df["angle_deg"] > 90), "angle_deg"] = np.nan
    df.loc[df["light_intensity_lux"] < 0, "light_intensity_lux"] = np.nan
    df.loc[df["power_w"] < 0, "power_w"] = np.nan
    df.loc[(df["temperature_c"] < -10) | (df["temperature_c"] > 60), "temperature_c"] = np.nan
    df.loc[(df["voltage_v"] <= 0) | (df["voltage_v"] > 10), "voltage_v"] = np.nan
    df.loc[(df["current_a"] <= 0) | (df["current_a"] > 2), "current_a"] = np.nan

    # --- infer missing U / I from P = U * I ---
    voltage_mask = (
        df["voltage_v"].isna()
        & df["power_w"].notna()
        & df["current_a"].notna()
        & (df["current_a"] != 0)
    )
    df.loc[voltage_mask, "voltage_v"] = df.loc[voltage_mask, "power_w"] / df.loc[voltage_mask, "current_a"]

    current_mask = (
        df["current_a"].isna()
        & df["power_w"].notna()
        & df["voltage_v"].notna()
        & (df["voltage_v"] != 0)
    )
    df.loc[current_mask, "current_a"] = df.loc[current_mask, "power_w"] / df.loc[current_mask, "voltage_v"]

    # --- heuristic fixes for categories ---
    df.loc[df["weather"].isna() & (df["room"] == "Roof"), "weather"] = "sunny"
    df.loc[
        df["weather"].isna() & df["room"].fillna("").str.startswith("Lab"),
        "weather",
    ] = "indoor-lamp"
    df.loc[df["room"].isna() & (df["weather"] == "indoor-lamp"), "room"] = "Lab-1"
    df.loc[
        df["room"].isna() & df["weather"].isin(["sunny", "cloudy", "partly-cloudy"]),
        "room",
    ] = "Roof"

    # --- fill numeric nulls with grouped medians -> room median -> global median ---
    numeric_fill_cols = [
        "lamp_distance_cm",
        "angle_deg",
        "light_intensity_lux",
        "temperature_c",
        "voltage_v",
        "current_a",
        "power_w",
    ]
    for col in numeric_fill_cols:
        df[col] = df[col].fillna(df.groupby(["room", "panel_id", "weather"])[col].transform("median"))
        df[col] = df[col].fillna(df.groupby("room")[col].transform("median"))
        df[col] = df[col].fillna(df[col].median())

    # --- fill remaining text/date gaps ---
    if df["timestamp"].notna().any():
        df["timestamp"] = df["timestamp"].fillna(df["timestamp"].mode().iloc[0])
    df["operator"] = df["operator"].fillna("unknown")
    df["notes"] = df["notes"].fillna("")

    # --- duplicates ---
    df = df.drop_duplicates()
    quality_cols = [
        "room",
        "weather",
        "lamp_distance_cm",
        "angle_deg",
        "light_intensity_lux",
        "temperature_c",
        "voltage_v",
        "current_a",
        "power_w",
        "timestamp",
        "operator",
    ]
    df["_quality_score"] = df[quality_cols].notna().sum(axis=1)
    df = (
        df.sort_values(["measurement_id", "_quality_score"], ascending=[True, False])
        .drop_duplicates(subset=["measurement_id"], keep="first")
        .drop(columns=["_quality_score"])
    )

    # --- derived columns ---
    df["power_calc"] = df["voltage_v"] * df["current_a"]
    df["power_diff_abs"] = (df["power_w"] - df["power_calc"]).abs()
    df["power_diff_pct"] = np.where(
        df["power_calc"].abs() > 1e-12,
        df["power_diff_abs"] / df["power_calc"] * 100,
        np.nan,
    )

    return df.sort_values("measurement_id").reset_index(drop=True)


def summarize(raw: pd.DataFrame, clean: pd.DataFrame) -> dict:
    raw_num_distance = _normalize_numeric_text(raw["lamp_distance_cm"])
    raw_num_voltage = _normalize_numeric_text(raw["voltage_v"])
    raw_num_current = _normalize_numeric_text(raw["current_a"])
    raw_num_temp = _normalize_numeric_text(raw["temperature_c"])

    angle_summary = (
        clean.groupby("angle_deg", as_index=False)
        .agg(mean_power_w=("power_w", "mean"), count=("power_w", "size"))
        .sort_values("angle_deg")
    )
    angle_summary["mean_power_w"] = angle_summary["mean_power_w"].round(4)

    weather_summary = (
        clean.groupby("weather", as_index=False)
        .agg(mean_power_w=("power_w", "mean"), count=("power_w", "size"))
        .sort_values("mean_power_w", ascending=False)
    )
    weather_summary["mean_power_w"] = weather_summary["mean_power_w"].round(4)

    panel_summary = (
        clean.groupby("panel_id", as_index=False)
        .agg(mean_power_w=("power_w", "mean"), count=("power_w", "size"))
        .sort_values("mean_power_w", ascending=False)
    )
    panel_summary["mean_power_w"] = panel_summary["mean_power_w"].round(4)

    top_realistic = (
        clean[(clean["power_w"] <= 10) & (clean["light_intensity_lux"] <= 120000)]
        .sort_values("power_w", ascending=False)
        .head(5)[["measurement_id", "panel_id", "room", "weather", "angle_deg", "light_intensity_lux", "power_w"]]
    )

    q1, q3 = clean["power_w"].quantile([0.25, 0.75])
    power_upper = q3 + 1.5 * (q3 - q1)
    anomalies = (
        clean[
            (clean["power_w"] > power_upper)
            | (clean["light_intensity_lux"] > 120000)
            | ((clean["weather"] == "indoor-lamp") & (clean["power_w"] > 5))
        ]
        .sort_values(["power_w", "light_intensity_lux"], ascending=False)
        .head(10)[["measurement_id", "panel_id", "room", "weather", "angle_deg", "light_intensity_lux", "voltage_v", "current_a", "power_w"]]
    )

    summary = {
        "raw_shape": list(raw.shape),
        "clean_shape": list(clean.shape),
        "problematic_columns": [
            "lamp_distance_cm",
            "temperature_c",
            "voltage_v",
            "current_a",
            "room",
            "weather",
            "panel_id",
            "team",
            "timestamp",
        ],
        "errors_found": {
            "negative_distance": int((raw_num_distance < 0).sum()),
            "invalid_angle": int(((pd.to_numeric(raw["angle_deg"], errors="coerce") < 0) | (pd.to_numeric(raw["angle_deg"], errors="coerce") > 90)).sum()),
            "negative_lux": int((pd.to_numeric(raw["light_intensity_lux"], errors="coerce") < 0).sum()),
            "negative_power": int((pd.to_numeric(raw["power_w"], errors="coerce") < 0).sum()),
            "implausible_temperature": int(((raw_num_temp < -10) | (raw_num_temp > 60)).sum()),
            "implausible_voltage": int(((raw_num_voltage <= 0) | (raw_num_voltage > 10)).sum()),
            "implausible_current": int(((raw_num_current <= 0) | (raw_num_current > 2)).sum()),
            "exact_duplicates": int(raw.duplicated().sum()),
            "duplicate_measurement_ids": int(raw["measurement_id"].duplicated().sum()),
        },
        "power_vs_calc": {
            "correlation_light_power": round(float(clean["light_intensity_lux"].corr(clean["power_w"])), 4),
            "share_within_10_percent": round(float((clean["power_diff_pct"] <= 10).mean()), 4),
            "median_relative_difference_percent": round(float(clean["power_diff_pct"].median()), 4),
        },
        "angle_summary": angle_summary.to_dict(orient="records"),
        "weather_summary": weather_summary.to_dict(orient="records"),
        "panel_summary": panel_summary.to_dict(orient="records"),
        "best_realistic_conditions": top_realistic.to_dict(orient="records"),
        "anomalies": anomalies.to_dict(orient="records"),
    }
    return summary


def main() -> None:
    raw = pd.read_csv(DATASET_PATH)
    print("=== HEAD (raw) ===")
    print(raw.head())
    print("\n=== INFO (raw) ===")
    raw.info()

    clean = clean_data(raw)
    summary = summarize(raw, clean)

    print("\n=== CLEANED DATASET PREVIEW ===")
    print(clean.head())
    print("\n=== SUMMARY ===")
    print(json.dumps(summary, indent=2, ensure_ascii=False, default=str))


if __name__ == "__main__":
    main()
