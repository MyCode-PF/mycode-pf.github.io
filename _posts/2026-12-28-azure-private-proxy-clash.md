---
layout: post
title: "从零搭建 Azure 学生云服务器：私有加密代理与 Clash HTTPS 订阅"
date: 2026-12-28 17:30:00 +0800
category: 编程实践
description: "一次 Ubuntu 云主机实战：从学生额度、固定公网 IP 和安全组，到 Shadowsocks、Caddy 以及可跨设备导入的私有 HTTPS 配置。"
---

这次实践的目标是学习云虚拟机的生命周期、网络安全组、Linux 服务管理与 HTTPS 证书配置，并将自己控制的加密代理接入常用客户端。相比直接购买成品服务，自行搭建可以清楚地理解数据经过了哪些组件，也能管理访问权限和成本。

> 本文仅用于合法的网络技术学习和自有资源的安全访问。云平台、目标网站和所在地的规则仍需遵守。所有示例均已匿名化，不包含实际公网 IP、域名、订阅令牌或账户信息。

## 一、理解部署架构

本次选用 Ubuntu Server 24.04 LTS，使用 Shadowsocks 提供经过密钥认证的加密代理，Caddy 提供独立的 HTTPS 订阅入口。这里的 Shadowsocks 是应用层代理，与 WireGuard 这类网络层 VPN 并不相同。

```text
Windows / Android 客户端
     ├─ HTTPS：读取私有 YAML 配置
     │          └─ Caddy（80/443）
     └─ 加密连接：Shadowsocks（8388 TCP/UDP）
                 └─ Azure VM ── 正常网络访问
```

两个入口互相独立：订阅用于下载客户端配置，代理负责处理已授权的连接。知道公网地址并不等于获得使用权限，而订阅地址本身是一项需要妥善保存的凭证。

## 二、Azure 实例及费用

