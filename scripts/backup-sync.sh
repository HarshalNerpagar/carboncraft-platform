#!/bin/bash
#
# CarbonCraft Backup Sync to Cloudflare R2
# =========================================
#
# Syncs local backups to Cloudflare R2 for offsite disaster recovery.
#
# Usage: ./backup-sync.sh [--force]
#   --force  Sync even if R2 is not configured
#
# Prerequisites:
#   1. Create R2 bucket in Cloudflare dashboard
#   2. Create R2 API token with read/write access
#   3. Run: rclone config (see instructions below)
#
# Created: December 2025
# ===========================================

set -e

# Count of tiers that failed to sync; main() reports on this instead of always
# claiming success.
SYNC_FAILURES=0

# ===========================================
# Configuration
# ===========================================
BACKUP_ROOT="/opt/carboncraft/backups"
LOG_DIR="/opt/carboncraft/logs"
LOG_FILE="${LOG_DIR}/backup-sync.log"
# Check multiple config locations
if [ -f "/root/.config/rclone/rclone.conf" ]; then
    RCLONE_CONFIG="/root/.config/rclone/rclone.conf"
elif [ -f "/home/deploy/.config/rclone/rclone.conf" ]; then
    RCLONE_CONFIG="/home/deploy/.config/rclone/rclone.conf"
elif [ -f "$HOME/.config/rclone/rclone.conf" ]; then
    RCLONE_CONFIG="$HOME/.config/rclone/rclone.conf"
else
    RCLONE_CONFIG=""
fi

# R2 remote name (configured in rclone)
R2_REMOTE="r2"
R2_BUCKET="carboncraft-backups"

