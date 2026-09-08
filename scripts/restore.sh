#!/bin/bash
#
# CarbonCraft Restore Script
# ==========================
#
# Usage: ./restore.sh <backup_file> [--db-only] [--no-confirm]
#
# Options:
#   --db-only     Only restore the database (skip Redis, uploads, config)
#   --no-confirm  Skip confirmation prompts (use with caution!)
#
# Supported backup formats:
#   - New format: backup_YYYYMMDD_HHMMSS.tar.gz (contains postgres.dump, redis.rdb, etc.)
#   - Legacy format: db_YYYYMMDD_HHMMSS.sql.gz (PostgreSQL SQL dump)
#
# Examples:
#   ./restore.sh /opt/carboncraft/backups/daily/backup_20251210_020000.tar.gz
#   ./restore.sh /opt/carboncraft/backups/manual/db_20251210_020001.sql.gz --db-only
#
# Created: December 2025
# ===========================================

set -e

# ===========================================
# Configuration
# ===========================================
LOG_DIR="/opt/carboncraft/logs"
LOG_FILE="${LOG_DIR}/restore.log"
TIMESTAMP=$(date +%Y%m%d_%H%M%S)

# Container names
POSTGRES_CONTAINER="carboncraft_postgres"
REDIS_CONTAINER="carboncraft_redis"
BACKEND_CONTAINER="carboncraft_backend"

# Database settings
DB_USER="carboncraft"
DB_NAME="carboncraft_db"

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

print_header() {
    echo ""
    echo "=============================================="
    echo "  CarbonCraft Database Restore"
    echo "=============================================="
    echo ""
}

check_file() {
    local file=$1
    if [ ! -f "$file" ]; then
        log_error "Backup file not found: $file"
        exit 1
    fi
    log_info "Backup file: $file"
    log_info "File size: $(du -h "$file" | cut -f1)"
}

detect_format() {
    local file=$1
    if [[ "$file" == *"backup_"*".tar.gz" ]]; then
        echo "new"
    elif [[ "$file" == *".sql.gz" ]]; then
        echo "legacy-sql"
    elif [[ "$file" == *".dump" ]]; then
        echo "custom"
    else
        echo "unknown"
    fi
}

stop_backend() {
    log_info "Stopping backend service..."
    docker compose -f /opt/carboncraft/docker-compose.yml stop backend 2>/dev/null || true
    sleep 2
}

start_backend() {
    log_info "Starting backend service..."
    docker compose -f /opt/carboncraft/docker-compose.yml start backend 2>/dev/null || true
}

restore_postgres_custom() {
    local dump_file=$1
    log_info "Restoring PostgreSQL from custom format dump..."

    # Drop and recreate database
    log_info "Dropping existing database..."
    docker exec ${POSTGRES_CONTAINER} psql -U ${DB_USER} -d postgres \
        -c "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = '${DB_NAME}' AND pid <> pg_backend_pid();" 2>/dev/null || true
    docker exec ${POSTGRES_CONTAINER} psql -U ${DB_USER} -d postgres \
        -c "DROP DATABASE IF EXISTS ${DB_NAME};" 2>/dev/null || true
    docker exec ${POSTGRES_CONTAINER} psql -U ${DB_USER} -d postgres \
        -c "CREATE DATABASE ${DB_NAME};" 2>/dev/null || true

    # Restore using pg_restore
    log_info "Restoring database..."
    if cat "$dump_file" | docker exec -i ${POSTGRES_CONTAINER} pg_restore \
        -U ${DB_USER} \
        -d ${DB_NAME} \
        --verbose \
        --no-owner \
        --no-privileges 2>>"${LOG_FILE}"; then
        log_info "PostgreSQL restore completed successfully"
        return 0
    else
        log_warn "pg_restore completed with warnings (this is often normal)"
        return 0
    fi
}

restore_postgres_sql() {
    local sql_file=$1
    log_info "Restoring PostgreSQL from SQL dump..."

    # Drop and recreate database
    log_info "Dropping existing database..."
    docker exec ${POSTGRES_CONTAINER} psql -U ${DB_USER} -d postgres \
        -c "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = '${DB_NAME}' AND pid <> pg_backend_pid();" 2>/dev/null || true
    docker exec ${POSTGRES_CONTAINER} psql -U ${DB_USER} -d postgres \
        -c "DROP DATABASE IF EXISTS ${DB_NAME};" 2>/dev/null || true
    docker exec ${POSTGRES_CONTAINER} psql -U ${DB_USER} -d postgres \
        -c "CREATE DATABASE ${DB_NAME};" 2>/dev/null || true

    # Restore using psql
    log_info "Restoring database..."
    if gunzip -c "$sql_file" | docker exec -i ${POSTGRES_CONTAINER} psql \
        -U ${DB_USER} \
        -d ${DB_NAME} 2>>"${LOG_FILE}"; then
        log_info "PostgreSQL restore completed successfully"
        return 0
    else
        log_warn "psql restore completed with warnings"
        return 0
    fi
}

