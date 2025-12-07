#!/bin/bash
docker exec carboncraft_postgres pg_dump -U carboncraft carboncraft_db | gzip > /opt/carboncraft/backups/db_$(date +%Y%m%d_%H%M%S).sql.gz
find /opt/carboncraft/backups -name "*.gz" -mtime +7 -delete
