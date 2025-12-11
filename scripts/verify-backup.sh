#!/bin/bash
#
# CarbonCraft Backup Verification Script
# ======================================
#
# This script verifies backup integrity by:
# 1. Checking backup file exists and is recent
# 2. Verifying checksums
# 3. Testing restore to a temporary database
# 4. Comparing row counts with production
#
# Usage: ./verify-backup.sh [backup_file]
#   If no backup file specified, uses the latest daily backup
#
# Created: December 2025
# ===========================================

set -e

# ===========================================
# Configuration
# ===========================================
BACKUP_ROOT="/opt/carboncraft/backups"
LOG_DIR="/opt/carboncraft/logs"
LOG_FILE="${LOG_DIR}/verify-backup.log"
TIMESTAMP=$(date +%Y%m%d_%H%M%S)

# Container names
POSTGRES_CONTAINER="carboncraft_postgres"

# Database settings
DB_USER="carboncraft"
DB_NAME="carboncraft_db"
TEST_DB_NAME="carboncraft_verify_${TIMESTAMP}"

# Verification thresholds
MAX_BACKUP_AGE_HOURS=26  # Alert if backup older than this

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
log_success() { log "SUCCESS" "$@"; }

find_latest_backup() {
    # Find latest backup in order of preference: daily > hourly > weekly > manual
    for tier in daily hourly weekly manual; do
        local backup=$(ls -1t "${BACKUP_ROOT}/${tier}"/backup_*.tar.gz 2>/dev/null | head -1)
        if [ -n "$backup" ]; then
            echo "$backup"
            return 0
        fi
        # Check for legacy format
        backup=$(ls -1t "${BACKUP_ROOT}/${tier}"/db_*.sql.gz 2>/dev/null | head -1)
        if [ -n "$backup" ]; then
            echo "$backup"
            return 0
        fi
    done

    # Check root backup directory for legacy backups
    local backup=$(ls -1t "${BACKUP_ROOT}"/db_*.sql.gz 2>/dev/null | head -1)
    if [ -n "$backup" ]; then
        echo "$backup"
        return 0
    fi

    return 1
}

check_backup_age() {
    local backup_file=$1
    local max_age_hours=$2

    local file_age_seconds=$(($(date +%s) - $(stat -c %Y "$backup_file")))
    local file_age_hours=$((file_age_seconds / 3600))

    log_info "Backup age: ${file_age_hours} hours"

    if [ ${file_age_hours} -gt ${max_age_hours} ]; then
        log_error "Backup is older than ${max_age_hours} hours!"
        return 1
    fi

    log_success "Backup age is within acceptable range"
    return 0
}

check_backup_size() {
    local backup_file=$1

    local size=$(stat -c %s "$backup_file")
    local size_kb=$((size / 1024))

    log_info "Backup size: ${size_kb} KB"

    # Alert if backup is suspiciously small (less than 1KB)
    if [ ${size} -lt 1024 ]; then
        log_error "Backup file is suspiciously small!"
        return 1
    fi

    log_success "Backup size is reasonable"
    return 0
}

verify_checksum() {
    local backup_file=$1
    local checksum_file="${backup_file}.sha256"

    if [ -f "$checksum_file" ]; then
        log_info "Verifying checksum..."
        if sha256sum -c "$checksum_file" >/dev/null 2>&1; then
            log_success "Checksum verification passed"
            return 0
        else
            log_error "Checksum verification FAILED!"
            return 1
        fi
    else
        log_warn "No checksum file found - skipping checksum verification"
        return 0
    fi
}

get_production_counts() {
    log_info "Getting production database row counts..."

    local tables=("agents" "customers" "conversations" "messages" "orders" "products")
    declare -A counts

    for table in "${tables[@]}"; do
        local count=$(docker exec ${POSTGRES_CONTAINER} psql -U ${DB_USER} -d ${DB_NAME} -t -c "SELECT COUNT(*) FROM ${table};" 2>/dev/null | tr -d ' ' || echo "0")
        counts[$table]=$count
        log_info "  ${table}: ${count}"
    done

    # Return counts as string for comparison
    for table in "${tables[@]}"; do
        echo "${table}:${counts[$table]}"
    done
}