restore_redis() {
    local rdb_file=$1
    log_info "Restoring Redis..."

    if [ -f "$rdb_file" ]; then
        # Stop Redis, copy dump, restart
        docker exec ${REDIS_CONTAINER} redis-cli SHUTDOWN NOSAVE 2>/dev/null || true
        sleep 2

        # Copy RDB file to Redis data directory
        docker cp "$rdb_file" ${REDIS_CONTAINER}:/data/dump.rdb 2>/dev/null || true

        # Restart Redis container
        docker restart ${REDIS_CONTAINER} 2>/dev/null || true
        sleep 3

        log_info "Redis restore completed"
    else
        log_warn "Redis RDB file not found - skipping"
    fi
}

restore_uploads() {
    local uploads_file=$1
    local uploads_volume="/var/lib/docker/volumes/carboncraft_uploads/_data"

    log_info "Restoring uploads..."

    if [ -f "$uploads_file" ]; then
        mkdir -p "${uploads_volume}"
        if tar -xzf "$uploads_file" -C "${uploads_volume}" 2>>"${LOG_FILE}"; then
            log_info "Uploads restore completed"
        else
            log_warn "Uploads restore had issues"
        fi
    else
        log_warn "Uploads archive not found - skipping"
    fi
}

restore_config() {
    local config_file=$1
    log_info "Restoring configuration..."

    if [ -f "$config_file" ]; then
        local temp_dir=$(mktemp -d)
        tar -xzf "$config_file" -C "${temp_dir}" 2>/dev/null || true

        # Restore each config file with backup
        if [ -f "${temp_dir}/.env" ]; then
            cp /opt/carboncraft/.env "/opt/carboncraft/.env.backup_${TIMESTAMP}" 2>/dev/null || true
            cp "${temp_dir}/.env" /opt/carboncraft/.env
            log_info "Restored .env (old version backed up)"
        fi

        if [ -f "${temp_dir}/Caddyfile" ]; then
            cp /opt/carboncraft/config/Caddyfile "/opt/carboncraft/config/Caddyfile.backup_${TIMESTAMP}" 2>/dev/null || true
            cp "${temp_dir}/Caddyfile" /opt/carboncraft/config/Caddyfile
            log_info "Restored Caddyfile (old version backed up)"
        fi

        rm -rf "${temp_dir}"
        log_info "Configuration restore completed"
    else
        log_warn "Config archive not found - skipping"
    fi
}

verify_restore() {
    log_info "Verifying restore..."

    # Check database connectivity
    if docker exec ${POSTGRES_CONTAINER} psql -U ${DB_USER} -d ${DB_NAME} -c "SELECT 1;" >/dev/null 2>&1; then
        log_info "Database connectivity: OK"
    else
        log_error "Database connectivity: FAILED"
        return 1
    fi

    # Get row counts
    local tables=("agents" "customers" "conversations" "messages" "orders")
    echo ""
    echo "Table row counts:"
    for table in "${tables[@]}"; do
        local count=$(docker exec ${POSTGRES_CONTAINER} psql -U ${DB_USER} -d ${DB_NAME} -t -c "SELECT COUNT(*) FROM ${table};" 2>/dev/null | tr -d ' ' || echo "N/A")
        echo "  ${table}: ${count}"
    done
    echo ""

    return 0
}

