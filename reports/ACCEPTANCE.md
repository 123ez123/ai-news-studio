# V1 验收记录（2026-10-12）

真实测试节目 `1090633c911f4e34` 已完成选题、调查、写稿、素材、中文配音、MP4、QC返工、三道测试审批、发布dry-run、模拟运营复盘和下一期建议读取。**真实YouTube发布、频道运营成绩尚未完成。** 最终Git提交和对应Actions链接以仓库main分支及本机 `data/delivery.json` 为准，不把尚未运行的CI写成通过。

## 可亲眼检查的三个结果

1. 中文老板工作台 `http://127.0.0.1:8787`；Paperclip真实看板 `http://127.0.0.1:3188`。用公司目录“打开公司.command”登录。
2. 九名真实Hermes独立员工均执行成功；14个Paperclip任务、63条任务评论、20条员工讨论事件。每次派发有独立Profile、issue ID、run ID、产物及日志。评论明确标桥代传身份，不伪装成人工发言。
3. 成片 `~/AICompanies/ai-news-studio/data/artifacts/1090633c911f4e34/video/ai-news-test.mp4`：85.646333秒、1920×1080、24fps、H.264/AAC、中文声音和烧录字幕，无背景音乐。10,798,211字节。SHA256：`209e6d979d3cdafedb65c9f2e0099e8fee257bbd8d2a6cfd5f90373020c53536`。

## 20项业务与运行验证

