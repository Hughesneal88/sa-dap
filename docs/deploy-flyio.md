# Deploy to Fly.io

Fly.io provides free tier hosting with automatic HTTPS and git-based deploys.

## Prerequisites

- Fly.io account: <https://fly.io>
- Fly CLI installed: `curl -L https://fly.io/install.sh | sh`
- Docker installed locally

## Quick Deploy

```bash
# 1. Login
fly auth login

# 2. Launch (creates fly.toml)
fly launch --name sensors-africa-dashboard --region ord --no-deploy

# 3. Set secrets (never commit these!)
fly secrets set API_TOKEN=your_actual_token_here
fly secrets set LOG_LEVEL=INFO

# 4. Deploy
fly deploy

# 5. Open
fly open
```

## Configuration

The generated `fly.toml` should look like:

```toml
app = "sensors-africa-dashboard"
primary_region = "ord"

[build]
  dockerfile = "Dockerfile"

[env]
  API_BASE_URL = "https://api.sensors.africa/v2"
  CACHE_TTL_SECONDS = "3600"
  EXPORT_MAX_ROWS = "100000"

[http_service]
  internal_port = 8000
  force_https = true
  auto_stop_machines = true
  auto_start_machines = true
  min_machines_running = 0

[[vm]]
  memory = "256mb"
  cpu_kind = "shared"
  cpus = 1
```

## Custom Domain

```bash
fly certs create yourdomain.com
fly certs add yourdomain.com --type hostname
# Add CNAME record pointing to your app's fly.dev hostname
```

## Monitoring

```bash
fly logs          # View logs
fly status        # App status
fly ssh console   # SSH into running machine
```

## Costs

- Free tier: 3 shared-cpu-1x 256MB VMs/month, 160GB outbound data
- Typically $0-5/month for this dashboard

---

## Troubleshooting

**Build fails:** Check `fly deploy --local-only` to build locally first.

**Secrets not working:** Verify with `fly secrets list` — values are hidden but keys shown.

**App crashes on startup:** Check `fly logs` — usually missing `API_TOKEN`.