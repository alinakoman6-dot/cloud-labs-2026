#!/usr/bin/env python3
"""Поминутна таблиця всіх метрик дашборда CloudWatch за проміжок часу (Markdown).

Метрики й виміри беруться з самого дашборда (як у metric_images.py), тож
таблиця відповідає графікам один до одного.

    python3 scripts/metrics_table.py --dashboard kindergarten-dashboard \
        --start 2026-12-09T16:20:00Z --end 2026-12-09T16:40:00Z > loadtest/results/metrics-run2.md
"""
import argparse
import datetime as dt
import json

import boto3


def expand(metrics):
    """Розгортає скорочення дашборда: "." = значення з попереднього рядка, "..." = решта вимірів."""
    prev, out = None, []
    for row in metrics:
        opts = row[-1] if isinstance(row[-1], dict) else {}
        parts = row[:-1] if opts else row
        if parts and parts[0] == "...":
            parts = prev[: len(prev)]  # той самий namespace/метрика/виміри
        else:
            parts = [prev[i] if p == "." and prev else p for i, p in enumerate(parts)]
        prev = parts
        out.append((parts, opts))
    return out


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--dashboard", required=True)
    p.add_argument("--start", required=True)
    p.add_argument("--end", required=True)
    p.add_argument("--region", default="eu-central-1")
    p.add_argument("--tz-offset", type=int, default=0, help="зсув годин для колонки часу (0 = UTC)")
    args = p.parse_args()

    cw = boto3.client("cloudwatch", region_name=args.region)
    body = json.loads(cw.get_dashboard(DashboardName=args.dashboard)["DashboardBody"])
    queries, labels = [], []
    for widget in body["widgets"]:
        if widget["type"] != "metric":
            continue
        props = widget["properties"]
        for parts, opts in expand(props["metrics"]):
            ns, name, dims = parts[0], parts[1], parts[2:]
            stat = opts.get("stat", props.get("stat", "Average"))
            qid = f"m{len(queries)}"
            queries.append({
                "Id": qid,
                "MetricStat": {
                    "Metric": {"Namespace": ns, "MetricName": name,
                               "Dimensions": [{"Name": dims[i], "Value": dims[i + 1]} for i in range(0, len(dims), 2)]},
                    "Period": 60, "Stat": stat},
            })
            short = name.replace("Utilization", "").replace("ApproximateNumberOf", "")
            svc = dict(zip(dims[::2], dims[1::2])).get("ServiceName", "")
            labels.append(f"{ns.split('/')[-1]} {short}{' ' + svc.split('-')[-1] if svc else ''} ({stat})")

    start = dt.datetime.fromisoformat(args.start.replace("Z", "+00:00"))
    end = dt.datetime.fromisoformat(args.end.replace("Z", "+00:00"))
    values = {}
    token = None
    while True:
        kw = {"MetricDataQueries": queries, "StartTime": start, "EndTime": end, "ScanBy": "TimestampAscending"}
        if token:
            kw["NextToken"] = token
        resp = cw.get_metric_data(**kw)
        for r in resp["MetricDataResults"]:
            for ts, v in zip(r["Timestamps"], r["Values"]):
                values.setdefault(ts, {})[r["Id"]] = v
        token = resp.get("NextToken")
        if not token:
            break

    tz = dt.timedelta(hours=args.tz_offset)
    print("| хв | " + " | ".join(labels) + " |")
    print("|---" * (len(labels) + 1) + "|")
    for ts in sorted(values):
        row = values[ts]
        cells = []
        for q in queries:
            v = row.get(q["Id"])
            cells.append("—" if v is None else (f"{v:.0f}" if abs(v) >= 100 else f"{v:.3g}"))
        print(f"| {(ts + tz).strftime('%H:%M')} | " + " | ".join(cells) + " |")


if __name__ == "__main__":
    main()
