#!/usr/bin/env python3
"""Експорт графіків дашборда CloudWatch у PNG (знімки для docs/).

Використовує CloudWatch GetMetricWidgetImage: для кожного графіка дашборда
будується зображення за заданий проміжок часу з вертикальними позначками подій.

    python3 scripts/metric_images.py --dashboard kindergarten-dashboard \
        --start 2026-12-09T13:00:00Z --end 2026-12-09T13:30:00Z \
        --mark "початок навантаження=2026-12-09T13:02:00Z" \
        --mark "перетин порогу=2026-12-09T13:05:00Z" \
        --out docs/img/lab2/run1
"""
import argparse
import json
import pathlib

import boto3

NAMES = ["tasks", "cpu", "requests", "latency-p95", "5xx", "rds", "health-memory", "queue"]


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--dashboard", required=True)
    p.add_argument("--start", required=True)
    p.add_argument("--end", required=True)
    p.add_argument("--mark", action="append", default=[], help="label=ISO8601 time")
    p.add_argument("--out", required=True)
    p.add_argument("--region", default="eu-central-1")
    p.add_argument("--only", default="", help="коми розділені номери графіків (з 1)")
    args = p.parse_args()

    cw = boto3.client("cloudwatch", region_name=args.region)
    body = json.loads(cw.get_dashboard(DashboardName=args.dashboard)["DashboardBody"])
    out = pathlib.Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    marks = []
    for m in args.mark:
        label, _, ts = m.rpartition("=")
        marks.append({"label": label, "value": ts})

    only = {int(x) for x in args.only.split(",") if x}
    n = 0
    for widget in body["widgets"]:
        if widget["type"] != "metric":
            continue
        n += 1
        if only and n not in only:
            continue
        props = dict(widget["properties"])
        props.pop("region", None)
        props.update({"start": args.start, "end": args.end, "width": 1000, "height": 400,
                      "timezone": "+0200"})
        if marks:
            ann = dict(props.get("annotations", {}))
            ann["vertical"] = marks
            props["annotations"] = ann
        png = cw.get_metric_widget_image(MetricWidget=json.dumps(props), OutputFormat="png")["MetricWidgetImage"]
        slug = NAMES[n - 1] if n <= len(NAMES) else f"widget-{n}"
        path = out / f"{n:02d}-{slug}.png"
        path.write_bytes(png)
        print(path)


if __name__ == "__main__":
    main()