# R2 Retention Policy (optimized for 10GB limit)
# Skip hourly - too many files, not needed for DR (use local for quick recovery)
# Sync: daily, weekly, monthly, manual
declare -A R2_RETENTION=(
    ["daily"]=7      # 1 week of daily backups
    ["weekly"]=4     # 1 month of weekly backups
    ["monthly"]=3    # 3 months of monthly backups
    ["manual"]=5     # Last 5 manual backups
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
log_success() { log "SUCCESS" "$@"; }

check_rclone_config() {
    if [ -z "${RCLONE_CONFIG}" ] || [ ! -f "${RCLONE_CONFIG}" ]; then
        log_warn "Rclone not configured. Run 'rclone config' first."
        return 1
    fi

    log_info "Using rclone config: ${RCLONE_CONFIG}"
    export RCLONE_CONFIG

    if ! grep -q "\[${R2_REMOTE}\]" "${RCLONE_CONFIG}" 2>/dev/null; then
        log_warn "R2 remote '${R2_REMOTE}' not found in rclone config."
        log_info "Run: rclone config"
        log_info "  - New remote: r2"
        log_info "  - Type: s3"
        log_info "  - Provider: Cloudflare"
        log_info "  - Access Key ID: <from Cloudflare>"
        log_info "  - Secret Access Key: <from Cloudflare>"
        log_info "  - Endpoint: <account-id>.r2.cloudflarestorage.com"
        return 1
    fi

    return 0
}

sync_to_r2() {
    log_info "Syncing backups to Cloudflare R2 (optimized for 10GB limit)..."
    log_info "Skipping hourly tier (use local storage for quick recovery)"

    # Only sync tiers needed for disaster recovery (skip hourly to save space)
    for tier in daily weekly monthly manual; do
        local local_dir="${BACKUP_ROOT}/${tier}"
        local remote_dir="${R2_REMOTE}:${R2_BUCKET}/${tier}"

        if [ -d "${local_dir}" ] && [ "$(ls -A ${local_dir} 2>/dev/null)" ]; then
            log_info "Syncing ${tier}..."

            if rclone sync "${local_dir}" "${remote_dir}" \
                --transfers 4 \
                --checkers 8 \
                --log-file "${LOG_FILE}" \
                --log-level INFO \
                --stats-one-line \
                2>>"${LOG_FILE}"; then

                local count=$(rclone ls "${remote_dir}" 2>/dev/null | wc -l)
                log_success "${tier}: ${count} files synced"
            else
                log_error "Failed to sync ${tier}"
                SYNC_FAILURES=$((SYNC_FAILURES + 1))
            fi
        else
            log_info "${tier}: No files to sync"
        fi
    done
}

cleanup_r2_retention() {
    log_info "Cleaning up old backups from R2 (enforcing retention policy)..."

    for tier in daily weekly monthly manual; do
        local remote_dir="${R2_REMOTE}:${R2_BUCKET}/${tier}"
        local keep=${R2_RETENTION[$tier]}

        # Get list of backup files (not symlinks or checksums)
        local files=$(rclone ls "${remote_dir}" 2>/dev/null | grep "backup_.*\.tar\.gz$" | grep -v "\.sha256" | sort -t_ -k2 -r | awk '{print $2}')
        local count=$(echo "$files" | grep -c "backup_" 2>/dev/null || echo 0)

        if [ "$count" -gt "$keep" ]; then
            local to_delete=$((count - keep))
            log_info "${tier}: Removing ${to_delete} old backup(s) from R2 (keeping ${keep})"

            # Delete oldest files (last N in reverse-sorted list)
            echo "$files" | tail -n ${to_delete} | while read file; do
                if [ -n "$file" ]; then
                    log_info "  Deleting: ${file}"
                    rclone delete "${remote_dir}/${file}" 2>/dev/null || true
                    rclone delete "${remote_dir}/${file}.sha256" 2>/dev/null || true
                fi
            done
        else
            log_info "${tier}: OK (${count}/${keep} backups)"
        fi
    done
}

show_remote_status() {
    log_info "Remote backup status (R2):"

    local total_size=0
    for tier in daily weekly monthly manual; do
        local remote_dir="${R2_REMOTE}:${R2_BUCKET}/${tier}"
        local count=$(rclone ls "${remote_dir}" 2>/dev/null | wc -l)
        local size=$(rclone size "${remote_dir}" 2>/dev/null | grep "Total size:" | awk '{print $3, $4}')

        if [ "$count" -gt 0 ]; then
            log_info "  ${tier}: ${count} files (${size:-unknown size})"
        else
            log_info "  ${tier}: empty"
        fi
    done

    # Show total bucket size
    local bucket_size=$(rclone size "${R2_REMOTE}:${R2_BUCKET}" 2>/dev/null | grep "Total size:" | awk '{print $3, $4}')
    log_info "  TOTAL: ${bucket_size:-unknown}"
    log_info "  Limit: 10 GB (Free tier)"
}

print_setup_instructions() {
    echo ""
    echo "=============================================="
    echo "  Cloudflare R2 Setup Instructions"
    echo "=============================================="
    echo ""
    echo "1. Go to Cloudflare Dashboard → R2 Object Storage"
    echo ""
    echo "2. Create a new bucket:"
    echo "   - Name: carboncraft-backups"
    echo "   - Location: Auto (or choose nearest region)"
    echo ""
    echo "3. Create R2 API Token:"
    echo "   - Go to: R2 → Manage R2 API Tokens"
    echo "   - Create new token with:"
    echo "     - Permission: Object Read & Write"
    echo "     - Bucket: carboncraft-backups (or All buckets)"
    echo "   - Save the Access Key ID and Secret Access Key"
    echo ""
    echo "4. Configure rclone:"
    echo "   Run: rclone config"
    echo ""
    echo "   - n) New remote"
    echo "   - name: r2"
    echo "   - Type: 5 (s3)"
    echo "   - Provider: 6 (Cloudflare)"
    echo "   - env_auth: false"
    echo "   - access_key_id: <YOUR_ACCESS_KEY_ID>"
    echo "   - secret_access_key: <YOUR_SECRET_ACCESS_KEY>"
    echo "   - region: auto"
    echo "   - endpoint: <ACCOUNT_ID>.r2.cloudflarestorage.com"
    echo "   - acl: (leave empty)"
    echo ""
    echo "5. Test connection:"
    echo "   rclone lsd r2:carboncraft-backups"
    echo ""
    echo "6. Run sync:"
    echo "   /opt/carboncraft/scripts/backup-sync.sh"
    echo ""
}

# ===========================================
# Main
# ===========================================

main() {
    local force=false

    # Parse arguments
    while [[ $# -gt 0 ]]; do
        case $1 in
            --force)
                force=true
                shift
                ;;
            --setup)
                print_setup_instructions
                exit 0
                ;;
            *)
                shift
                ;;
        esac
    done

    mkdir -p "${LOG_DIR}"

    log_info "=========================================="
    log_info "Starting backup sync to R2"
    log_info "=========================================="

    # Check rclone configuration
    if ! check_rclone_config; then
        if [ "$force" != "true" ]; then
            print_setup_instructions
            exit 1
        fi
        log_warn "Forcing sync despite missing config..."
    fi

    # Perform sync
    sync_to_r2

    # Cleanup old backups from R2 (enforce retention policy)
    cleanup_r2_retention

    # Show status
    show_remote_status

    # Report honestly. This script used to print "Sync completed!" unconditionally,
    # which is why R2 returning 403 NotEntitled from 2026-07-15 onward went
    # unnoticed for months while backups had no offsite copy at all.
    if [ "${SYNC_FAILURES}" -gt 0 ]; then
        log_error "OFFSITE SYNC FAILED for ${SYNC_FAILURES} tier(s) - backups exist ONLY on this VPS"
        return 1
    fi

    log_info "Sync completed successfully (all tiers offsite)"
    return 0
}

main "$@"
