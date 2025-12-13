#!/bin/bash
#
# CarbonCraft Comprehensive Backup Script
# ========================================
#
# Usage: ./backup.sh [tier]
#   tier: hourly, daily, weekly, monthly, manual (default: manual)
#
# Features:
#   - Multi-tier backup support with different retention policies
#   - PostgreSQL database backup (custom format for faster restore)
#   - Redis snapshot backup
#   - Uploads directory backup
#   - Configuration files backup
#   - SHA256 checksums for integrity verification
#   - Comprehensive logging
#
# Retention Policy:
#   - hourly:  24 backups (1 day)
#   - daily:   7 backups (1 week)
#   - weekly:  4 backups (1 month)
#   - monthly: 3 backups (3 months)
#   - manual:  10 backups
#
# Created: December 2025
# ===========================================

set -e  # Exit on any error

# ===========================================
# Configuration
# ===========================================
BACKUP_ROOT="/opt/carboncraft/backups"
LOG_DIR="/opt/carboncraft/logs"
LOG_FILE="${LOG_DIR}/backup.log"
TIMESTAMP=$(date +%Y%m%d_%H%M%S)
DATE_ONLY=$(date +%Y%m%d)

# Container names
POSTGRES_CONTAINER="carboncraft_postgres"
REDIS_CONTAINER="carboncraft_redis"

# Database settings
DB_USER="carboncraft"
DB_NAME="carboncraft_db"

# Retention settings (number of backups to keep)
declare -A RETENTION=(
    ["hourly"]=24
    ["daily"]=7
    ["weekly"]=4
    ["monthly"]=3
    ["manual"]=10
)

# ===========================================
# Functions
# ===========================================

log() {
    local level=$1
    shift
    local message="$@"
    local timestamp=$(date '+%Y-%m-%d %H:%M:%S')
    echo "[${timestamp}] [${level}] ${message}" | tee -a "${LOG_FILE}"
}

log_info() { log "INFO" "$@"; }
log_warn() { log "WARN" "$@"; }
log_error() { log "ERROR" "$@"; }

