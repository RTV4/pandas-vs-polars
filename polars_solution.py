from __future__ import annotations

import json
from pathlib import Path

import polars as pl

DATASET_PATH = Path(__file__).with_name("dataset.csv")


def clean_data(df: pl.DataFrame) -> pl.DataFrame:
    text_cols = [
        "team",
        "panel_id",
        "room",
        "weather",
        "lamp_distance_cm",
        "temperature_c",
        "voltage_v",
        "current_a",
        "timestamp",
        "operator",
        "notes",
    ]

    df = df.with_columns([
        pl.col(col)
        .cast(pl.Utf8)
        .str.strip_chars()
        .replace(["nan", "None", "", "not recorded"], [None, None, None, None])
        .alias(col)
        for col in text_cols
    ])

    df = df.with_columns([
        pl.col("team").replace({"Tesla ": "Tesla", " Tesla": "Tesla", "Nova ": "Nova", " Aquila": "Aquila"}),
        pl.col("room").replace({"Roof ": "Roof", "lab-1": "Lab-1"}),
        pl.col("weather").replace({
            "partly-cloudy ": "partly-cloudy",
            " cloudy": "cloudy",
            " indoor-lamp": "indoor-lamp",
            "indoor lamp": "indoor-lamp",
            "suny": "sunny",
            "sunny ": "sunny",
        }),
        pl.col("panel_id").replace({"SP_201": "SP-201"}),
        pl.col("operator").replace({"David ": "David", "Klára ": "Klára", " Anna": "Anna"}),
    ])

    for col in ["lamp_distance_cm", "temperature_c", "voltage_v", "current_a"]:
        df = df.with_columns(
            pl.col(col)
            .str.replace_all(",", ".")
            .str.replace_all(r"[^0-9\.-]", "")
            .cast(pl.Float64, strict=False)
            .alias(col)
        )

    df = df.with_columns([
        pl.col("angle_deg").cast(pl.Float64, strict=False),
        pl.col("light_intensity_lux").cast(pl.Float64, strict=False),
        pl.col("power_w").cast(pl.Float64, strict=False),
        pl.col("timestamp").str.strptime(pl.Datetime, format="%Y-%m-%d %H:%M:%S", strict=False),
    ])

    df = df.with_columns([
        pl.when(pl.col("lamp_distance_cm") < 0).then(None).otherwise(pl.col("lamp_distance_cm")).alias("lamp_distance_cm"),
        pl.when((pl.col("angle_deg") < 0) | (pl.col("angle_deg") > 90)).then(None).otherwise(pl.col("angle_deg")).alias("angle_deg"),
        pl.when(pl.col("light_intensity_lux") < 0).then(None).otherwise(pl.col("light_intensity_lux")).alias("light_intensity_lux"),
        pl.when(pl.col("power_w") < 0).then(None).otherwise(pl.col("power_w")).alias("power_w"),
        pl.when((pl.col("temperature_c") < -10) | (pl.col("temperature_c") > 60)).then(None).otherwise(pl.col("temperature_c")).alias("temperature_c"),
        pl.when((pl.col("voltage_v") <= 0) | (pl.col("voltage_v") > 10)).then(None).otherwise(pl.col("voltage_v")).alias("voltage_v"),
        pl.when((pl.col("current_a") <= 0) | (pl.col("current_a") > 2)).then(None).otherwise(pl.col("current_a")).alias("current_a"),
    ])

    df = df.with_columns([
        pl.when(pl.col("voltage_v").is_null() & pl.col("power_w").is_not_null() & pl.col("current_a").is_not_null() & (pl.col("current_a") != 0))
        .then(pl.col("power_w") / pl.col("current_a"))
        .otherwise(pl.col("voltage_v"))
        .alias("voltage_v"),
        pl.when(pl.col("current_a").is_null() & pl.col("power_w").is_not_null() & pl.col("voltage_v").is_not_null() & (pl.col("voltage_v") != 0))
        .then(pl.col("power_w") / pl.col("voltage_v"))
        .otherwise(pl.col("current_a"))
        .alias("current_a"),
    ])

    df = df.with_columns([
        pl.when(pl.col("weather").is_null() & (pl.col("room") == "Roof")).then(pl.lit("sunny"))
        .when(pl.col("weather").is_null() & pl.col("room").fill_null("").str.starts_with("Lab")).then(pl.lit("indoor-lamp"))
        .otherwise(pl.col("weather")).alias("weather"),
        pl.when(pl.col("room").is_null() & (pl.col("weather") == "indoor-lamp")).then(pl.lit("Lab-1"))
        .when(pl.col("room").is_null() & pl.col("weather").is_in(["sunny", "cloudy", "partly-cloudy"])).then(pl.lit("Roof"))
        .otherwise(pl.col("room")).alias("room"),
    ])

    for col in ["lamp_distance_cm", "angle_deg", "light_intensity_lux", "temperature_c", "voltage_v", "current_a", "power_w"]:
        df = df.with_columns(pl.col(col).fill_null(pl.col(col).median().over(["room", "panel_id", "weather"])).alias(col))
        df = df.with_columns(pl.col(col).fill_null(pl.col(col).median().over("room")).alias(col))
        df = df.with_columns(pl.col(col).fill_null(pl.col(col).median()).alias(col))

    timestamp_mode = df.select(pl.col("timestamp").drop_nulls().mode().first()).item()
    df = df.with_columns([
        pl.col("timestamp").fill_null(timestamp_mode).alias("timestamp"),
        pl.col("operator").fill_null("unknown").alias("operator"),
        pl.col("notes").fill_null("").alias("notes"),
    ])

    df = df.unique(maintain_order=True)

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
    quality_expr = pl.sum_horizontal([pl.col(c).is_not_null().cast(pl.Int64) for c in quality_cols]).alias("_quality_score")
    df = (
        df.with_columns(quality_expr)
        .sort(["measurement_id", "_quality_score"], descending=[False, True])
        .unique(subset=["measurement_id"], keep="first", maintain_order=True)
        .drop("_quality_score")
    )

    df = df.with_columns([
        (pl.col("voltage_v") * pl.col("current_a")).alias("power_calc"),
    ])
    df = df.with_columns([
        (pl.col("power_w") - pl.col("power_calc")).abs().alias("power_diff_abs"),
        pl.when(pl.col("power_calc").abs() > 1e-12)
        .then((pl.col("power_w") - pl.col("power_calc")).abs() / pl.col("power_calc") * 100)
        .otherwise(None)
        .alias("power_diff_pct"),
    ])

    return df.sort("measurement_id")


