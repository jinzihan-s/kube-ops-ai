# KubeOps AI

面向 Kubernetes 运维场景的 AI 辅助平台，提供集群状态查询、
异常信息汇总和 AI 巡检，并接入 Jenkins 发布流程与
Prometheus、Grafana 监控体系。

当前版本：v0.2.0

## 项目定位

通过 Kubernetes API 和监控系统收集运维信息，
由 AI 辅助分析集群状态、解释异常并提供排查建议。

当前 AI 巡检以只读分析为主，不会自动执行变更操作。
AI 结论需要结合证据和实际环境核实。

## 当前功能

- 集群总览：展示节点和工作负载状态。
- 节点状态：查看节点 IP、就绪状态和可调度状态。
- 工作负载：查看 Pod 状态、重启次数和异常原因。
- 事件查询：汇总 Kubernetes Warning 事件。
- AI 巡检：结合节点、Pod 和事件信息生成分析报告。
- 巡检交互：支持输入关注重点、查看证据和导出报告。
- 节点指标接口：从 Prometheus 查询节点 CPU、内存使用率。
- 监控入口：从助手侧栏跳转到 Grafana 看板。
- Jenkins 发布：支持参数化构建、已有镜像部署和版本回滚。
- 镜像版本：新构建使用递增数字标签。

## v0.2.0 更新

- 优化前端布局和 AI 巡检界面。
- 优化 AI 提示词，区分观测事实与推测原因，并关联采集证据。
- 接入 Prometheus 和 Grafana。
- 新增侧栏“集群监控”入口。
- 使用 Nginx 提供统一访问入口。
- 修复 Grafana 子路径下指标抓取失败和健康探针异常，
  解决由此引发的间歇性 502。
- 完善 Jenkins 参数化发布与回滚流程。

## 技术栈

- 后端：Python、FastAPI、Kubernetes Python Client、HTTPX
- 前端：Jinja2、HTML、CSS、JavaScript
- AI：兼容项目当前调用协议的模型接口
- 容器与发布：Docker、Jenkins
- 监控：Prometheus、Grafana、kube-prometheus-stack
- 入口代理：Nginx

## 架构

浏览器
  |
  +-- Nginx / ----------> KubeOps AI
  |                         |
  |                         +-- Kubernetes API
  |                         +-- Prometheus API
  |                         +-- 模型 API
  |
  +-- Nginx /grafana/ --> Grafana --> Prometheus

Jenkins --> 拉取代码 --> 构建镜像 --> 发布验证
                                  |
                                  +--> 使用已有镜像回滚

说明：当前 Grafana 通过导航链接跳转访问，
并非在助手中重新实现 Grafana 图表。
当前 AI 巡检主要使用 Kubernetes 状态与事件，
Prometheus 指标尚未全面纳入 AI 分析上下文。

## 目录说明

```text
app/
  main.py                 Web 服务与 Kubernetes 查询接口
  ai.py                   AI 接口调用和提示词
  monitoring.py           Prometheus 指标查询
  templates/index.html    前端页面
deploy/
  monitoring/values.yaml  监控组件 Helm 配置
  nginx/kube-ops.conf      Nginx 入口配置
scripts/                  镜像构建与发布脚本
Jenkinsfile               Jenkins 流水线
Dockerfile                应用镜像构建文件
requirements.txt          Python 依赖
```

## 本地启动

需要已可访问的 Kubernetes 集群、有效的 kubeconfig、
模型接口，以及已部署的 Prometheus。

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

在项目根目录创建 `.env`：

```dotenv
MODEL_URL=https://your-provider.example/chat/completions
MODEL_NAME=your-model
MODEL_API_KEY=replace-with-your-key
PROMETHEUS_URL=http://your-prometheus-host:30900
```

按 `app/main.py` 中实际读取的路径，
将 kubeconfig 放置到 `config/lab-kubeconfig.yaml`。
建议使用具备所需只读权限的 ServiceAccount。

```bash
uvicorn app.main:app --host 0.0.0.0 --port 8082
```

开发页面：http://服务器地址:8082  
接口文档：http://服务器地址:8082/docs

`.env`、真实 kubeconfig、Token 和私钥不得提交到仓库。

## 监控部署

本项目实验环境使用 kube-prometheus-stack Chart 94.2.1。

```bash
helm repo add prometheus-community \
  https://prometheus-community.github.io/helm-charts

helm repo update

helm upgrade --install monitoring \
  prometheus-community/kube-prometheus-stack \
  --namespace monitoring --create-namespace \
  --version 94.2.1 \
  -f deploy/monitoring/values.yaml
```

执行前需要调整 `values.yaml` 中的访问地址、
存储类、资源配置和 NodePort，以适配自己的环境。

Grafana 使用 `/grafana/` 子路径，因此以下配置需要对应：

- Grafana root_url：外部访问地址加 `/grafana/`
- 指标抓取路径：`/grafana/metrics`
- 就绪与存活探针：`/grafana/api/health`

## Nginx 入口

参考 `deploy/nginx/kube-ops.conf`。

使用前修改：

- server_name
- 助手上游地址
- Grafana 上游地址

仓库中的配置以助手正式容器端口 8080 为上游；
开发服务使用 8082，测试时需要相应调整。

当前实验环境统一入口为 8083。

## Jenkins 发布与回滚

当前参数：

| 参数 | 说明 |
| --- | --- |
| ACTION=DEPLOY | 发布新构建或已有镜像 |
| ACTION=ROLLBACK | 使用已有镜像回滚 |
| IMAGE_TAG=BUILD_NEW | 构建新镜像，仅用于 DEPLOY |
| IMAGE_TAG=已有标签 | 部署所选镜像 |

参数由 Jenkins 任务配置管理。
镜像标签选项刷新需要配套的 Groovy 配置，
并在构建节点上具备相应的 Docker 访问权限。

新镜像使用递增数字标签，例如 `1`、`2`、`3`。
Git 标签 `v0.2.0` 标识代码版本，
与 Docker 镜像数字标签分别管理。

发布脚本包含候选容器验证及失败恢复逻辑。
当前镜像保存在构建服务器本地，尚未接入远程镜像仓库。

## 验证方法

- `/healthz` 返回正常。
- `/api/version` 返回部署版本。
- 节点、Pod、事件接口可访问。
- AI 巡检可以生成报告。
- `/api/clusters/lab/monitoring/nodes` 返回节点指标。
- Prometheus Targets 中预期目标为 UP。
- 通过统一入口可以登录 Grafana 并查看看板。
- Jenkins 可完成发布及已有镜像回滚。

## 当前限制与后续计划

- 当前界面主要面向单个实验集群。
- 尚未完成平台统一身份认证与用户权限管理。
- 尚未实现钉钉、企业微信告警通知。
- 尚未实现灰度发布或金丝雀发布。
- 后续计划将监控指标纳入 AI 巡检证据。
