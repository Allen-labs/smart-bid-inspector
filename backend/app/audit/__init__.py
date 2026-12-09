"""审计：副作用动作全部留痕，查询与导出。

- models.py  audit_logs 表（迁移 014）
- service.py record(session, user, action, object_type, object_id, before, after, result, ip)

各组在自己拥有的路由文件里调用 record；动作名用小写下划线，如 finding.review、credential.create。
查询接口 GET /api/audit 在 app/api/admin.py。
"""
