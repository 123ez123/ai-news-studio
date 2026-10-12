# 开源选型及许可记录

核验日期：2026-10-12。来源为各项目官方仓库的README、许可证与依赖定义。没有运行的项目明确写“仅评估”；不能将README宣传当成实测。

|项目|核验与选择|许可和后续义务|
|---|---|---|
|[HermesAgent](https://github.com/NousResearch/hermes-agent)|保留本机v0.21.0（上游c5733167、本地63279301）；官方10月8日有v0.21.6。只使用现有CLI和全新公司Profile。实测结果见验收。|[MIT](https://github.com/NousResearch/hermes-agent/blob/main/LICENSE)，分发代码需保留版权及许可声明；不修改核心。|
|[Paperclip](https://github.com/paperclipai/paperclip)|采用npm正式2026.1005.0、Node24.20.0、独立embedded PostgreSQL。实际运行hermes_local；hermes_gateway仅读文档。默认--yolo由公司入口移除。|[MIT](https://github.com/paperclipai/paperclip/blob/master/LICENSE)。不复制核心源码入本仓库，依赖安装保留其声明。|
|[OpenMontage](https://github.com/calesthio/OpenMontage)|阅读README、制作管线与许可；当前功能覆盖多模型素材生成，V1不引入其服务及收费模型。未进行其实际渲染测试。|[AGPL-3.0](https://github.com/calesthio/OpenMontage/blob/main/LICENSE)。未来修改并提供网络服务，应核验第13条对应源码提供义务；分发和组合应用需保留许可并评估派生边界。|
|[Remotion](https://github.com/remotion-dev/remotion)|React视频方案；V1选择已安装FFmpeg，以减少新渲染依赖。仅评估，未运行。|[非标准Remotion许可](https://github.com/remotion-dev/remotion/blob/main/LICENSE.md)，存在组织及商业使用条件，不能泛称MIT或无条件免费商用。扩展前按实际组织规模与用途确认授权。|
|[Playwright](https://github.com/microsoft/playwright)|锁定1.56.1、Chromium1194，检索网页截图及后台自动化；不连接个人Chrome资料。|[Apache-2.0](https://github.com/microsoft/playwright/blob/main/LICENSE)，分发应保留许可/NOTICE及变更说明要求。浏览器还包含自己的第三方许可。|
|[WhisperX](https://github.com/m-bain/whisperX)|已查pyproject：torch、torchaudio、faster-whisper等依赖和模型下载路径。V1逐句TTS实测时长对齐，暂不装ASR及说话人模型；未实测WhisperX。|[BSD-2-Clause](https://github.com/m-bain/whisperX/blob/main/LICENSE)（以当前官方文本为准）。外部模型和pyannote访问条件单独核验，库许可不授予所有模型权利。|
|[RSSHub](https://github.com/DIYgod/RSSHub)|已查README和Node依赖，当前先用官方GitHub发布API及HN公开检索；不部署RSSHub。|[AGPL-3.0](https://github.com/DIYgod/RSSHub/blob/master/LICENSE)，未来网络部署及修改需评估源码提供义务；输出信息和平台内容权利另外审阅。|
|[FFmpeg](https://ffmpeg.org/legal.html)|本机9.0.1_1启用GPL、libx264；实测H264/AAC成片。外部可执行程序，不把二进制纳入Git。|当前构建涉及GPL。分发捆绑二进制要保留许可和对应源码/构建义务；编码专利及媒体素材版权不能由FFmpeg许可替代。|
|Apple系统声音|本机macOS26.5，Tingting只用于个人本机测试片。正式节目由程序拒绝沿用。|[macOS Tahoe许可第2.F节](https://www.apple.com/legal/sla/docs/macOSTahoe.pdf#page=3)限制系统声音用于个人非商业项目，不包含公开分享或商用；正式运营需替换已核验许可的声音。|

Paperclip直接及间接依赖已执行npm audit，@grpc/grpc-js锁定1.14.6，svix内uuid锁定11.1.1；修复后本机扫描零项。完整依赖由package-lock.json锁定。

V1不下载未授权第三方演示视频。不把GitHub仓库代码许可当成网页、商标、演讲和用户评论的一揽子授权。测试网页截图标internal_review_only，不能直接公开；原创图形标owned_graphic。真实发布必须另做素材权利审阅和老板批准。

上述是工程许可清单与执行边界，不代替针对未来发行、商业网络服务或版权引用情形的专业审查。
