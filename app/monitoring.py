import os
from datetime import datetime, timezone
from pathlib import Path

import httpx
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent.parent / ".env")

CPU_QUERY = """
100 * (
  1 -
  sum by (instance) (
    rate(node_cpu_seconds_total{job="node-exporter",mode="idle"}[5m])
  )
  /
  sum by (instance) (
    rate(node_cpu_seconds_total{job="node-exporter",mode!~"guest|guest_nice"}[5m])
  )
)
"""

MEMORY_QUERY = """
100 * (
  1 -
  node_memory_MemAvailable_bytes{job="node-exporter"}
  /
  node_memory_MemTotal_bytes{job="node-exporter"}
)
"""


def query(session, base_url, expression, timestamp):
    params = {"query": expression}
    if timestamp is not None:
        params["time"] = timestamp
    response = session.get(
        f"{base_url}/api/v1/query",
        params=params,
    )
    response.raise_for_status()
    payload = response.json()

    if payload.get("status") != "success":
        raise ValueError("Prometheus 查询失败")

    return payload["data"]["result"]


def collect_node_metrics():
    base_url = os.getenv("PROMETHEUS_URL", "").rstrip("/")
    if not base_url:
        raise ValueError("尚未配置 PROMETHEUS_URL")

    records = {}

    with httpx.Client(timeout=15, trust_env=False) as session:
        # Use the Prometheus evaluation clock for both metric queries.
        clock = query(session, base_url, "time()", None)
        timestamp = datetime.fromtimestamp(float(clock[1]), timezone.utc)
        for field, expression in (
            ("cpu_percent", CPU_QUERY),
            ("memory_percent", MEMORY_QUERY),
        ):
            results = query(
                session, base_url, expression, timestamp.timestamp()
            )

            for result in results:
                instance = result["metric"]["instance"]

                if instance not in records:
                    records[instance] = {
                        "instance": instance,
                        "cpu_percent": None,
                        "memory_percent": None,
                    }

                value = float(result["value"][1])

                # 非有限值作为缺失数据返回，避免生成无效 JSON。
                if value != value or value in (float("inf"), float("-inf")):
                    continue

                records[instance][field] = round(value, 2)

    return {
        "cluster": "lab",
        "queried_at": timestamp.isoformat(),
        "cpu_window": "5m",
        "nodes": sorted(records.values(), key=lambda item: item["instance"]),
    }
