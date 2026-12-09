"""用户、角色、登录、双人复核与数据范围。

模块划分：
- permissions.py   角色、权限点、中文名、权限矩阵（契约 §2）
- passwords.py     密码加盐哈希
- models.py        用户、角色、权限、会话、项目成员、复核申请、进程内状态、下载凭证
- service.py       建用户、登录、限速、会话、内置角色种子
- access.py        数据范围：谁能看哪些项目
- route_permissions.py  路由与权限点的对应表
- middleware.py    install_auth(app)：登录校验与权限校验
- approvals.py     双人复核：submit、register_handler、guard_raw_export
- app_state.py     进程内状态入库：get、set、delete
- schemas.py       请求与响应模型
"""
