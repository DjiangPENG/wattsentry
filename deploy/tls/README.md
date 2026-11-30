# WattSentry 本地 CA 与客户端信任

## 文件

- `ca.key`：本地 CA 私钥，只保存在服务器，权限 600，不能外传。
- `ca.crt`：分发给局域网客户端的 CA 证书，用于消除浏览器证书警告。
- `server.key` / `server.crt`：nginx 使用的服务器私钥和证书。

生成或重新生成：

```bash
cd /home/deploy/projects/wattsentry
bash deploy/tls/generate-certs.sh
# 需要强制重建：
# FORCE=1 bash deploy/tls/generate-certs.sh
```

证书 SAN 当前覆盖：

```
IP:192.168.20.141
DNS:DJP
IP:127.0.0.1
DNS:localhost
```

服务器证书有效期 397 天。修改主机 IP 或域名后，需要重新生成并重新分发 `ca.crt`，同时更新 `ALLOWED_ORIGINS`。

## 客户端安装 CA

### Windows

> `certutil -user -addstore Root` 只对当前 Windows 用户生效；其他用户需要单独安装，或由管理员安装到“本地计算机”的受信任根证书。

1. 双击 `ca.crt`；
2. 选择“安装证书”；
3. 选择“本地计算机” → “将所有证书放入下列存储”；
4. 选择“受信任的根证书颁发机构”；
5. 完成导入，重启浏览器。

### macOS

1. 双击 `ca.crt` 导入“钥匙串访问”；
2. 在“系统”钥匙串中找到 `WattSentry Local CA`；
3. 双击 → “信任” → 将“使用此证书时”改为“始终信任”。

### iOS / iPadOS

1. 通过 AirDrop 或邮件把 `ca.crt` 传到设备并安装描述文件；
2. 设置 → 通用 → 关于本机 → 证书信任设置；
3. 为 `WattSentry Local CA` 打开完全信任。

### Android

1. 设置 → 安全 → 加密与凭据 → 安装证书 → CA 证书；
2. 选择 `ca.crt` 安装；
3. 部分应用需要额外在“信任的凭据”中确认。

### Firefox

Firefox 使用独立证书库：设置 → 隐私与安全 → 证书 → 查看证书 → 证书颁发机构 → 导入 `ca.crt`，勾选信任该 CA。

## 常见问题

- `NET::ERR_CERT_AUTHORITY_INVALID`：客户端还没有信任 `ca.crt`，或安装到了“个人”而不是“受信任的根证书颁发机构”。
- `NET::ERR_CERT_COMMON_NAME_INVALID`：访问地址不在 SAN 中，检查 IP/主机名并重新生成证书。
- Windows `curl` 报 `CRYPT_E_NO_REVOCATION_CHECK`：私有 CA 没有 CRL，Schannel 的严格吊销检查失败；浏览器会软失败并正常加载。用 `curl --ssl-no-revoke` 验证即可。若某个工具强制要求吊销检查，需要为 CA 发布 CRL 或调整系统策略。
- 连接被拒绝/超时：检查 8443 防火墙规则、WSL mirrored 网络和 portproxy。
- nginx 报 `bind() to 0.0.0.0:10443 failed (98: Address already in use)`：Windows 上通常存在旧的 `8443 → 127.0.0.1:8443` 回环 portproxy。先用管理员 PowerShell 删除旧规则，再启动 nginx（绑定 10443），最后添加 `8443 → 127.0.0.1:10443`。
- 端口布局：对外 `8443`（Windows 防火墙 + portproxy），WSL 内 nginx 监听 `10443`。
- 浏览器仍使用旧证书：重启浏览器或清除该站点的证书缓存。

## 安全提示

- `ca.key` 能签发任意证书，只能留在服务器，不能发给客户端。
- 只在可信设备上安装 CA；不要把 CA 私钥提交到 git（`deploy/tls/.gitignore` 已忽略密钥和证书）。
- 局域网 HTTP 不提供登录入口；需要本地调试时临时设置 `COOKIE_SECURE=false`，且只在本机使用。