ensure_directories() {
    mkdir -p "${BACKUP_ROOT}/hourly"
    mkdir -p "${BACKUP_ROOT}/daily"
    mkdir -p "${BACKUP_ROOT}/weekly"
    mkdir -p "${BACKUP_ROOT}/monthly"
    mkdir -p "${BACKUP_ROOT}/manual"
    mkdir -p "${LOG_DIR}"
    chmod 750 "${BACKUP_ROOT}"
    chmod 750 "${BACKUP_ROOT}"/*
}

check_containers() {
    log_info "Checking container status..."

    if ! docker ps --format '{{.Names}}' | grep -q "^${POSTGRES_CONTAINER}$"; then
        log_error "PostgreSQL container '${POSTGRES_CONTAINER}' is not running!"
        return 1
    fi

    if ! docker ps --format '{{.Names}}' | grep -q "^${REDIS_CONTAINER}$"; then
        log_warn "Redis container '${REDIS_CONTAINER}' is not running - skipping Redis backup"
        return 0
    fi

    log_info "All required containers are running"
    return 0
}

backup_postgres() {
    local backup_file=$1
    log_info "Backing up PostgreSQL database..."

    # Use custom format for faster restore and better compression
    if docker exec ${POSTGRES_CONTAINER} pg_dump \
        -U ${DB_USER} \
        -d ${DB_NAME} \
        --format=custom \
        --compress=9 \
        --verbose 2>>"${LOG_FILE}" > "${backup_file}"; then

        local size=$(du -h "${backup_file}" | cut -f1)
        log_info "PostgreSQL backup complete: ${backup_file} (${size})"
        return 0
    else
        log_error "PostgreSQL backup FAILED!"
        return 1
    fi
}

backup_redis() {
    local backup_file=$1
    log_info "Backing up Redis..."

    # Trigger Redis background save
    docker exec ${REDIS_CONTAINER} redis-cli BGSAVE >/dev/null 2>&1 || true
    sleep 2  # Wait for save to complete

    # Copy the dump file
    if docker exec ${REDIS_CONTAINER} cat /data/dump.rdb > "${backup_file}" 2>/dev/null; then
        local size=$(du -h "${backup_file}" | cut -f1)
        log_info "Redis backup complete: ${backup_file} (${size})"
        return 0
    else
        log_warn "Redis backup skipped (no dump.rdb found or Redis not configured)"
        return 0
    fi
}

backup_uploads() {
    local backup_file=$1
    local uploads_volume="/var/lib/docker/volumes/carboncraft_uploads/_data"

    log_info "Backing up uploads directory..."

    if [ -d "${uploads_volume}" ]; then
        if tar -czf "${backup_file}" -C "${uploads_volume}" . 2>>"${LOG_FILE}"; then
            local size=$(du -h "${backup_file}" | cut -f1)
            log_info "Uploads backup complete: ${backup_file} (${size})"
            return 0
        else
            log_error "Uploads backup FAILED!"
            return 1
        fi
    else
        log_warn "Uploads volume not found at ${uploads_volume} - skipping"
        return 0
    fi
}

backup_config() {
    local backup_file=$1
    log_info "Backing up configuration files..."

    local temp_dir=$(mktemp -d)

    # Copy config files (sanitize .env for logs but keep original in backup)
    cp /opt/carboncraft/.env "${temp_dir}/.env" 2>/dev/null || true
    cp /opt/carboncraft/config/Caddyfile "${temp_dir}/Caddyfile" 2>/dev/null || true
    cp /opt/carboncraft/docker-compose.yml "${temp_dir}/docker-compose.yml" 2>/dev/null || true

    if tar -czf "${backup_file}" -C "${temp_dir}" . 2>>"${LOG_FILE}"; then
        local size=$(du -h "${backup_file}" | cut -f1)
        log_info "Config backup complete: ${backup_file} (${size})"
        rm -rf "${temp_dir}"
        return 0
    else
        log_error "Config backup FAILED!"
        rm -rf "${temp_dir}"
        return 1
    fi
}

backup_wal() {
    local backup_file=$1
    local wal_volume="/var/lib/docker/volumes/carboncraft_wal_archive/_data"

    log_info "Backing up WAL archives..."

    # Force a WAL switch to archive current WAL file
    docker exec ${POSTGRES_CONTAINER} psql -U ${DB_USER} -d ${DB_NAME} -c "SELECT pg_switch_wal();" >/dev/null 2>&1 || true
    sleep 1

    if [ -d "${wal_volume}" ]; then
        local wal_count=$(ls -1 "${wal_volume}" 2>/dev/null | wc -l)
        if [ "$wal_count" -gt 0 ]; then
            if tar -czf "${backup_file}" -C "${wal_volume}" . 2>>"${LOG_FILE}"; then
                local size=$(du -h "${backup_file}" | cut -f1)
                log_info "WAL backup complete: ${backup_file} (${size}, ${wal_count} files)"

                # Clean up old WAL files after successful backup (keep last 10)
                cleanup_wal_archives
                return 0
            else
                log_error "WAL backup FAILED!"
                return 1
            fi
        else
            log_info "No WAL files to backup yet"
            return 0
        fi
    else
        log_warn "WAL archive volume not found at ${wal_volume} - skipping"
        return 0
    fi
}

cleanup_wal_archives() {
    local wal_volume="/var/lib/docker/volumes/carboncraft_wal_archive/_data"
    local keep=10

    if [ -d "${wal_volume}" ]; then
        local count=$(ls -1 "${wal_volume}" 2>/dev/null | wc -l)
        if [ "$count" -gt "$keep" ]; then
            local to_delete=$((count - keep))
            log_info "Cleaning up old WAL files (keeping ${keep}, removing ${to_delete})..."
            ls -1t "${wal_volume}" 2>/dev/null | tail -n ${to_delete} | while read file; do
                rm -f "${wal_volume}/${file}"
            done
        fi
    fi
}

create_combined_backup() {
    local tier=$1
    local backup_dir="${BACKUP_ROOT}/${tier}"
    local backup_name="backup_${TIMESTAMP}"
    local temp_dir="${backup_dir}/${backup_name}"
    local final_archive="${backup_dir}/${backup_name}.tar.gz"

    log_info "Creating ${tier} backup: ${backup_name}"

    mkdir -p "${temp_dir}"

    # Backup each component
    local postgres_ok=false
    local redis_ok=false
    local uploads_ok=false
    local config_ok=false
    local wal_ok=false

    if backup_postgres "${temp_dir}/postgres.dump"; then
        postgres_ok=true
    fi

    if backup_redis "${temp_dir}/redis.rdb"; then
        redis_ok=true
    fi

    if backup_uploads "${temp_dir}/uploads.tar.gz"; then
        uploads_ok=true
    fi

    if backup_config "${temp_dir}/config.tar.gz"; then
        config_ok=true
    fi

    if backup_wal "${temp_dir}/wal.tar.gz"; then
        wal_ok=true
    fi

    # Create manifest file
    cat > "${temp_dir}/manifest.json" << EOF
{
    "version": "1.1",
    "timestamp": "${TIMESTAMP}",
    "tier": "${tier}",
    "hostname": "$(hostname)",
    "components": {
        "postgres": ${postgres_ok},
        "redis": ${redis_ok},
        "uploads": ${uploads_ok},
        "config": ${config_ok},
        "wal": ${wal_ok}
    }
}
EOF

    # Generate checksums
    log_info "Generating checksums..."
    (cd "${temp_dir}" && sha256sum * > checksums.sha256 2>/dev/null || true)

    # Create final archive
    log_info "Creating final archive..."
    if tar -czf "${final_archive}" -C "${backup_dir}" "${backup_name}"; then
        rm -rf "${temp_dir}"

        # Generate checksum for final archive
        sha256sum "${final_archive}" > "${final_archive}.sha256"

        local final_size=$(du -h "${final_archive}" | cut -f1)
        log_info "Backup archive created: ${final_archive} (${final_size})"

        # Update 'latest' symlink
        ln -sf "${final_archive}" "${backup_dir}/latest.tar.gz"
        ln -sf "${final_archive}.sha256" "${backup_dir}/latest.tar.gz.sha256"

        return 0
    else
        log_error "Failed to create final archive!"
        rm -rf "${temp_dir}"
        return 1
    fi
}

cleanup_old_backups() {
    local tier=$1
    local keep=${RETENTION[$tier]}
    local backup_dir="${BACKUP_ROOT}/${tier}"

    log_info "Cleaning up old ${tier} backups (keeping ${keep})..."

    # Count current backups
    local count=$(ls -1 "${backup_dir}"/backup_*.tar.gz 2>/dev/null | wc -l)

    if [ ${count} -gt ${keep} ]; then
        local to_delete=$((count - keep))
        log_info "Removing ${to_delete} old backup(s)..."

        # Delete oldest backups (excluding 'latest' symlinks)
        ls -1t "${backup_dir}"/backup_*.tar.gz 2>/dev/null | tail -n ${to_delete} | while read file; do
            log_info "Deleting: ${file}"
            rm -f "${file}" "${file}.sha256"
        done
    else
        log_info "No cleanup needed (${count}/${keep} backups)"
    fi
}

print_summary() {
    local tier=$1
    local backup_dir="${BACKUP_ROOT}/${tier}"

    echo ""
    echo "=========================================="
    echo "  Backup Summary"
    echo "=========================================="
    echo ""
    echo "Tier: ${tier}"
    echo "Location: ${backup_dir}"
    echo ""
    echo "Latest backups:"
    ls -lh "${backup_dir}"/backup_*.tar.gz 2>/dev/null | tail -5 | awk '{print "  " $9 " (" $5 ")"}'
    echo ""
    echo "Total backups: $(ls -1 "${backup_dir}"/backup_*.tar.gz 2>/dev/null | wc -l)"
    echo "Disk usage: $(du -sh "${backup_dir}" 2>/dev/null | cut -f1)"
    echo ""
}

# ===========================================
# Main
# ===========================================

main() {
    local tier="${1:-manual}"

    # Validate tier
    if [[ ! " hourly daily weekly monthly manual " =~ " ${tier} " ]]; then
        echo "Invalid tier: ${tier}"
        echo "Usage: $0 [hourly|daily|weekly|monthly|manual]"
        exit 1
    fi

    log_info "=========================================="
    log_info "Starting ${tier} backup"
    log_info "=========================================="

    ensure_directories

    if ! check_containers; then
        log_error "Container check failed - aborting backup"
        exit 1
    fi

    if create_combined_backup "${tier}"; then
        cleanup_old_backups "${tier}"
        print_summary "${tier}"
        log_info "Backup completed successfully!"
        # Sync to offsite storage (R2) after successful backup
        sync_to_offsite
        exit 0
    else
        log_error "Backup FAILED!"
        exit 1
    fi
}

# ===========================================
# Offsite Sync (Optional)
# ===========================================

sync_to_offsite() {
    local sync_script="/opt/carboncraft/scripts/backup-sync.sh"

    if [ -f "$sync_script" ] && [ -f "/root/.config/rclone/rclone.conf" ]; then
        if grep -q "\[r2\]" "/root/.config/rclone/rclone.conf" 2>/dev/null; then
            log_info "Syncing to offsite storage (R2)..."
            "$sync_script" 2>>"${LOG_FILE}" || log_warn "Offsite sync failed (non-critical)"
        fi
    fi
}

main "$@"
