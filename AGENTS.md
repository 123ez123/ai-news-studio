用通俗中文沟通，复杂逻辑加中文注释。先看README和docs/ARCHITECTURE.md。
禁止修改、升级或初始化老板原有Hermes。公司数据在NEWS_STUDIO_HOME，代码与数据分离。
不要读取旧员工记忆或会话。只复用明确授权的模型登录。不得把OAuth和生产DB提交Git。
业务审批只能来自老板；测试审批只能针对mode=test节目。不得启用真实上传或收费API。
Paperclip是唯一正式任务状态来源，本地SQLite只保存节目阶段、审批、产物索引和运行映射。
验证用python -m unittest discover -s tests -v；真实验收必须显式运行manage.py e2e。
每项成功结论要有证据；模拟运营不能称为真实经营结果。未验证跨设备迁移不能称为完整支持。