def summarize(raw: pl.DataFrame, clean: pl.DataFrame) -> dict:
    raw_distance = raw.with_columns(
        pl.col("lamp_distance_cm").cast(pl.Utf8).str.replace_all(",", ".").str.replace_all(r"[^0-9\.-]", "").cast(pl.Float64, strict=False).alias("x")
    )
    raw_voltage = raw.with_columns(
        pl.col("voltage_v").cast(pl.Utf8).str.replace_all(",", ".").str.replace_all(r"[^0-9\.-]", "").cast(pl.Float64, strict=False).alias("x")
    )
    raw_current = raw.with_columns(
        pl.col("current_a").cast(pl.Utf8).str.replace_all(",", ".").str.replace_all(r"[^0-9\.-]", "").cast(pl.Float64, strict=False).alias("x")
    )
    raw_temp = raw.with_columns(
        pl.col("temperature_c").cast(pl.Utf8).str.replace_all(",", ".").str.replace_all(r"[^0-9\.-]", "").cast(pl.Float64, strict=False).alias("x")
    )

    angle_summary = (
        clean.group_by("angle_deg")
        .agg([
            pl.col("power_w").mean().round(4).alias("mean_power_w"),
            pl.len().alias("count"),
        ])
        .sort("angle_deg")
        .to_dicts()
    )

    weather_summary = (
        clean.group_by("weather")
        .agg([
            pl.col("power_w").mean().round(4).alias("mean_power_w"),
            pl.len().alias("count"),
        ])
        .sort("mean_power_w", descending=True)
        .to_dicts()
    )

    panel_summary = (
        clean.group_by("panel_id")
        .agg([
            pl.col("power_w").mean().round(4).alias("mean_power_w"),
            pl.len().alias("count"),
        ])
        .sort("mean_power_w", descending=True)
        .to_dicts()
    )

    top_realistic = (
        clean.filter((pl.col("power_w") <= 10) & (pl.col("light_intensity_lux") <= 120000))
        .sort("power_w", descending=True)
        .head(5)
        .select(["measurement_id", "panel_id", "room", "weather", "angle_deg", "light_intensity_lux", "power_w"])
        .to_dicts()
    )

    q = clean.select([
        pl.col("power_w").quantile(0.25).alias("q1"),
        pl.col("power_w").quantile(0.75).alias("q3"),
    ]).to_dicts()[0]
    power_upper = q["q3"] + 1.5 * (q["q3"] - q["q1"])

    anomalies = (
        clean.filter(
            (pl.col("power_w") > power_upper)
            | (pl.col("light_intensity_lux") > 120000)
            | ((pl.col("weather") == "indoor-lamp") & (pl.col("power_w") > 5))
        )
        .sort(["power_w", "light_intensity_lux"], descending=[True, True])
        .head(10)
        .select(["measurement_id", "panel_id", "room", "weather", "angle_deg", "light_intensity_lux", "voltage_v", "current_a", "power_w"])
        .to_dicts()
    )

    corr = clean.select(pl.corr("light_intensity_lux", "power_w")).item()
    share_within_10 = clean.select((pl.col("power_diff_pct") <= 10).mean()).item()
    median_diff = clean.select(pl.col("power_diff_pct").median()).item()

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
            "negative_distance": raw_distance.filter(pl.col("x") < 0).height,
            "invalid_angle": raw.filter((pl.col("angle_deg").cast(pl.Float64, strict=False) < 0) | (pl.col("angle_deg").cast(pl.Float64, strict=False) > 90)).height,
            "negative_lux": raw.filter(pl.col("light_intensity_lux").cast(pl.Float64, strict=False) < 0).height,
            "negative_power": raw.filter(pl.col("power_w").cast(pl.Float64, strict=False) < 0).height,
            "implausible_temperature": raw_temp.filter((pl.col("x") < -10) | (pl.col("x") > 60)).height,
            "implausible_voltage": raw_voltage.filter((pl.col("x") <= 0) | (pl.col("x") > 10)).height,
            "implausible_current": raw_current.filter((pl.col("x") <= 0) | (pl.col("x") > 2)).height,
            "exact_duplicates": raw.height - raw.unique(maintain_order=True).height,
            "duplicate_measurement_ids": raw.height - raw.unique(subset=["measurement_id"], maintain_order=True).height,
        },
        "power_vs_calc": {
            "correlation_light_power": round(float(corr), 4),
            "share_within_10_percent": round(float(share_within_10), 4),
            "median_relative_difference_percent": round(float(median_diff), 4),
        },
        "angle_summary": angle_summary,
        "weather_summary": weather_summary,
        "panel_summary": panel_summary,
        "best_realistic_conditions": top_realistic,
        "anomalies": anomalies,
    }
    return summary


def main() -> None:
    raw = pl.read_csv(DATASET_PATH, infer_schema=False, null_values=["", "nan", "None"])
    print("=== HEAD (raw) ===")
    print(raw.head())
    print("\n=== SHAPE (raw) ===")
    print(raw.shape)
    print("\n=== SCHEMA (raw) ===")
    print(raw.schema)

    clean = clean_data(raw)
    summary = summarize(raw, clean)

    print("\n=== CLEANED DATASET PREVIEW ===")
    print(clean.head())
    print("\n=== SUMMARY ===")
    print(json.dumps(summary, indent=2, ensure_ascii=False, default=str))


if __name__ == "__main__":
    main()