登录 [Azure Portal](https://portal.azure.com/)，确认 Azure for Students 订阅已激活，并在 Free services 中查看实际免费权益。学生订阅有区域和规格限制，不能因为某地区出现在下拉框里就断定一定可以创建。

| 配置 | 本次选择 |
| :-- | :-- |
| 地区 | Malaysia West |
| 虚拟机 | Standard_B2ats_v2，2 vCPU / 1 GiB RAM |
| 镜像 | Ubuntu Server 24.04 LTS（x64 Gen2） |
| 系统盘 | Premium SSD P6，64 GiB |
| 网络 | 独立的 Standard 静态公网 IPv4 |
| 认证 | SSH 公钥认证，不对公网开放 SSH |
| 额外资源 | 不添加负载均衡器、备份或付费监控 |

本次订阅在创建时显示每月 750 小时的 B2ats v2 Linux 免费使用量及两块 P6 SSD 免费权益。公网 IPv4 的官方零售价为每小时 0.005 美元。只要计算、存储和流量仍在免费额度内，一台全天运行的主机的主要预计费用为：

```text
0.005 USD × 730 h ≈ 3.65 USD / 月
0.005 USD × 8760 h ≈ 43.80 USD / 年
```

以上属于部署时的预算估计，不是实际账单。不同订阅、地区、资源规格和出站流量会影响费用；不要在未知费用的情况下升级为按量付费订阅。关停 VM 并不一定停止磁盘、公网 IP 的计费。

## 三、创建虚拟机和安全组

1. 在 Portal 搜索 Virtual machines，选择 Create。订阅选 Azure for Students，新建独立资源组，填写虚拟机名字。
2. 选择订阅允许且有合适免费规格的地区。在 Size 的筛选中搜索 `B2ats`，确认 `Standard_B2ats_v2` 可用。
3. 使用 Ubuntu 24.04 LTS、Trusted Launch 和 SSH 公钥认证；下载管理私钥并妥善离线保存。Public inbound ports 选择 None。
4. Disks 中将 OS disk size 改为 64 GiB (P6)，磁盘类型选 Premium SSD，勾选 Delete with VM。
5. Networking 中新建 VNet、子网和 Standard Static Public IP。建立独立 NSG，移除默认允许公网 SSH 的规则，并勾选 Delete public IP and NIC when VM is deleted。
6. 不启用不需要的备份、诊断存储和额外收费资源。Review + create 检查参数并通过验证后创建。

部署完成后，从 VM Overview 进入公网 IP 资源的 Configuration，设置自己的 DNS name label，记录 Portal 显示的完整域名。后续使用此域名申请 TLS 证书。

## 四、安装服务器组件

无需开放 22 端口。在虚拟机的 Operations → Run command → RunShellScript 中，可以以授权的管理权限执行脚本。下面是以实际配置为基础的示例，**只能在自己新建的专用服务器中执行**。将域名替换为刚创建的真实 DNS 名称，不要把密钥填写到公开仓库。

```bash
set -eu
export DEBIAN_FRONTEND=noninteractive
HOST='YOUR-AZURE-DNS-NAME'  # 替换为 Portal 显示的完整域名
test "$HOST" != 'YOUR-AZURE-DNS-NAME'

apt-get update
apt-get install -y shadowsocks-libev caddy openssl curl
systemctl stop shadowsocks-libev.service caddy.service || true

# 两个互不相同的随机凭证：代理密码与订阅令牌
umask 077
PASS=$(openssl rand -hex 32)
TOKEN=$(openssl rand -hex 32)
id ssproxy >/dev/null 2>&1 || \
  useradd --system --no-create-home --shell /usr/sbin/nologin ssproxy

cat > /etc/shadowsocks-libev/config.json <<EOF
{
  "server": "0.0.0.0",
  "server_port": 8388,
  "password": "$PASS",
  "timeout": 300,
  "method": "chacha20-ietf-poly1305",
  "mode": "tcp_and_udp",
  "fast_open": false
}
EOF
chown root:ssproxy /etc/shadowsocks-libev/config.json
chmod 640 /etc/shadowsocks-libev/config.json

# 使用低权限账户运行代理，限制对内网和云元数据服务的访问
install -d /etc/systemd/system/shadowsocks-libev.service.d
cat > /etc/systemd/system/shadowsocks-libev.service.d/private.conf <<'EOF'
[Service]
DynamicUser=no
User=ssproxy
Group=ssproxy
NoNewPrivileges=true
IPAccounting=true
IPAddressAllow=127.0.0.53/32
IPAddressDeny=168.63.129.16/32 169.254.0.0/16 127.0.0.0/8 10.0.0.0/8 172.16.0.0/12 192.168.0.0/16 ::1/128 fc00::/7 fe80::/10
EOF
systemctl daemon-reload
systemctl enable --now shadowsocks-libev.service
```

这里的 loopback 例外针对 Ubuntu 默认 systemd-resolved 的 DNS stub。使用不同系统或 DNS 配置时应按实际情况调整，并验证限制确实生效。注意脚本会重设代理密码，已有用户的配置随之失效，不应无条件重复执行。此阶段先不要开放公网服务端口。

## 五、制作私有 Clash 配置和 HTTPS 订阅

在同一次脚本执行中继续添加以下段落（使用上一步生成的 `HOST`、`PASS`、`TOKEN`）。如果分两次运行，需要从安全的本机存储中获取这些变量，不要公开粘贴真实凭证。

```bash
install -d -m 0750 -o root -g caddy /var/lib/private-clash
cat > /var/lib/private-clash/config.yaml <<EOF
mixed-port: 7890
allow-lan: false
mode: rule
log-level: info
proxies:
  - name: Personal-Private
    type: ss
    server: $HOST
    port: 8388
    cipher: chacha20-ietf-poly1305
    password: "$PASS"
    udp: true
proxy-groups:
  - name: Personal
    type: select
    proxies:
      - Personal-Private
      - DIRECT
rules:
  - MATCH,Personal
EOF
chown root:caddy /var/lib/private-clash/config.yaml
chmod 640 /var/lib/private-clash/config.yaml
printf '%s\n' "$TOKEN" > /root/private-clash-subscription-token
chmod 600 /root/private-clash-subscription-token

cat > /etc/caddy/Caddyfile <<EOF
$HOST {
    @subscription path /s/$TOKEN
    handle @subscription {
        root * /var/lib/private-clash
        rewrite * /config.yaml
        header Content-Type application/yaml
        header Cache-Control "no-store"
        file_server
    }
    handle {
        respond 404
    }
}
EOF
chown root:caddy /etc/caddy/Caddyfile
chmod 640 /etc/caddy/Caddyfile
caddy validate --config /etc/caddy/Caddyfile
systemctl enable --now caddy.service
```

Caddy 根据域名自动签发和续期 HTTPS 证书。站点只响应包含高熵令牌的精确路径，其他路径返回 404；不能将订阅当作公开静态文件部署到博客网站。令牌泄漏时应一并更换订阅令牌和代理密码。

## 六、配置最小入站端口

在 VM → Networking → Network settings 中创建入站规则：

| 协议 | 端口 | 作用 |
| :-- | :-- | :-- |
| TCP | 80、443 | HTTPS 证书验证、重定向及订阅下载 |
| TCP | 8388 | 需要密钥的加密代理 |
| UDP | 8388 | 已授权客户端的 UDP 代理 |

不开放 SSH、远程桌面、管理后台等其他端口。若客户端拥有固定公网 IP，可进一步限制安全组的来源范围；移动设备来源不固定时，必须保留应用层强认证。确保 Caddy 和代理服务都已启用后再放行。

## 七、验证并导入客户端

先检查服务状态与监听端口：

```bash
systemctl is-active shadowsocks-libev caddy
ss -lntup | grep -E ':(8388|443|80)[[:space:]]'
```

在专用服务器的私密管理界面获取订阅链接（不应截图分享，也不要提交到 Git）：

```bash
HOST='YOUR-AZURE-DNS-NAME'
TOKEN=$(cat /root/private-clash-subscription-token)
printf 'https://%s/s/%s\n' "$HOST" "$TOKEN"
```

在兼容 Shadowsocks 的 Clash/Mihomo 客户端中，选择配置或订阅管理 → 从 URL 导入 → 粘贴 HTTPS 地址，将配置设为当前使用的配置并选择 `Personal-Private` 节点。Windows 与移动端可导入同一份配置。请检查客户端的规则模式和系统代理设置是否满足预期。

验证时应确认正常订阅路径返回 HTTP 200、错误令牌返回 404、证书可信、YAML 可解析，并从自己有权使用的客户端进行实际连接测试。不要把完整 YAML 输出到共享日志，因为里面包含节点密码。

本次实测：Azure 虚拟机状态为 Running；Shadowsocks 与 Caddy 均为 active；订阅 HTTPS 返回 200，配置内容与服务器端文件一致；错误订阅路径返回 404。设备端实际代理连接仍应单独测试，不能把订阅下载成功直接等同于端到端代理可用。

## 八、日常维护与复盘

- 定期检查 Azure Cost Management 的实际花费和赠送额度。停止长期使用时，删除不用的静态 IP、系统盘和其他关联资源。
- 通过可信软件源安装安全更新，定期检查服务、磁盘占用与网络流量。对于陌生的连接异常，不轻易增加暴露端口。
- 订阅 URL 和代理密码等同于访问凭证，只交给自己授权的设备使用。独立云 IP 仍属于数据中心地址，不保证住宅网络属性或任何第三方平台的访问资格。
- 公网域名、DNS、TLS、系统服务和 NSG 是相互独立的环节。故障排查时依次检查，而不是反复重装所有软件。

这次实践让我对云服务的理解从「能否租到一台服务器」变成了「如何从预算、身份认证、网络边界与可验证性出发搭建一个完整服务」。最有价值的是掌握组件之间的关系和维护方式。

## 参考资料

- [Azure for Students](https://azure.microsoft.com/en-us/free/students/)
- [Azure 公网 IP 价格](https://azure.microsoft.com/en-us/pricing/details/ip-addresses/)
- [Azure Linux Run Command](https://learn.microsoft.com/en-us/azure/virtual-machines/linux/run-command)
- [Azure 公网 IP 地址说明](https://learn.microsoft.com/en-us/azure/virtual-network/ip-services/public-ip-addresses)
- [Shadowsocks 配置与 AEAD 加密](https://github.com/shadowsocks/shadowsocks-org/blob/main/docs/doc/configs.md)
- [Caddy Automatic HTTPS](https://caddyserver.com/docs/automatic-https)
