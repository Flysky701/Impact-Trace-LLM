# 在服务器部署 ImpactTrace

使用 Docker 和 Compose 从项目根目录部署。服务器保存独立的 Git 工作副本、SQLite 数据库、报告和账号，团队在浏览器中访问同源工作台。

## 公开地址与启动

**跨机访问必须在部署目录的 `.env` 中设置 `IMPACT_PUBLIC_URL`**。用浏览器实际访问的协议、域名或 IP 和非默认端口替换下面的示例，不带路径。Compose 缺省使用 localhost，其他主机名会因 Host 校验返回 **400**。

```dotenv
IMPACT_PUBLIC_URL=http://review.intra.example:8765
IMPACT_PORT=8765
IMPACT_BIND_ADDRESS=0.0.0.0
```

```sh
docker compose up -d --build
docker compose ps
```

直接访问时公开端口与 `IMPACT_PORT` 对应。HTTPS 反向代理应保留原始 Host（含非默认端口），公开地址填写浏览器所见 HTTPS 地址，系统自动启用 Secure Cookie。代理与容器在同一台机器时可设 `IMPACT_BIND_ADDRESS=127.0.0.1`。健康检查用公开地址中的 Host 访问容器内 `/api/health`。

[Dockerfile](../Dockerfile) 用 Node 22 运行 `npm ci` 和 `npm run build`，把 `dist` 送入 Python 3.13 运行镜像。Python 仅安装 [requirements-runtime.txt](../backend/requirements-runtime.txt) 和 [requirements-analysis.txt](../backend/requirements-analysis.txt)，剔除 pytest 等测试依赖。应用以 `10001:10001` 运行。

[compose.yaml](../compose.yaml) 固定 `IMPACT_MODE=server`、`IMPACT_REPOSITORY_ROOTS=/repositories`、`IMPACT_DATABASE_URL=sqlite:////var/lib/impacttrace/impacttrace.db`。它透传 `IMPACT_OPENAI_PROXY`，仅供 `api.openai.com` 使用。容器入口在值为空时先 unset，配置代理时用容器可访问的地址。根目录 `.env` 中其他设置不会自动全部传入容器，直接启动的变量表见[本机开发](local-development.md)。

### 内网离线部署

在同架构且能下载依赖的构建机运行下列命令。

```sh
docker compose build workbench
docker image save -o impacttrace-workbench.tar impacttrace-workbench:local
```

将镜像与 Compose 配置放到内网部署目录，单独设置公开地址后启动。

```sh
docker image load -i impacttrace-workbench.tar
docker compose up -d --no-build --pull never
```

## 首次创建账号和接入仓库

server 不自动创建演示账号。在服务器终端按提示设置独立密码，示例账号可替换。

```sh
docker compose exec workbench python -m app.bootstrap --create-user ops --role admin
docker compose exec workbench python -m app.bootstrap --create-user alice --role developer
docker compose exec workbench python -m app.bootstrap --create-user bob --role reviewer
docker compose exec workbench git clone https://git.intra.example/team/orders.git /repositories/orders
```

1. 替换示例 Git 地址。每个项目使用独立克隆，不能共用工作副本或 Git 元数据。私有仓库使用部署环境认可的 Git 凭据，远端读取需要支持非交互访问。
2. 管理员从「接入仓库」指定 `/repositories/orders`、所有者和审核者，在「成员与权限」管理账号与项目成员。服务器只有管理员可接入仓库和配置「AI 模型」。未配置模型仍可浏览、分析与审核。
3. 开发者在「合并请求」新建站内 PR，有 origin 时可同步远端分支，选择目标和来源。审核者查看固定版本并追加审阅。平台不替代外部代码托管平台的合并流程。
4. 需要使用宿主机仓库时，将专用目录挂载至 `/repositories` 并确认服务用户有必要的 Git 读写权限。工作区共享暂存区，应用按仓库路径在进程内串行写入。下方卷恢复示例假定使用默认命名卷，绑定目录另行备份。

## SQLite 持久卷备份与恢复

`database` 卷对应 `/var/lib/impacttrace`，包含 SQLite、账号、系统设置、可能保存的 API Key 和审核证据。`repositories` 卷对应 `/repositories`，保存提交对象与工作区。普通更新保持 Compose 项目名并运行 `docker compose up -d --build`，不要用 `down -v` 清空卷。

**备份**。在 Linux 主机的部署目录执行。先安排短暂停写，备份整个数据库目录及同一时点的仓库，确保旧报告的提交仍能回源。将归档保存在源码目录外，限制读取权限。下列命令使用当前镜像中的 tar。

```sh
umask 077
backup=$(mktemp -d "$HOME/impacttrace-backup.XXXXXXXX")
echo "$backup"
docker compose stop workbench
docker compose run --rm --no-deps -T workbench tar -C /var/lib/impacttrace -cf - . > "$backup/database.tar"
docker compose run --rm --no-deps -T workbench tar -C /repositories -cf - . > "$backup/repositories.tar"
docker compose start workbench
tar -tf "$backup/database.tar"
tar -tf "$backup/repositories.tar" > /dev/null
```

确认两个归档命令均成功且数据库归档含 `impacttrace.db`。保留对应镜像版本、部署配置和备份时间。备份文件与 `.env` 分开保管，均不得随源码分发。

**恢复**。使用同一版镜像和新的 Compose 项目名创建独立空卷，避免覆盖原卷。以同一终端的 `$backup` 为例，跨终端需先将其指向实际备份目录。恢复实例先仅绑定服务器回环地址的空闲端口。

```sh
(
  set -e
  export COMPOSE_PROJECT_NAME="impacttrace-restore-$(date +%s)"
  echo "$COMPOSE_PROJECT_NAME"
  export IMPACT_BIND_ADDRESS=127.0.0.1 IMPACT_PORT=18766
  export IMPACT_PUBLIC_URL=http://127.0.0.1:18766
  docker compose run --rm --no-deps -T workbench tar -C /var/lib/impacttrace -xf - < "$backup/database.tar"
  docker compose run --rm --no-deps -T workbench tar -C /repositories -xf - < "$backup/repositories.tar"
  docker compose run --rm --no-deps -T workbench python -c 'import sqlite3,sys; db=sqlite3.connect("file:/var/lib/impacttrace/impacttrace.db?mode=ro",uri=True); sys.exit(db.execute("PRAGMA quick_check").fetchall()!=[("ok",)])'
  docker compose up -d --no-build --pull never
  docker compose ps
)
```

记下输出的项目名，使用 `docker compose -p 项目名 ps` 复查健康状态。通过本机访问或隧道核对账号、项目、历史报告、审核与固定 SHA 源码。切换服务时先停止原实例，在恢复项目使用原公开地址与端口重新启动。保留旧项目和卷，若核对失败可停止恢复实例并重新启动原实例。
