import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.templating import Jinja2Templates
from kubernetes import client, config
from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)
BASE_DIR = Path(__file__).resolve().parent
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))


@asynccontextmanager
async def lifespan(app: FastAPI):
    api_client = config.new_client_from_config(
        config_file=str(BASE_DIR.parent / "config" / "lab-kubeconfig.yaml")
    )
    app.state.core_api = client.CoreV1Api(api_client)
    yield
    api_client.close()


app = FastAPI(title="Kubernetes 运维平台", lifespan=lifespan)


def collect_nodes(api):
    result = []
    for node in api.list_node(_request_timeout=(5, 15)).items:
        conditions = node.status.conditions or []
        ready = next(
            (item.status for item in conditions if item.type == "Ready"),
            "Unknown",
        )
        internal_ip = next(
            (
                item.address
                for item in node.status.addresses or []
                if item.type == "InternalIP"
            ),
            "",
        )
        result.append({
            "name": node.metadata.name,
            "ip": internal_ip,
            "ready": ready,
            "schedulable": not bool(node.spec.unschedulable),
            "version": node.status.node_info.kubelet_version,
        })
    return sorted(result, key=lambda node: node["name"])


def get_nodes(request):
    try:
        return collect_nodes(request.app.state.core_api)
    except Exception:
        logger.exception("Failed to query cluster lab")
        raise HTTPException(
            status_code=502,
            detail="集群查询失败，请查看后端日志，检查网络、权限或 Token 是否过期。",
        )


@app.get("/")
def home(request: Request):
    try:
        initial_nodes = get_nodes(request)
    except HTTPException:
        initial_nodes = []
    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context={"nodes": initial_nodes, "cluster": "lab"},
    )


@app.get("/api/clusters/lab/nodes")
def nodes_api(request: Request):
    return {"cluster": "lab", "nodes": get_nodes(request)}


def summarize_pod(pod):
    statuses = (
        (pod.status.init_container_statuses or [])
        + (pod.status.container_statuses or [])
    )
    reasons = []

    for container in statuses:
        state = container.state
        if state and state.waiting:
            reasons.append(state.waiting.reason or "Waiting")
        if state and state.terminated and state.terminated.exit_code != 0:
            reasons.append(state.terminated.reason or "Terminated")

    conditions = pod.status.conditions or []
    ready = any(
        condition.type == "Ready" and condition.status == "True"
        for condition in conditions
    )
    phase = pod.status.phase or "Unknown"
    completed = phase == "Succeeded"

    return {
        "uid": pod.metadata.uid,    
        "namespace": pod.metadata.namespace,
        "name": pod.metadata.name,
        "node": pod.spec.node_name,
        "phase": phase,
        "ready": ready,
        "restarts": sum(item.restart_count or 0 for item in statuses),
        "reasons": sorted(set(reasons)),
        "abnormal": not completed and (
            phase != "Running" or not ready or bool(reasons)
        ),
        "deleting": pod.metadata.deletion_timestamp is not None,
    }


@app.get("/api/clusters/lab/pods")
def pods_api(request: Request):
    try:
        response = request.app.state.core_api.list_pod_for_all_namespaces(
            _request_timeout=(5, 15)
        )
        pods = [summarize_pod(pod) for pod in response.items]
        return {
            "cluster": "lab",
            "total": len(pods),
            "abnormal": [
                pod for pod in pods
                if pod["abnormal"] and not pod["deleting"]
            ],
            "pods": pods,
        }
    except Exception:
        logger.exception("Failed to query pods in lab")
        raise HTTPException(status_code=502, detail="Pod 查询失败，请检查后端日志。")


@app.get("/api/clusters/lab/events")
def events_api(request: Request):
    try:
        response = request.app.state.core_api.list_event_for_all_namespaces(
            field_selector="type=Warning",
            _request_timeout=(5, 15),
        )
        events = []
        for event in response.items:
            last_seen = (
                event.last_timestamp
                or (
                    event.series.last_observed_time
                    if event.series else None
                )
                or event.event_time
                or event.metadata.creation_timestamp
            )
            events.append({
                "namespace": event.metadata.namespace,
                "object": event.involved_object.name,
                "object_uid": event.involved_object.uid,
                "reason": event.reason,
                "message": event.message,
                "count": event.count,
                "last_seen": last_seen.isoformat() if last_seen else "",
            })

        events.sort(key=lambda event: event["last_seen"], reverse=True)
        return {"cluster": "lab", "events": events[:50]}
    except Exception:
        logger.exception("Failed to query events in lab")
        raise HTTPException(status_code=502, detail="事件查询失败，请检查后端日志。")


class InspectionRequest(BaseModel):
    focus: str = Field(default="", max_length=1500)


@app.post("/api/clusters/lab/inspect")
def inspect_cluster(request: Request, inspection: InspectionRequest | None = None):
    import re
    from datetime import datetime, timezone

    import httpx
    from app.ai import analyze

    started_at = datetime.now(timezone.utc).isoformat()
    nodes = get_nodes(request)
    pod_result = pods_api(request)
    event_result = events_api(request)

    evidence = [
        {"id": "E1", "source": "nodes", "data": nodes},
        {
            "id": "E2",
            "source": "pods",
            "data": pod_result["pods"],
        },
        {
            "id": "E3",
            "source": "warning_events",
            "data": event_result["events"],
        },
    ]

    snapshot = {
        "focus": inspection.focus.strip() if inspection else "",
        "cluster": "lab",
        "collection_started_at": started_at,
        "collection_finished_at": datetime.now(timezone.utc).isoformat(),
        "evidence": evidence,
    }

    try:
        report = analyze(snapshot)
    except httpx.HTTPStatusError as error:
        logger.warning("Model API returned HTTP %s", error.response.status_code)
        raise HTTPException(
            status_code=502,
            detail=f"模型接口返回 HTTP {error.response.status_code}，请检查配置。",
        )
    except httpx.RequestError:
        logger.warning("Model API connection failed")
        raise HTTPException(
            status_code=502,
            detail="模型连接失败，请检查服务器网络、代理和模型地址。",
        )
    except (ValueError, KeyError, IndexError, TypeError):
        raise HTTPException(
            status_code=502,
            detail="模型配置或返回格式异常，请检查模型地址、名称和接口格式。",
        )

    valid_ids = {item["id"] for item in evidence}
    cited_ids = set(re.findall(r"\[(E\d+)\]", report))

    return {
        **snapshot,
        "report": report,
        "citation_check": {
            "unknown_ids": sorted(cited_ids - valid_ids),
            "has_citations": bool(cited_ids),
        },
    }
@app.get("/healthz")
def healthz():
    return {"status": "ok"}


@app.get("/api/version")
def version():
    import os

    return {"version": os.getenv("APP_VERSION", "development")}


@app.get("/api/clusters/lab/monitoring/nodes")
def node_monitoring():
    import httpx
    from app.monitoring import collect_node_metrics

    try:
        return collect_node_metrics()
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        logger.exception("Failed to query Prometheus node metrics")
        raise HTTPException(
            status_code=502,
            detail="监控查询失败，请检查 Prometheus 地址和后端日志。",
        )
