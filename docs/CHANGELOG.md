# 变更记录

格式参考 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)；版本号取自 `frontend/package.json`。

## [Unreleased]

### 新增

- 审阅记录 CSV 导出接口 `GET /api/projects/{project_id}/reviews/export`，支持时间范围、字段过滤与分页。
- 一键构建脚本 `scripts/build.ps1`，串联清理、编译、测试、打包四个目标。
- Dependabot 配置 `.github/dependabot.yml`，覆盖 pip、npm 与 Docker 生态。

### 修改

- `.gitignore` 增加 Python 工具缓存与构建产物规则。
- `.env.example` 按运行模式、仓库目录、模型、代理、数据库分区注释。

## [0.1.0] - 2026-11-18

### 新增

- 仓库审阅工作台：项目接入、Git 提交与源码浏览、架构拓扑画布。
- Pull Request 冻结双版本、架构影响分析与审阅记录。
- 全站 AI 模型配置、模型探测与请求预算控制。
- Docker 服务端模式：管理员分配工作副本与成员权限。
- 项目内对话、维护便签与文件预览（Markdown / HTML / PDF）。