print_usage() {
    echo "Usage: $0 <backup_file> [options]"
    echo ""
    echo "Options:"
    echo "  --db-only     Only restore the database"
    echo "  --no-confirm  Skip confirmation prompts"
    echo ""
    echo "Examples:"
    echo "  $0 /opt/carboncraft/backups/daily/backup_20251210_020000.tar.gz"
    echo "  $0 /opt/carboncraft/backups/manual/db_20251210_020001.sql.gz --db-only"
    echo ""
    echo "Available backups:"
    echo ""
    for tier in daily hourly weekly manual; do
        if [ -d "/opt/carboncraft/backups/${tier}" ]; then
            local count=$(ls -1 /opt/carboncraft/backups/${tier}/*.tar.gz /opt/carboncraft/backups/${tier}/*.sql.gz 2>/dev/null | wc -l)
            if [ "$count" -gt 0 ]; then
                echo "  ${tier}/:"
                ls -1t /opt/carboncraft/backups/${tier}/*.tar.gz /opt/carboncraft/backups/${tier}/*.sql.gz 2>/dev/null | head -3 | while read f; do
                    echo "    $(basename $f) ($(du -h "$f" | cut -f1))"
                done
            fi
        fi
    done
    echo ""
}

# ===========================================
# Main
# ===========================================

main() {
    local backup_file=""
    local db_only=false
    local no_confirm=false

    # Parse arguments
    while [[ $# -gt 0 ]]; do
        case $1 in
            --db-only)
                db_only=true
                shift
                ;;
            --no-confirm)
                no_confirm=true
                shift
                ;;
            --help|-h)
                print_usage
                exit 0
                ;;
            *)
                if [ -z "$backup_file" ]; then
                    backup_file=$1
                fi
                shift
                ;;
        esac
    done

    # Check if backup file provided
    if [ -z "$backup_file" ]; then
        print_usage
        exit 1
    fi

    print_header
    mkdir -p "${LOG_DIR}"

    log_info "=========================================="
    log_info "Starting restore process"
    log_info "=========================================="

    check_file "$backup_file"

    local format=$(detect_format "$backup_file")
    log_info "Detected format: $format"

    # Confirmation
    if [ "$no_confirm" != "true" ]; then
        echo ""
        echo "WARNING: This will REPLACE the current database!"
        echo ""
        read -p "Are you sure you want to continue? (yes/no): " confirm
        if [ "$confirm" != "yes" ]; then
            echo "Aborted."
            exit 0
        fi
    fi

    # Stop backend before restore
    stop_backend

    case $format in
        "new")
            # Extract new format backup
            local temp_dir=$(mktemp -d)
            log_info "Extracting backup archive..."
            tar -xzf "$backup_file" -C "${temp_dir}"

            # Find the backup directory (it's the first directory inside)
            local backup_dir=$(ls -1 "${temp_dir}" | head -1)
            local extract_path="${temp_dir}/${backup_dir}"

            # Verify checksums if available
            if [ -f "${extract_path}/checksums.sha256" ]; then
                log_info "Verifying checksums..."
                (cd "${extract_path}" && sha256sum -c checksums.sha256 2>/dev/null) || log_warn "Checksum verification failed for some files"
            fi

            # Restore PostgreSQL
            if [ -f "${extract_path}/postgres.dump" ]; then
                restore_postgres_custom "${extract_path}/postgres.dump"
            else
                log_error "PostgreSQL dump not found in backup!"
                exit 1
            fi

            # Restore other components if not db-only.
            # Explicit if/then, not `[ -f x ] && cmd`: under `set -e` an AND-list
            # whose test fails returns 1, and if it lands as the last statement of
            # a block the shell aborts mid-restore. hourly/daily archives legitimately
            # carry no uploads.tar.gz (see backup.sh INCLUDE_UPLOADS), so a missing
            # component must be a normal, logged outcome - never a failure.
            if [ "$db_only" != "true" ]; then
                if [ -f "${extract_path}/redis.rdb" ]; then
                    restore_redis "${extract_path}/redis.rdb"
                else
                    log_info "No redis.rdb in this archive - skipping Redis"
                fi

                if [ -f "${extract_path}/uploads.tar.gz" ]; then
                    restore_uploads "${extract_path}/uploads.tar.gz"
                else
                    log_warn "No uploads.tar.gz in this archive (hourly/daily are DB-only) - uploads NOT restored; use the latest weekly or monthly archive to recover files"
                fi

                if [ -f "${extract_path}/config.tar.gz" ]; then
                    restore_config "${extract_path}/config.tar.gz"
                else
                    log_info "No config.tar.gz in this archive - skipping config"
                fi
            fi

            rm -rf "${temp_dir}"
            ;;

        "legacy-sql")
            restore_postgres_sql "$backup_file"
            ;;

        "custom")
            restore_postgres_custom "$backup_file"
            ;;

        *)
            log_error "Unknown backup format!"
            exit 1
            ;;
    esac

    # Start backend
    start_backend

    # Verify
    sleep 3
    verify_restore

    echo ""
    echo "=============================================="
    echo "  Restore Complete!"
    echo "=============================================="
    echo ""
    log_info "Restore completed successfully!"
}

main "$@"