|项目|结果与可检查证据（均在独立公司目录）|
|---|---|
|1 真实选题检索|`topics`、`raw_topics`保存8个官方发布候选、发布时间和来源；Hermes选题员工提交摘要及推荐价值。|
|2 待选题审批|业务状态机进入WAITING_TOPIC_APPROVAL，有状态事件。|
|3 不批准不会继续|实际调用执行接口后仍待审批、派发额度不增长。`data/acceptance.json`记录检查结果。|
|4 正常接口测试批准|test节目通过老板HTTP接口批准，审批标“专用测试”，不代表正式业务授权。|
|5 真实调查|记者实际读取官方[Hermes v0.21.6发布](https://github.com/NousResearch/hermes-agent/releases/tag/v0.21.6)，核对官方发布时间、变更和未实测的性能边界。|
|6 真实社区检索|HN与GitHub公开讨论；明确部分讨论并非v0.21.6直接反馈，少数样本不代表社区共识。X、Reddit、YouTube缺覆盖，未编造。|
|7 真实多人交接|运营总监、记者、社区员工、编剧、QC等以MCP读取前序产物并写讨论。`data/runtime-verification.json`和Paperclip运行可对照。|
|8 中文稿件|7段完整口播；事实、社区样本和节目判断分开。`script.json`及视频目录`script.txt`。|
|9 QC退回与复审|盲测QC发现植入的无证据“十倍效率”宣称；编剧修复、独立QC复审通过。实际成片QC另发现未清权截图及来源对应问题，修复后重导出并通过；旧版本保留。|
|10 稿件测试批准|正常老板接口，审批落库；等待批准时制作不会继续。|
|11 素材实际检索|逐段素材记录URL、匹配理由、许可状态和替代方案。Playwright实际截取官方发布网页，标内部审阅，最终视频未使用它；采用可使用的原创信息图。未下载第三方原视频。|
|12 中文配音|macOS Tingting离线合成27句，保存实际WAV与AIFF。|
|13 自动剪辑MP4|FFmpeg实际导出，保留timeline.json、SRT、图片、逐句片段。|
|14 实际技术QC|完整解码、ffprobe参数、有效音轨、全片黑帧扫描、5个抽帧及字幕时间线检查通过。人工查看多帧；Chrome临时独立资料实际播放推进1.5秒。|
|15 成片未批发布拒绝|实际发布dry-run请求返回403。|
|16 安全dry-run|批准后只生成发布包，`uploaded=false`。无YouTube OAuth，无真实上传。|
|17 模拟数据复盘|`synthetic_test`的1000观看、37秒平均观看、留存及测试评论；均非频道成绩。分析员工真实执行。|
|18 下一期读取反馈|真实选题员工读取feedback_context，采用前15秒29%流失支持的开头建议。不是模型在单段文字中扮演多个岗位。|
|19 重启与恢复|主公司stop/start后任务、3条审批、133事件、40产物和视频SHA未丢失。加密备份恢复到新目录，3283文件哈希通过。独立Paperclip恢复实例重建14任务/55历史评论，并安全停止，不影响主公司。|
|20 旧环境对比|开工前记录31个原配置/SOUL/记忆/认证文件哈希；收尾均一致。未修改默认Profile、旧员工或微信gateway。仅证明所列受保护文件一致，不声称所有活跃聊天数据库字节不变化。|

视频QC局限：时间线按同句原文和真实音频时长绑定，未使用ASR验证发音；QC模型没有直接听音轨。新闻模型未在本机升级或实测，不把官方修复说明写成实测性能。

音轨许可：[macOS Tahoe第2.F节](https://www.apple.com/legal/sla/docs/macOSTahoe.pdf#page=3)将系统声音限于个人非商业用途。本次成片只保留为个人本机预览；原创画面许可已核验，音轨未获公开视频/商用许可。`public_rights_cleared=false`，程序拒绝正式节目沿用Tingting。正式频道还需要经许可核验的声音。

## 运行、隔离和可恢复性

公司目录 `~/AICompanies/ai-news-studio`；源码目录 `~/Documents/ChatGPT/New project/ai-news-studio`。双击启动公司/打开公司/停止公司/备份公司/环境检查即可。日常选题、稿件、成片由老板在中文工作台批准或退回；批准自动继续到下一闸门。正式任务状态仅在Paperclip，SQLite保存节目阶段和审批，不另起Hermes Kanban。

九个news- Profile均位于本公司的hermes/profiles，未注册进旧全局Profile表。共享现有Codex模型登录，各自SOUL、技能、会话和记忆独立。单次执行只发放限时、限员工、限节目MCP能力；员工不能审批或发布。

macOS进程文件限制实际拒绝旧Hermes私有配置、同事Profile、老板令牌和空白第二公司的文件；允许本员工资料。修复SQLite上层目录元数据访问后，九个真实Hermes SessionDB均在自己的限制中初始化通过，并补跑分析师及下一期选题。修复前部分会话缺少完整SQLite索引；正式任务、讨论、运行日志与产物均保留，未伪造补齐会话。

本隔离并非完整容器：系统依赖及部分普通路径可访问，网络未做OS级隔离。Windows/Linux只有应用工具、Profile和目录隔离；扩大原生工具前需加强进程权限。空白第二家公司 `~/AICompanies/empty-test-company` 无员工、凭据或共享私有数据。

加密备份AES-256-GCM；密钥单独在runtime/backup.key，未提交Git，不迁移明文账号凭据。最新恢复验证在 `~/AICompanies/restore-final-20261012`：SQLite integrity=ok，1节目/133事件/3审批/40产物/14正式任务归档、3283文件哈希一致。此前独立运行恢复实例在 `restore-verification-20261012`；恢复了当时55条评论，原始执行连接未恢复。

从最终恢复目录直接用保存的27个剪辑片段重建MP4并完整解码，SHA与原成片完全相同。命令及迁移范围见[部署与恢复](../docs/DEPLOYMENT.md)。这是真实本机全新目录验证，尚非另一台物理电脑或Windows完整视频链验证。

## GitHub、自动测试和隐私

仓库：[123ez123/ai-news-studio](https://github.com/123ez123/ai-news-studio)，gh实际核实为PRIVATE。无force push。代码、九岗位模板、MCP、搜索/截图、视频、QC、分析、迁移、锁文件、CI和中文说明均进入Git；真实业务数据库、模型/OAuth登录、Cookie、老板令牌、视频和缓存不入Git。

本机39项离线测试通过，覆盖真实HTTP权限、三道闸门、重放、返工、派发预算并发、配置模板、迁移、公司边界、恢复中断、加密篡改拒绝、路径越界、声音许可阻断和FFmpeg组件。CI运行Linux/Windows同类无账号测试、编译、锁依赖、npm audit、敏感文件检查和全历史官方Gitleaks。已核实[前一版CI通过](https://github.com/123ez123/ai-news-studio/actions/runs/38182619158)；中间新增备份测试发现Windows连接关闭和路径格式问题，已根据实际日志修复。最终提交的实际状态由main分支Actions和本机delivery.json记录。CI不会调用真实模型或公开视频。

已从私有GitHub重新克隆到干净 `/private/tmp/ai-news-studio-final-reproduce-20261012`，重新创建隔离依赖、安装锁定npm依赖并通过38项测试（代码a3ec195）。最终版本另含声音许可保护、跨平台备份修复、无需环境变量的公司目录参数；最终39项复测及干净部署记录由本机delivery.json和验收报告保留。

## 成本、缺口和下一步

本节目额度账本记23次员工派发，包含失败尝试和必要补测；每派发主循环最多8次模型往返。并发2、240秒超时、单节目24次、每日40次上限。它不是完整token/人民币账单。未开通新收费模型、配音、云服务器或付费升级；用现有Codex订阅额度、本机配音剪辑及GitHub既有Actions额度。没有完整外部账单，无法核实总货币成本；Paperclip显示$0仅表示适配器未上报货币计费。

客观未完成：YouTube本人OAuth、真实上传、24h/72h/7d真实数据；正式节目已授权配音；更广新闻和社区覆盖；成熟产品演示素材库、可视化替换素材、ASR及视听QC；Windows/Linux授权中文声音及整套部署；跨物理电脑迁移；安全远程访问；系统开机自启。休眠时公司不会工作。主公司已启用每天9点自动选题，只生成候选并停在老板审批；恢复及空白测试公司默认关闭。

下阶段优先三件事：扩展官方新闻/论文及真实社区来源；提升片段画面、配音和独立视听QC；取得老板YouTube授权后接入官方接口和真实数据。各开源许可、AGPL和Remotion商业限制见[第三方记录](../docs/THIRD_PARTY.md)。
