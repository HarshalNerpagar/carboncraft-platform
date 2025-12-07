● CarbonCraft VPS Infrastructure Audit Report

  EXECUTIVE SUMMARY

  | Metric               | Value      |
  |----------------------|------------|
  | Overall Health Score | 78/100     |
  | Critical Issues      | 3          |
  | Warnings             | 8          |
  | Passed Checks        | 24         |
  | Audit Date           | 2025-12-07 |

  ---
  1. SYSTEM OVERVIEW - Score: 88/100

  Status: 🟢 HEALTHY

  | Component    | Current State                           |
  |--------------|-----------------------------------------|
  | OS           | Ubuntu 22.04.5 LTS (Jammy)              |
  | Kernel       | 5.15.0-163-generic                      |
  | Uptime       | 19 hours 28 minutes                     |
  | CPU          | 6 vCPU AMD EPYC (KVM)                   |
  | RAM          | 12GB total, 4.1GB used, 7.2GB available |
  | Swap         | 0B configured                           |
  | Disk         | 97GB total, 22GB used (23%)             |
  | Load Average | 2.31 / 3.15 / 2.28                      |

  Findings:

  | Severity | Issue                 | Current State            | Recommendation
               |
  |----------|-----------------------|--------------------------|-------------------------------------------------
  -------------|
  | WARNING  | No swap configured    | Swap: 0B                 | Add 2-4GB swap as safety net
               |
  | INFO     | Load average elevated | ~2.3 (normal for 6 vCPU) | Claude processes consuming resources - expected
  during audit |
  | INFO     | Recent reboot         | Sat Dec 6, 15:40         | System stable since reboot
               |

  Remediation:
  # Add 4GB swap file
  sudo fallocate -l 4G /swapfile
  sudo chmod 600 /swapfile
  sudo mkswap /swapfile
  sudo swapon /swapfile
  echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab
  sudo sysctl vm.swappiness=10
  echo 'vm.swappiness=10' | sudo tee -a /etc/sysctl.conf

  ---
  2. SECURITY AUDIT - Score: 72/100

  Status: 🟡 WARNING

  Findings:

  | Severity | Issue                        | Current State             | Recommendation             |
  |----------|------------------------------|---------------------------|----------------------------|
  | CRITICAL | Root login permitted via SSH | PermitRootLogin=yes       | Disable root SSH login     |
  | WARNING  | SSH on default port          | Port 22                   | Consider non-standard port |
  | INFO     | Password auth disabled       | PasswordAuthentication=no | ✓ Good                     |
  | INFO     | UFW firewall active          | Active                    | ✓ Good                     |
  | INFO     | Fail2ban running             | Active, enabled           | ✓ Good                     |
  | INFO     | .env file permissions        | 600 (root only)           | ✓ Good                     |
  | INFO     | Unattended upgrades          | Enabled                   | ✓ Good                     |
  | WARNING  | Only 2 users with shell      | root, deploy              | Verify deploy user needed  |

  Open Ports (verified secure):
  - 22 (SSH) - Required
  - 80 (HTTP) - Required
  - 443 (HTTPS) - Required
  - Internal only: 53 (DNS resolver), Docker internal ports

  Remediation:
  # Disable root SSH login
  sudo sed -i 's/^PermitRootLogin yes/PermitRootLogin no/' /etc/ssh/sshd_config
  sudo systemctl restart sshd

  # Change SSH port (optional, update firewall first)
  sudo ufw allow 2222/tcp
  sudo sed -i 's/^#Port 22/Port 2222/' /etc/ssh/sshd_config
  sudo systemctl restart sshd
  sudo ufw delete allow 22/tcp

  # Add MaxAuthTries
  echo "MaxAuthTries 3" | sudo tee -a /etc/ssh/sshd_config
  sudo systemctl restart sshd

  ---
  3. DOCKER INFRASTRUCTURE - Score: 82/100

  Status: 🟢 HEALTHY

  Docker Daemon Configuration:
  {"log-driver":"json-file","log-opts":{"max-size":"10m","max-file":"3"}}
  ✓ Log rotation configured at daemon level

  Container Status:

  | Container             | Status | Health         | Restart Count |
  |-----------------------|--------|----------------|---------------|
  | carboncraft_website   | Up     | healthy        | 0             |
  | carboncraft_backend   | Up     | healthy        | 0             |
  | carboncraft_dashboard | Up     | healthy        | 0             |
  | carboncraft_caddy     | Up     | no healthcheck | 0             |
  | carboncraft_postgres  | Up     | healthy        | 0             |
  | carboncraft_redis     | Up     | healthy        | 0             |

  Resource Usage:

  | Container | CPU   | Memory | Limit |
  |-----------|-------|--------|-------|
  | website   | 0.00% | 54MB   | 1.5GB |
  | backend   | 3.32% | 492MB  | None  |
  | postgres  | 0.00% | 131MB  | None  |
  | redis     | 0.71% | 4.3MB  | None  |
  | caddy     | 0.00% | 11.5MB | None  |
  | dashboard | 0.00% | 8MB    | None  |

  Container Security:

  | Container | User    | Privileged |
  |-----------|---------|------------|
  | website   | nextjs  | false      |
  | backend   | appuser | false      |
  | caddy     | root    | false      |
  | dashboard | root    | false      |
  | postgres  | root    | false      |
  | redis     | root    | false      |

  Findings:

  | Severity | Issue                       | Current State                     | Recommendation          |
  |----------|-----------------------------|-----------------------------------|-------------------------|
  | WARNING  | Caddy no healthcheck        | No health monitoring              | Add healthcheck         |
  | WARNING  | Backend no memory limit     | Unlimited                         | Set 2GB limit           |
  | WARNING  | Postgres no memory limit    | Unlimited                         | Set 2GB limit           |
  | WARNING  | Some containers run as root | caddy, dashboard, postgres, redis | Consider non-root users |
  | CRITICAL | Docker build cache bloat    | 14.9GB                            | Prune unused cache      |

  Remediation:
  # Clean Docker build cache (saves ~14GB)
  docker builder prune -f

  # Add to docker-compose.yml for each service:
  # deploy:
  #   resources:
  #     limits:
  #       memory: 2G
  #     reservations:
  #       memory: 512M

  ---
  4. APPLICATION HEALTH - Score: 92/100

  Status: 🟢 HEALTHY

  All services responding correctly:
  - ✓ All 6 containers running
  - ✓ 5/6 containers have healthchecks
  - ✓ No errors in recent logs
  - ✓ Zero restart counts
  - ✓ External endpoints responding (200 status)

  External Connectivity:

  | Endpoint                               | Status                                     |
  |----------------------------------------|--------------------------------------------|
  | https://test.carboncraft.in            | 200 ✓                                      |
  | https://dashboard-test.carboncraft.in  | 200 ✓                                      |
  | https://api-test.carboncraft.in/health | 405 (method not allowed - normal for HEAD) |

  Findings:

  | Severity | Issue                 | Current State                 | Recommendation            |
  |----------|-----------------------|-------------------------------|---------------------------|
  | INFO     | Caddy config warnings | Unnecessary header_up configs | Clean up Caddyfile        |
  | INFO     | Caddy formatting      | Not formatted                 | Run caddy fmt --overwrite |

  Remediation:
  # Fix Caddy config formatting
  docker exec carboncraft_caddy caddy fmt --overwrite /etc/caddy/Caddyfile
  docker restart carboncraft_caddy

  ---
  5. DATABASE HEALTH - Score: 85/100

  Status: 🟢 HEALTHY

  | Metric               | Value  |
  |----------------------|--------|
  | Database Size        | 9.3 MB |
  | Active Connections   | 7      |
  | Max Connections      | 200    |
  | Shared Buffers       | 2GB    |
  | Work Mem             | 10MB   |
  | Effective Cache Size | 6GB    |

  Top Tables by Size:

  | Table           | Size   |
  |-----------------|--------|
  | learning_cycles | 256 KB |
  | customers       | 80 KB  |
  | messages        | 80 KB  |
  | conversations   | 64 KB  |

  Findings:

  | Severity | Issue                        | Current State | Recommendation                    |
  |----------|------------------------------|---------------|-----------------------------------|
  | WARNING  | No vacuum/analyze history    | Never run     | Enable autovacuum verification    |
  | WARNING  | No memory limit on container | Unlimited     | Set 2GB limit                     |
  | INFO     | Connection usage low         | 7/200 (3.5%)  | Consider reducing max_connections |
  | INFO     | No long-running queries      | 0             | ✓ Good                            |

  Remediation:
  # Force analyze on all tables
  docker exec carboncraft_postgres psql -U carboncraft -d carboncraft_db -c "ANALYZE;"

  # Check autovacuum is enabled
  docker exec carboncraft_postgres psql -U carboncraft -d carboncraft_db -c "SHOW autovacuum;"

  # Add memory limit in docker-compose
  # services:
  #   postgres:
  #     deploy:
  #       resources:
  #         limits:
  #           memory: 2G

  ---
  6. REDIS HEALTH - Score: 95/100

  Status: 🟢 HEALTHY

  | Metric               | Value         |
  |----------------------|---------------|
  | Memory Used          | 988 KB        |
  | Max Memory           | 1 GB          |
  | Eviction Policy      | allkeys-lru ✓ |
  | Connected Clients    | 1             |
  | DB Size              | 0 keys        |
  | Keyspace Hits/Misses | 0/0           |

  Persistence Configuration:
  - RDB saves: 3600s/1 change, 300s/100 changes, 60s/10000 changes ✓

  Findings:

  | Severity | Issue                  | Current State | Recommendation                     |
  |----------|------------------------|---------------|------------------------------------|
  | INFO     | No current cache usage | 0 keys        | Normal for low traffic/fresh start |

  ---
  7. STORAGE & DISK - Score: 85/100

  Status: 🟢 HEALTHY

  Disk Usage:

  | Mount     | Size | Used | Available | Use% |
  |-----------|------|------|-----------|------|
  | /         | 97G  | 22G  | 76G       | 23%  |
  | /boot/efi | 105M | 6.1M | 99M       | 6%   |

  Inode Usage: 4% (healthy)

  Docker Storage Breakdown:

  | Type        | Size     | Reclaimable    |
  |-------------|----------|----------------|
  | Images      | 16.09 GB | 16.09 GB (99%) |
  | Containers  | 2 MB     | 0              |
  | Volumes     | 78 MB    | 0              |
  | Build Cache | 14.9 GB  | 14.15 GB       |

  Findings:

  | Severity | Issue                | Current State    | Recommendation      |
  |----------|----------------------|------------------|---------------------|
  | CRITICAL | Docker build cache   | 14.9GB wasted    | Prune immediately   |
  | WARNING  | Unused Docker images | 16GB reclaimable | Prune unused images |
  | INFO     | Log sizes healthy    | Max 41MB journal | ✓ Good              |

  Remediation:
  # Prune Docker build cache (saves ~14GB)
  docker builder prune -f

  # Prune unused images
  docker image prune -a -f

  # Full cleanup (use carefully)
  docker system prune -a -f --volumes

  ---
  8. NETWORK & CONNECTIVITY - Score: 90/100

  Status: 🟢 HEALTHY

  SSL Certificate:
  - Valid from: Nov 9, 2025
  - Expires: Feb 8, 2026 (62 days remaining) ✓

  External Endpoints:
  - Website: 200 ✓
  - Dashboard: 200 ✓
  - API Health: Responding ✓

  Network Stats (eth0):
  - RX: 2.1 GB received
  - TX: 273 MB sent
  - No errors ✓

  DNS: Using systemd-resolved (127.0.0.53) ✓

  Findings:

  | Severity | Issue                      | Current State | Recommendation                          |
  |----------|----------------------------|---------------|-----------------------------------------|
  | INFO     | SSL expires in ~62 days    | Feb 8, 2026   | Monitor renewal (likely auto via Caddy) |
  | INFO     | HTTP/2 disabled on port 80 | TLS required  | Normal behavior                         |

  ---
  9. BACKUP & DISASTER RECOVERY - Score: 55/100

  Status: 🔴 CRITICAL

  Current State:
  - Backup script exists: /opt/carboncraft/scripts/backup.sh
  - Latest backup: db_20251207_101532.sql.gz (16KB)
  - Retention: 7 days (configured)

  Findings:

  | Severity | Issue                    | Current State         | Recommendation         |
  |----------|--------------------------|-----------------------|------------------------|
  | CRITICAL | No automated backup cron | Manual execution only | Add cron job           |
  | CRITICAL | No offsite backup        | Local only            | Add S3/cloud backup    |
  | WARNING  | Only database backed up  | No files/configs      | Add config backup      |
  | WARNING  | No recovery testing      | Unknown               | Test restore procedure |

  Remediation:
  # Add automated daily backup (as root)
  sudo crontab -e
  # Add: 0 3 * * * /opt/carboncraft/scripts/backup.sh >> /var/log/carboncraft-backup.log 2>&1

  # Enhanced backup script with S3 upload (example)
  cat << 'EOF' > /opt/carboncraft/scripts/backup.sh
  #!/bin/bash
  BACKUP_DIR="/opt/carboncraft/backups"
  TIMESTAMP=$(date +%Y%m%d_%H%M%S)

  # Database backup
  docker exec carboncraft_postgres pg_dump -U carboncraft carboncraft_db | gzip >
  ${BACKUP_DIR}/db_${TIMESTAMP}.sql.gz

  # Config backup
  tar -czf ${BACKUP_DIR}/config_${TIMESTAMP}.tar.gz /opt/carboncraft/.env /opt/carboncraft/docker-compose.yml
  2>/dev/null

  # Upload to S3 (uncomment when configured)
  # aws s3 cp ${BACKUP_DIR}/db_${TIMESTAMP}.sql.gz s3://your-bucket/backups/

  # Cleanup old local backups
  find ${BACKUP_DIR} -name "*.gz" -mtime +7 -delete
  EOF
  chmod +x /opt/carboncraft/scripts/backup.sh

  ---
  10. LOGGING & MONITORING - Score: 45/100

  Status: 🔴 CRITICAL

  Current State:
  - Docker daemon: Log rotation configured (10MB x 3 files) ✓
  - Only 1/6 containers have explicit log config
  - No monitoring stack (Prometheus/Grafana/Uptime Kuma)
  - No alerting configured

  Findings:

  | Severity | Issue                     | Current State                    | Recommendation                 |
  |----------|---------------------------|----------------------------------|--------------------------------|
  | CRITICAL | No monitoring stack       | None installed                   | Install Uptime Kuma or similar |
  | CRITICAL | No alerting               | No notifications                 | Configure alerts               |
  | WARNING  | Inconsistent log config   | Only website has explicit limits | Add to all containers          |
  | INFO     | Daemon-level log rotation | Working                          | ✓ Good fallback                |

  Remediation:
  # Add Uptime Kuma for monitoring (quick setup)
  docker run -d \
    --name uptime-kuma \
    --restart unless-stopped \
    -p 3001:3001 \
    -v uptime-kuma:/app/data \
    louislam/uptime-kuma:1

  # Add logging config to docker-compose.yml for each service:
  # logging:
  #   driver: "json-file"
  #   options:
  #     max-size: "10m"
  #     max-file: "3"

  ---
  11. PERFORMANCE ANALYSIS - Score: 75/100

  Status: 🟡 WARNING

  Current Resource Usage:

  | Metric       | Value              | Status           |
  |--------------|--------------------|------------------|
  | CPU          | 21% user, idle 79% | ✓ OK             |
  | Memory       | 4.1GB / 12GB (34%) | ✓ OK             |
  | Swap         | 0 / 0              | ⚠ No safety net  |
  | Load Average | 1.89 / 2.21 / 2.32 | ✓ OK for 6 cores |

  Top Consumers (audit time):
  - Claude processes: ~60% CPU, ~4% memory each (expected during audit)
  - Node.js (Cursor): ~2% CPU, ~4% memory
  - Docker/containerd: ~4% CPU, ~2% memory

  Findings:

  | Severity | Issue                               | Current State   | Recommendation            |
  |----------|-------------------------------------|-----------------|---------------------------|
  | WARNING  | No swap configured                  | 0B              | Add 2-4GB swap            |
  | WARNING  | No memory limits on most containers | Could cause OOM | Set resource limits       |
  | INFO     | Backend using most container memory | 492MB           | Normal for Python/FastAPI |

  ---
  12. DOCKER COMPOSE CONFIGURATION - Score: 70/100

  Status: 🟡 WARNING

  Note: docker-compose.yml has restrictive permissions (600, root only) - reviewed via docker inspect

  Configuration Analysis:

  | Feature           | Status                  |
  |-------------------|-------------------------|
  | Restart policies  | ✓ unless-stopped (all)  |
  | Healthchecks      | ⚠ 5/6 configured        |
  | Memory limits     | ⚠ 1/6 configured        |
  | Non-root users    | ⚠ 2/6 configured        |
  | Network isolation | ✓ Custom bridge network |
  | Volume mounts     | ✓ Properly configured   |
  | Log rotation      | ⚠ 1/6 configured        |

  Findings:

  | Severity | Issue                     | Current State  | Recommendation             |
  |----------|---------------------------|----------------|----------------------------|
  | WARNING  | Missing Caddy healthcheck | None           | Add wget-based healthcheck |
  | WARNING  | Missing memory limits     | 5/6 containers | Add limits to all          |
  | WARNING  | Inconsistent log config   | Only website   | Apply to all containers    |
  | INFO     | Good restart policies     | unless-stopped | ✓ Appropriate              |

  ---
  PRIORITIZED ACTION PLAN

  1. CRITICAL (Fix Immediately)

  | #   | Issue                             | Command
                                           |
  |-----|-----------------------------------|---------------------------------------------------------------------
  -----------------------------------------|
  | 1   | Docker build cache bloat (14.9GB) | docker builder prune -f
                                           |
  | 2   | Disable root SSH login            | sudo sed -i 's/^PermitRootLogin yes/PermitRootLogin no/' 
  /etc/ssh/sshd_config && sudo systemctl restart sshd |
  | 3   | Setup automated backups           | Add cron job: 0 3 * * * /opt/carboncraft/scripts/backup.sh
                                           |

  2. HIGH (Fix This Week)

  | #   | Issue                           | Action                        |
  |-----|---------------------------------|-------------------------------|
  | 4   | No monitoring/alerting          | Deploy Uptime Kuma or similar |
  | 5   | Add swap space                  | Create 4GB swapfile           |
  | 6   | Add memory limits to containers | Update docker-compose.yml     |
  | 7   | Offsite backup solution         | Configure S3 or similar       |

  3. MEDIUM (Fix This Month)

  | #   | Issue                       | Action                                  |
  |-----|-----------------------------|-----------------------------------------|
  | 8   | Add Caddy healthcheck       | Update docker-compose.yml               |
  | 9   | Consistent log rotation     | Add logging config to all services      |
  | 10  | Run containers as non-root  | Update Dockerfiles/compose              |
  | 11  | Prune unused Docker images  | docker image prune -a -f                |
  | 12  | Clean Caddy config warnings | Remove unnecessary header_up directives |

  4. LOW (Nice to Have)

  | #   | Issue                             | Action                                              |
  |-----|-----------------------------------|-----------------------------------------------------|
  | 13  | Change SSH port                   | Optional security hardening                         |
  | 14  | Add SSH MaxAuthTries              | echo "MaxAuthTries 3" >> /etc/ssh/sshd_config       |
  | 15  | Reduce PostgreSQL max_connections | Lower from 200 to 50                                |
  | 16  | Format Caddyfile                  | docker exec carboncraft_caddy caddy fmt --overwrite |

  ---
  RESOURCE OPTIMIZATION RECOMMENDATIONS

  Memory Allocation (12GB Total)

  | Service     | Current   | Recommended Limit | Reservation |
  |-------------|-----------|-------------------|-------------|
  | PostgreSQL  | Unlimited | 2GB               | 512MB       |
  | Backend     | Unlimited | 2GB               | 512MB       |
  | Website     | 1.5GB     | 1.5GB             | 512MB       |
  | Redis       | Unlimited | 512MB             | 128MB       |
  | Caddy       | Unlimited | 256MB             | 64MB        |
  | Dashboard   | Unlimited | 256MB             | 64MB        |
  | System/Swap | -         | 4GB               | -           |

  Storage Cleanup Opportunities

  | Action                   | Space Saved |
  |--------------------------|-------------|
  | Docker build cache prune | ~14GB       |
  | Unused image prune       | ~16GB       |
  | Total Potential          | ~30GB       |

  ---
  COMPARISON WITH INDUSTRY BEST PRACTICES

  CIS Docker Benchmark Compliance

  | Check               | Status                      |
  |---------------------|-----------------------------|
  | Host configuration  | ⚠ Needs swap                |
  | Docker daemon       | ✓ Log rotation configured   |
  | Container images    | ✓ Using Alpine-based images |
  | Container runtime   | ⚠ Some run as root          |
  | Security operations | ⚠ No monitoring             |

  Production Readiness Checklist

  | Requirement             | Status               |
  |-------------------------|----------------------|
  | All services healthy    | ✓                    |
  | Healthchecks configured | ⚠ 5/6                |
  | Memory limits set       | ⚠ 1/6                |
  | Automated backups       | ✗                    |
  | Offsite backups         | ✗                    |
  | Monitoring & Alerts     | ✗                    |
  | Log aggregation         | ⚠ Basic              |
  | SSL/TLS                 | ✓                    |
  | Firewall                | ✓                    |
  | SSH hardened            | ⚠ Root login enabled |

  ---
  FINAL SCORES BY CATEGORY

  | Section                   | Score  | Status      |
  |---------------------------|--------|-------------|
  | 1. System Overview        | 88/100 | 🟢 HEALTHY  |
  | 2. Security               | 72/100 | 🟡 WARNING  |
  | 3. Docker Infrastructure  | 82/100 | 🟢 HEALTHY  |
  | 4. Application Health     | 92/100 | 🟢 HEALTHY  |
  | 5. Database Health        | 85/100 | 🟢 HEALTHY  |
  | 6. Redis Health           | 95/100 | 🟢 HEALTHY  |
  | 7. Storage & Disk         | 85/100 | 🟢 HEALTHY  |
  | 8. Network & Connectivity | 90/100 | 🟢 HEALTHY  |
  | 9. Backup & DR            | 55/100 | 🔴 CRITICAL |
  | 10. Logging & Monitoring  | 45/100 | 🔴 CRITICAL |
  | 11. Performance           | 75/100 | 🟡 WARNING  |
  | 12. Docker Compose Config | 70/100 | 🟡 WARNING  |
  | OVERALL                   | 78/100 | 🟡 WARNING  |

  ---
  Summary: The infrastructure is functional and applications are healthy, but lacks critical production
  safeguards: automated backups, monitoring/alerting, and complete resource limits. Addressing the 3 critical
  issues (build cache cleanup, SSH hardening, backup automation) should be immediate priorities. The target of
  90+/100 is achievable by implementing the HIGH priority items within a week.

● The comprehensive infrastructure audit is complete. Key takeaways:

  Current Score: 78/100 (up from previous 62/100)

  Top 3 Immediate Actions:
  1. Run docker builder prune -f to reclaim 14.9GB
  2. Disable root SSH login
  3. Set up automated backup cron job

  To reach 90+/100, prioritize:
  - Deploy monitoring (Uptime Kuma)
  - Add swap space (4GB)
  - Set memory limits on all containers
  - Configure offsite backups