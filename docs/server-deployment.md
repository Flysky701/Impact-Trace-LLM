# 在公司服务器上部署 ImpactTrace

团队成员用浏览器访问工作台。Git 仓库、账号、审阅数据和静态分析都在服务器上。运行环境需要 Docker 和 Compose，首次从源码构建还需要能访问镜像与依赖源。

## 启动工作台

在项目根目录的 `.env` 里设置团队访问地址。示例域名请替换为服务器的内网域名或 IP。

```dotenv
IMPACT_PUBLIC_URL=http://review.intra.example:8765
```

```sh
docker compose up -d --build
docker compose ps
```

成员从浏览器打开 `IMPACT_PUBLIC_URL`。默认发布服务器的 8765 端口。若改为其他端口，同时设置 `IMPACT_PORT` 和访问地址里的端口。已有 HTTPS 反向代理时，将访问地址写为团队打开的 HTTPS 地址；让代理保留原始 Host（含非默认端口），转发至工作台。代理和工作台位于同一主机时，可设置 `IMPACT_BIND_ADDRESS=127.0.0.1`。

### 内网服务器无法下载依赖时

在与目标服务器 CPU 架构相同、能访问依赖源的 Linux 容器构建环境中生成镜像并导出。

```sh
docker compose build workbench
docker image save -o impacttrace-workbench.tar impacttrace-workbench:local
```

将镜像文件和本项目的 Compose 配置带入内网，设置同样的访问地址，然后在部署目录运行：

```sh
docker image load -i impacttrace-workbench.tar
docker compose up -d --no-build --pull never
```

后续账号创建和仓库分配步骤相同。未配置模型时仍可使用 Git 差异、静态架构分析和审阅功能。

## 首次创建账号

部署者在服务器上为实际团队成员执行以下命令，按提示输入密码。账号名称可以替换。

```sh
docker compose exec workbench python -m app.bootstrap --create-user ops --role admin
docker compose exec workbench python -m app.bootstrap --create-user alice --role developer
docker compose exec workbench python -m app.bootstrap --create-user bob --role reviewer
```

管理员在「系统设置」管理模型和分配项目。开发者与审核者使用分配给各自账号的项目。服务器模式从空账号库开始。

## 接入公司的 Git 仓库

在容器的 `/repositories` 下准备普通 Git 工作副本。下面的地址是示例，请替换成服务端可以访问的公司仓库地址。私有仓库需要为容器配置公司认可的 Git 凭据；后续从网页同步时，服务账号需要能够非交互读取该仓库。

```sh
docker compose exec workbench git clone https://git.intra.example/team/orders.git /repositories/orders
```

1. 管理员登录，在「系统设置 → 服务器仓库 → 接入仓库」填入 `/repositories/orders`，选择开发者和审核者并保存。
2. 开发者照常在自己的开发环境提交并推送功能分支。在网页打开「Pull Requests → 新建 Pull Request → 同步远端分支」，选择合入目标（如 `origin/main`）和待审分支。也可以通过「提交代码」提交服务器工作副本里的改动。
3. 审核者从同一网址登录，查看固定版本的文件差异、架构影响与源码，保存审阅意见。工作台记录独立的 PR；远端代码平台上的合并仍由团队在原平台完成。

在「代码」打开 PDF 可直接阅读或下载，单个文件最大 16 MiB。HTML 默认显示静态预览，可切换源码；支持内嵌样式和内嵌位图，脚本和需要另外加载的资源会被隔离。两种预览都使用当前选择的版本。

每个项目分配一个可写工作副本。一份副本由一个开发者写入、一个审核者审阅。另一个项目需要独立暂存区时，应单独克隆公司仓库。

## 持久化与更新

Compose 的 `database` 卷存放 SQLite 数据库，包含账号、系统设置、PR 和审阅记录。`repositories` 卷存放工作副本及其 Git 历史。保留相同 Compose 项目名并再次执行启动命令即可更新服务，普通容器重建会沿用这两个卷。删除卷会清除相应数据。

如果仓库已经在 Linux 宿主机上，可在同目录建立 `compose.override.yaml`，把专用仓库目录挂到相同目标。容器服务用户的 UID/GID 为 `10001:10001`；请确保它对指定工作副本拥有读取、提交和更新 Git 引用所需的权限，且 Git 接受该工作副本的所有权。

```yaml
services:
  workbench:
    volumes:
      - /srv/impacttrace/repositories:/repositories
```
