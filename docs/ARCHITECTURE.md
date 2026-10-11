# 架构与事实边界

Paperclip 2026.1005.0 使用隔离的 embedded PostgreSQL，维护公司、组织、员工、任务、评论和实际Hermes运行日志。公司桥调用其hermes_local适配器。没有第二套Hermes Kanban。

本地 workflow.db 存节目阶段、老板审批、产物哈希和Paperclip执行映射；这是视频业务状态机，不是第二个正式任务看板。任务的todo/in_progress/done由Paperclip API维护。评论由桥代传，明确标员工和实际run ID，不伪装成Paperclip原生人工发言。

```mermaid
flowchart LR
  A[老板审批页] --> B[业务状态机 / SQLite]
  B --> C[Paperclip / PostgreSQL]
  C --> D[hermes_local / 独立news员工]
  D --> E[任务范围MCP工具]
  E --> B
  B --> F[逐句中文配音 / 原创信息图 / FFmpeg]
  F --> G[实际MP4及技术QC]
  G --> A
```

人工闸：WAITING_TOPIC_APPROVAL、WAITING_SCRIPT_APPROVAL、WAITING_VIDEO_APPROVAL。审批使用修订号；过期请求及重放被拒绝。员工凭证不能审批或发布；真实上传代码未启用。

默认每个阶段建立新Hermes会话，用已保存任务证据和讨论交接上下文；不依赖同一段聊天里角色扮演。恢复通过实际Paperclip运行状态和产物哈希验证，不因返回码0就算成功。长时间中断的模型请求不会自动重打；老板工作台可重新执行未完成阶段。

macOS员工有sandbox-exec额外文件权限限制，拒绝旧Hermes私有目录、同事Profile、公司数据库、老板凭据及其他公司目录。它允许系统依赖和其他未列出的普通路径，不能称为完整容器或独立OS用户。网络没有强制域名沙箱；员工只能使用MCP白名单工具，公开源的URL在公司桥验证。Windows/Linux V1只有应用工具与Profile逻辑隔离，应增加Docker/独立系统账号后再扩大工具权限。

模型登录只来自现有Codex服务。共享的是模型服务，9个员工各自拥有SOUL、记忆、state.db、配置和技能。本地模型凭据不进入仓库或备份。

视频编辑保存timeline.json、逐句音频、卡片、SRT和脚本。截图来源与许可记录在官方截图旁JSON，测试截图只能内部审阅。生产原创图形依据事实重新表达，不冒充官方产品演示。
