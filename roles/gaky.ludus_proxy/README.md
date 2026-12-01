# gaky.ludus_proxy

Reusable **nginx reverse proxy** so an app opens on a clean HTTPS name with **no port**.
Runs on the app's own box: terminates `:443` (self-signed cert) and forwards to the app's
real local port. WebSocket-aware; supports HTTPS backends. DNS already points the name at
the box, so no DNS change is needed for the box itself.

## Key variables (set per app box in `role_vars`)
| Variable | Example | Meaning |
|---|---|---|
| `proxy_server_name` | `"kibana.soc.gaky.eu siem.soc.gaky.eu"` | Space-separated hostname(s); first = cert CN. **Required.** |
| `proxy_backend` | `"http://127.0.0.1:5601"` | The app's real local address:port. |
| `proxy_backend_is_https` | `true` | Backend speaks HTTPS w/ self-signed cert (e.g. OpenCloud :9200). |
| `proxy_websockets` | `true` | Forward Upgrade/Connection (Kibana/EveBox need it). |
| `proxy_client_max_body_size` | `"0"` | Upload cap; `0` = unlimited. |

## GAKY usage (already wired)
| App | Box | Clean URL | Backend |
|---|---|---|---|
| Kibana (SIEM) | elasticsearch | `https://kibana.soc.gaky.eu` | `http://127.0.0.1:5601` |
| EveBox (Suricata) | suricata | `https://evebox.soc.gaky.eu` | `http://127.0.0.1:5636` |
| OpenCloud files | fileserver | `https://files.gaky.eu` | `https://127.0.0.1:9200` |

DNS friendly names (`kibana`/`siem`/`evebox`) are added in `gaky.ludus_dns` (internal SOC zone).
For OpenCloud, also set `opencloud_public_url: "https://files.gaky.eu"` so its OIDC issuer
matches the proxied URL (already set where wired).

## Example
```yaml
roles:
  - gaky.ludus_elk
  - gaky.ludus_proxy
role_vars:
  proxy_server_name: "kibana.soc.gaky.eu siem.soc.gaky.eu"
  proxy_backend: "http://127.0.0.1:5601"
```

Certs are self-signed, so browsers warn once (expected in a lab).
