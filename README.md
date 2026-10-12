# AI 资讯媒体公司

独立 Hermes 员工 + Paperclip 真实看板 + 三道老板审批 + FFmpeg 视频生产。公司目录默认 `~/AICompanies/ai-news-studio`，旧 `~/.hermes` 不注册新员工、不换默认 Profile、不改微信服务。

本项目包含实际执行代码。真实上传保持禁用；运营数据测试明确标为 `synthetic_test`。最终状态以 `reports/ACCEPTANCE.md` 为准。

## 老板日常使用

首次搭建后的公司目录内有“启动公司”“打开公司”“停止公司”启动文件。浏览器进入老板工作台后，点击“发起新闻选题”，在选题、文稿、视频三处批准或退回。批准后自动执行到下一审批点；中断时可点“执行 / 恢复”。Paperclip 链接打开员工、正式任务和运行日志。

默认工作台 http://127.0.0.1:8787 ，Paperclip http://127.0.0.1:3188 。老板工作台有独立本机登录令牌；用“打开公司”自动登录，不向员工发放老板凭证。

电脑休眠、关机或服务停止时不会工作。每日选题只在本机服务运行时执行。真实YouTube OAuth、24h/72h/7d数据抓取尚未接通，不伪造运营成功。

## 换电脑：三种不同使用方式

A. **下载代码继续开发**：从自己的私有GitHub仓库克隆，运行 `python bootstrap.py setup`。这只准备代码、隔离依赖、浏览器和离线测试，不导入公司数据。不会重装Hermes。需要已安装Hermes、Python、Node >=24.11、Git、FFmpeg；doctor会明确列出缺失项。

B. **在新电脑部署并恢复公司**：先setup，再将加密备份和备份密钥分开安全传送。`manage.py restore --file 备份.enc --destination 新目录`只能恢复到空白新目录。设置 `NEWS_STUDIO_HOME` 后init/start/provision，再import-archive恢复Paperclip任务。凭据不迁移，需本机重新登录授权。已验证的范围和局限见验收报告；不声称Windows整套视频链已经实测。

C. **其他设备访问本机后台**：V1只绑定本机，尚未建立长期远程访问。以后可经老板授权配置Tailscale私有访问及认证；不能直接裸露公网端口。这与复制代码、迁移公司不是同一件事。

## 开发者入口

```text
python bootstrap.py doctor
python bootstrap.py setup
python bootstrap.py init --share-existing-model-login
python bootstrap.py start
python bootstrap.py provision
python bootstrap.py open
python bootstrap.py e2e
python bootstrap.py backup
python bootstrap.py stop
```

`--share-existing-model-login`只读取现有Codex登录并绑定新员工自己的凭据文件，不复制旧员工资料。默认不开付费API。换电脑没有该登录时，应由老板登录现有模型服务，不自动开通收费服务。

macOS本机个人测试使用Tingting离线中文声音；Apple许可不覆盖公开分享或商用，程序拒绝正式节目沿用此声音。正式制作及Windows/Linux需配置经过许可核验的Piper中文模型。字幕用逐句合成的真实时长绑定原文，未用WhisperX进行发音识别复核。新闻候选目前来自8个开源项目的官方发布API；社区覆盖公开HN评论和GitHub讨论，其余平台在没有授权时标缺失。

测试视频、音频、网页截图、员工记忆和数据库全部留在公司本地，GitHub仅存代码、模板和脱敏报告。`.env.example`为占位配置，程序读取公司配置和进程环境，不自动读取项目`.env`。

## 目录

`studio/`业务代码；`employees/`独立角色指令；`templates/`专业技能和可移植模板；`scripts/`管理、员工桥、截图及密钥检查；`web/`小型老板审批页；`tests/`不调用模型的自动测试；`docs/`架构、许可证、迁移和限制；`reports/`脱敏验收记录。

## 成本与限制

未开通新增收费服务；没有外部账单证据，不能把总成本说成零。模型使用老板现有订阅额度。每节目最多24次员工派发（失败也计入），每日最多40次；每次主循环最多8次模型往返、240秒、并发2。工作台的“模型调用”计数是保守的派发额度，不是完整token或人民币账单。默认关闭Paperclip自动唤醒，由公司桥短暂授权派发。讨论每任务最多2条。配音与剪辑本机运行。GitHub私有Actions按账号既有额度计算，不启用付费升级。

备份为AES-256-GCM加密，密钥单独留在runtime/backup.key，不含OAuth、Cookie或老板登录令牌。卸载采用stop+archive移动，不删除旧Hermes；会保留可恢复公司目录。
