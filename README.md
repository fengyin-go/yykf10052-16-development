# 签名网关

接收签名请求并按证书类型分配签名通道，核验签名结果、记录操作审计和证书轮换。

界面使用 Vue 3 + Vite + TypeScript，服务使用 FastAPI（Python）。
两边各自独立启动，前端 dev server 已关掉自动打开页面，启动后按终端打印的地址手工打开。

## 目录结构

```text
.
├── frontend/                 Vue 3 + Vite + TypeScript 前端
│   ├── src/views/WorkbenchView.vue|tsx  全部模块共享工作台
│   ├── src/data/modules.ts              18个业务模块配置
│   ├── src/api/              统一请求封装
│   └── vite.config.ts        dev server 配置（open: false）
├── backend/                  FastAPI（Python） 后端
│   ├── app/routers/resource.py  通用查询/导出/登记/动作接口
│   ├── app/services/<key>.py    每个模块独立领域逻辑
│   ├── app/services/base.py     共享服务骨架
│   └── app/store.py          内存数据仓库与示例数据
├── .gitignore
└── docker-compose.yml
```

## 启动

### 后端

```bash
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
./run.sh
```

健康检查：`curl http://127.0.0.1:8000/api/health`

### 前端

```bash
cd frontend
npm ci
npm run dev
```

前端默认监听 `http://127.0.0.1:5173/`，dev server 不会自动打开浏览器，
需要自己访问。`/api` 由 vite 代理到后端 `http://127.0.0.1:8000`。

## 业务模块

| 模块 | 目录 | 业务对象 | 主要字段 |
| --- | --- | --- | --- |
| 证书管理 | `certificate` | 证书 | 证书编号、证书类型、颁发机构 |
| 签名通道 | `channel` | 通道 | 通道编号、通道类型、当前负载 |
| 签名请求 | `request` | 签名请求 | 请求编号、请求摘要、请求时间 |
| 签名结果 | `result` | 签名结果 | 结果编号、签名值、签名时间 |
| 轮换策略 | `rotate` | 轮换 | 轮换编号、旧证书号、新证书号 |
| 审计记录 | `audit` | 审计 | 审计编号、操作时间、操作类型 |
| 证书吊销 | `revoke` | 吊销 | 吊销编号、证书编号、吊销原因 |
| 签名策略 | `policy` | 策略 | 策略名称、算法类型、密钥长度 |
| 频率限制 | `throttle` | 频率 | 限制编号、请求上限、时间窗口 |
| 时间戳服务 | `timestamp` | 时间戳 | 时间戳编号、签章时间、时间戳令牌 |
| 批量签名 | `batch_sign` | 批量签名 | 批次编号、待签数量、完成数量 |
| 证书链 | `chain` | 证书链 | 链编号、根证书号、中间证书 |
| 在线验证 | `ocsp` | 在线验证 | 验证编号、证书编号、验证时间 |
| 加密机状态 | `hsm` | 加密机 | 设备编号、运行状态、密钥槽数 |
| 密钥备份 | `backup` | 密钥备份 | 备份编号、备份日期、备份方式 |
| 租户隔离 | `tenant` | 租户 | 租户编号、租户名称、签章额度 |
| 异常告警 | `alert` | 告警 | 告警编号、告警类型、告警时间 |
| 批量签章 | `batch` | 批量签章 | 批次编号、任务数量、完成条数 |
| 链上存证 | `notarize` | 存证 | 存证编号、交易哈希、存证时间 |
| 额度管理 | `limit` | 额度 | 额度编号、日剩余量、月剩余量 |
| 交接包办理 | `handoff` | 交接包 | 交接包号、内容指纹、回执号、待补件数 |
| 末端入册台账 | `chain_registry` | 入册末端 | 入册编号、三段证书号、采纳版本、来源交接包号 |

## 证书链交接包导入与入册

`handoff` 与 `chain_registry` 不走通用登记/动作接口，统一由专用接口办理（见
`app/routers/handoff.py`、`app/services/handoff.py`）：

| 接口 | 用途 |
| --- | --- |
| `POST /api/handoff/import` | 成组接收根/中间/末端三段链；同包号（内容指纹一致）重复导入只记一次接收依据，换文件名重传仍是同一个包 |
| `POST /api/handoff/supplement` | 机构补报新包且获批后，把其中证书纳入原受理包的受理边界（如 P9 的 C2 纳入 P8） |
| `POST /api/handoff/chains/confirm` | 末端入册确认；须带同一采纳版本的完整三段链，缺件时不能确认成功 |
| `POST /api/handoff/chains/downstream` | 下游证书确认；能否办理取决于本次实际受理边界内链是否齐备 |
| `POST /api/handoff/chains/interrupt` | 办结回包中断，挂起末端并保留原交接包号 |
| `POST /api/handoff/chains/resume` | 按原交接包号恢复，核对能否独立接办及各段证书实际来自哪份获批材料 |
| `GET  /api/handoff/supplements` | 补件清单，与入册台账实时同步 |
| `GET  /api/handoff/chains/{chain_key}/trace` | 来源追溯：已入册末端的来源包、三段证书号、采纳版本全程可查 |

办理口径：

- 一个交接包可含多条链；链齐备的末端单独准予入册，缺件链进入补件清单，互不阻塞。
- 已入册末端重投不改变入册编号与状态；`待实际完结后再送原补件包`按幂等处理。
- 导入与补件在同一 SQLite 事务内写交接包回执和入册台账，失败整体回滚。

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 各模块的校验和状态流转位于对应的服务文件中。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。
