"""安全：统一脱敏、上传类型白名单。

- redaction.py  mask_text、redact：手机号、身份证号、邮箱、银行账号打码
- middleware.py install_redaction(app)：/api 的 JSON 响应统一脱敏
- uploads.py    validate_upload：扩展名加文件头魔数双重校验
- secret.py     主密钥与对称加密（协调者提供）
"""
