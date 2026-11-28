# Kube Ops AI

基于 FastAPI、Kubernetes Python SDK 和大模型的 Kubernetes 运维助手。

## 已实现

- 专用 RBAC 账户连接单个 Kubernetes 集群
- 节点、Pod 状态和 Warning Events 查询
- 网页一键发起 AI 巡检
- 展示原始证据并检查报告引用编号
- Pending 故障演练

## 本地启动

- 需要 Python 3.10 或更新版本，以及可访问的 Kubernetes 集群。
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env
mkdir -p config
- 在 .env 中配置模型密钥，将专用只读账户的 kubeconfig 保存为config/lab-kubeconfig.yaml。
uvicorn app.main:app --host 0.0.0.0 --port 8000
- 打开服务器的 8000 端口访问网页，`/docs` 提供接口调试。
- 当前限制
- 目前仅接入 lab 集群
- 短期 Kubernetes Token 需要更新
- 尚未配置登录认证、报告持久化和请求限流
- 模型分析需要人工结合原始证据核验
- 适用于实验环境验证后续计划
- 多集群管理与巡检历史
- Prometheus 和告警 Webhook
- 钉钉、企业微信通知
- Jenkins 自动化构建、部署与回滚
- 节点维护流程及操作记录
