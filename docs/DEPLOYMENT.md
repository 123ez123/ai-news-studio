# 继续开发、迁移和公司维护

给下一次接手的Codex：先阅读本项目README和验收报告，执行doctor检查现有Hermes，禁止重装、升级或初始化用户的旧Hermes。新公司的凭据和工作数据不在Git中。

## 代码与数据的位置

本次源码位于 `~/Documents/ChatGPT/New project/ai-news-studio`；公司工作数据位于 `~/AICompanies/ai-news-studio`。启动文件包含正确源码入口。移动源码前，先停止本公司服务，在新位置setup，然后对同一公司目录init/provision更新适配器路径。

代码从私有仓库恢复；业务数据从AES加密备份恢复。不要把生产数据库、模型登录、老板令牌或个人聊天提交到Git。

## 一键入口

仓库内 `python bootstrap.py setup` 会检查环境、创建独立venv、安装锁定的Python/npm依赖和独立Chromium，运行离线测试。若本机Python的TLS证书链不能访问PyPI，安装器只从官方PyPI查询轮子，并用系统curl下载，核对官方SHA256后离线安装；不会使用镜像站或关闭TLS验证。

所有管理动作也接受 `--home 公司目录`、`--port 后台端口`、`--paperclip-port 看板端口`，可代替逐个设置环境变量。路径在导入公司配置前确定。

Hermes、Python、Git、Node>=24.11、FFmpeg需要可用；doctor会报告缺失项目。缺少系统运行时的全新机器尚未实测自动补齐，后续Codex应只通过官方发行或已有系统包管理器补齐，再继续setup，不能要求老板在技术栈之间选择。Windows/Linux的完整中文视频生产还需要授权Piper声音。

## 恢复到新电脑

1. 克隆私有仓库，在代码目录执行setup。
2. 将 `.enc` 备份与 `backup.key` 分开安全传到目标电脑，不把密钥上传Git。
3. 执行 `python bootstrap.py restore --file 备份.enc --key-file 单独的backup.key --destination 不存在的新公司目录`。
4. 将 `NEWS_STUDIO_HOME` 设置为目标目录。需要与另一个本机实例并行时，另设 `NEWS_STUDIO_PORT` 和 `NEWS_PAPERCLIP_PORT`；其后端数据库由Paperclip选择可用端口。
5. init、start、provision、import-archive。每个入口均经bootstrap转交管理脚本。重新在本机登录现有模型服务，再使用init的 `--share-existing-model-login`；备份不会带入账号凭据。
6. verify-runtime核验任务、审批、讨论和视频哈希；open打开中文后台。恢复的是业务历史和已保存记忆，不恢复活跃模型请求、工具连接或全部Paperclip原始心跳日志。

本次已在同一Mac的两个全新目录验证解密、3283文件哈希、SQLite完整性，并在独立Paperclip实例重建14项任务及55条历史讨论。另一台物理电脑和Windows完整运行仍未实测。

## 重建本次成片

加密备份保留完整MP4，以及timeline.json、SRT、27句配音、原创卡片和剪辑片段。对恢复目录设置NEWS_STUDIO_HOME后，执行 `python bootstrap.py rebuild-video --job 1090633c911f4e34`。它仅用恢复目录中的分段片段重新生成MP4并完整解码检查，不调用模型、不上传、不覆盖原成片。重新撰稿或替换素材应走正常业务返工与审批。

## 创建第二家公司和卸载

`empty-company --destination 新目录` 按目录名生成独立公司ID和空白结构，测试示例不会启动员工、复制凭据或共享数据库。新业务可沿用管理代码，更换岗位模板和工作流，不需建设新的微服务平台。每家公司使用自己的HOME、端口、员工配置和Paperclip数据目录；不要把两家公司的数据放进同一个HOME。

backup需等待员工结束；stop只停止带有本公司环境或数据目录的进程。archive要求指定不存在的目标目录，以移动归档方式卸载，保留恢复机会，不删除旧Hermes。还原归档路径后重新init/provision修复可移植入口。

后台仅绑定127.0.0.1。跨设备远程访问尚未启用；后续应另行配置经过认证的私有网络，不直接开放公网端口。