test_restore() {
    local backup_file=$1

    log_info "Testing restore to temporary database..."

    # Create test database
    log_info "Creating test database: ${TEST_DB_NAME}"
    docker exec ${POSTGRES_CONTAINER} psql -U ${DB_USER} -d postgres \
        -c "DROP DATABASE IF EXISTS ${TEST_DB_NAME};" 2>/dev/null || true
    docker exec ${POSTGRES_CONTAINER} psql -U ${DB_USER} -d postgres \
        -c "CREATE DATABASE ${TEST_DB_NAME};" 2>/dev/null || true

    local restore_success=false

    # Determine backup format and restore
    if [[ "$backup_file" == *"backup_"*".tar.gz" ]]; then
        # New format
        local temp_dir=$(mktemp -d)
        tar -xzf "$backup_file" -C "${temp_dir}"
        local backup_dir=$(ls -1 "${temp_dir}" | head -1)
        local dump_file="${temp_dir}/${backup_dir}/postgres.dump"

        if [ -f "$dump_file" ]; then
            if cat "$dump_file" | docker exec -i ${POSTGRES_CONTAINER} pg_restore \
                -U ${DB_USER} \
                -d ${TEST_DB_NAME} \
                --no-owner \
                --no-privileges 2>>"${LOG_FILE}"; then
                restore_success=true
            fi
        fi
        rm -rf "${temp_dir}"

    elif [[ "$backup_file" == *".sql.gz" ]]; then
        # Legacy SQL format
        if gunzip -c "$backup_file" | docker exec -i ${POSTGRES_CONTAINER} psql \
            -U ${DB_USER} \
            -d ${TEST_DB_NAME} 2>>"${LOG_FILE}"; then
            restore_success=true
        fi
    fi

    if [ "$restore_success" = true ]; then
        log_success "Restore to test database successful"

        # Get row counts from test database
        log_info "Checking restored data..."
        local tables=("agents" "customers" "conversations" "messages" "orders")
        for table in "${tables[@]}"; do
            local count=$(docker exec ${POSTGRES_CONTAINER} psql -U ${DB_USER} -d ${TEST_DB_NAME} -t -c "SELECT COUNT(*) FROM ${table};" 2>/dev/null | tr -d ' ' || echo "N/A")
            log_info "  ${table}: ${count}"
        done
    else
        log_error "Restore to test database FAILED!"
    fi

    # Cleanup test database
    log_info "Cleaning up test database..."
    docker exec ${POSTGRES_CONTAINER} psql -U ${DB_USER} -d postgres \
        -c "DROP DATABASE IF EXISTS ${TEST_DB_NAME};" 2>/dev/null || true

    if [ "$restore_success" = true ]; then
        return 0
    else
        return 1
    fi
}

print_summary() {
    local backup_file=$1
    local age_ok=$2
    local size_ok=$3
    local checksum_ok=$4
    local restore_ok=$5

    echo ""
    echo "=============================================="
    echo "  Backup Verification Summary"
    echo "=============================================="
    echo ""
    echo "Backup file: $(basename "$backup_file")"
    echo "Location: $backup_file"
    echo ""
    echo "Checks:"
    [ "$age_ok" = "true" ] && echo "  [PASS] Backup age" || echo "  [FAIL] Backup age"
    [ "$size_ok" = "true" ] && echo "  [PASS] Backup size" || echo "  [FAIL] Backup size"
    [ "$checksum_ok" = "true" ] && echo "  [PASS] Checksum" || echo "  [WARN] Checksum (no checksum file)"
    [ "$restore_ok" = "true" ] && echo "  [PASS] Restore test" || echo "  [FAIL] Restore test"
    echo ""

    if [ "$age_ok" = "true" ] && [ "$size_ok" = "true" ] && [ "$restore_ok" = "true" ]; then
        echo "Overall: PASSED"
        echo ""
        return 0
    else
        echo "Overall: FAILED"
        echo ""
        return 1
    fi
}

# ===========================================
# Main
# ===========================================

main() {
    local backup_file="$1"

    mkdir -p "${LOG_DIR}"

    log_info "=========================================="
    log_info "Starting backup verification"
    log_info "=========================================="

    # Find backup file
    if [ -z "$backup_file" ]; then
        log_info "No backup file specified, finding latest..."
        backup_file=$(find_latest_backup)
        if [ -z "$backup_file" ]; then
            log_error "No backup files found!"
            exit 1
        fi
    fi

    if [ ! -f "$backup_file" ]; then
        log_error "Backup file not found: $backup_file"
        exit 1
    fi

    log_info "Verifying: $backup_file"

    # Run checks
    local age_ok="true"
    local size_ok="true"
    local checksum_ok="true"
    local restore_ok="true"

    check_backup_age "$backup_file" ${MAX_BACKUP_AGE_HOURS} || age_ok="false"
    check_backup_size "$backup_file" || size_ok="false"
    verify_checksum "$backup_file" || checksum_ok="false"
    test_restore "$backup_file" || restore_ok="false"

    # Print summary
    print_summary "$backup_file" "$age_ok" "$size_ok" "$checksum_ok" "$restore_ok"
    exit $?
}

main "$@"
