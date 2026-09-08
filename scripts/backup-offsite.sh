#!/bin/bash
#
# CarbonCraft Offsite Backup Sync (VPS-to-VPS over SSH)
# =====================================================
#
# Replaces the Cloudflare R2 sync, which was abandoned in September 2026 because
# R2 required a paid plan (it had been returning "403 NotEntitled" since
# 2026-07-15, leaving the business with exactly one copy of everything).
#
# Destination is the MetalExpress VPS, a machine the owner already pays for:
# separate physical host, separate IP, reached with the existing root ed25519 key.
#
# What ships: daily, weekly, monthly, manual. Hourly stays local only - it exists
# for fast same-box recovery, and shipping 12 copies an hour is pointless.
#
# Retention is not duplicated here on purpose. rsync --delete MIRRORS the local
# tiers, so whatever backup.sh's retention and global cap decide is exactly what
# lands offsite. There is no second policy to drift out of sync.
#
# SECURITY NOTE: these archives contain config.tar.gz, which contains the live
# .env (WhatsApp, Razorpay, Meta and database credentials) plus customer PII in
# the database dump. They are sent UNENCRYPTED to a machine the owner controls,
# and the remote directory is mode 700, root-only.
# This is a deliberate trade. Encrypting would protect the secrets if the
# MetalExpress VPS were ever compromised, but it introduces a key that must be
# stored off both machines - and a lost key turns every offsite backup into
# garbage. Given this business has already suffered one total data loss (the
# December 2025 `docker compose down -v`), recoverability is weighted above
# secrecy here. To turn encryption on, set ENCRYPT=true below and read the
# comment there first.
#
# Usage: ./backup-offsite.sh [--dry-run]
#
# Created: September 2026
# ===========================================

set -euo pipefail

# ===========================================
# Configuration
# ===========================================
BACKUP_ROOT="/opt/carboncraft/backups"
LOG_DIR="/opt/carboncraft/logs"
LOG_FILE="${LOG_DIR}/backup-offsite.log"

REMOTE_HOST="root@167.86.114.152"
REMOTE_DIR="/opt/carboncraft-offsite"
SSH_KEY="/root/.ssh/id_ed25519"
SSH_OPTS="-o BatchMode=yes -o ConnectTimeout=20 -o StrictHostKeyChecking=accept-new -i ${SSH_KEY}"

# Tiers to ship offsite (hourly deliberately excluded - local fast-recovery only)
TIERS=(daily weekly monthly manual)

# Refuse to sync if the remote would end up fuller than this.
REMOTE_MAX_USE_PCT=85

# Encryption is off. If you turn it on you MUST store the key somewhere that is
# neither of these two VPSes (a password manager), or an offsite backup becomes
# unrecoverable the moment this box dies. Not wired up yet on purpose - a
# half-built crypto path in a backup script is worse than none.
ENCRYPT=false

DRY_RUN=false
[ "${1:-}" = "--dry-run" ] && DRY_RUN=true

FAILURES=0
TRANSFERRED=0

# ===========================================
# Logging
# ===========================================
mkdir -p "${LOG_DIR}"

# ===========================================
# Single-instance lock
# ===========================================
# backup.sh calls this after every tier, so it fires hourly and can overlap with
# a manual or weekly run. Two concurrent `rsync --delete` against the same remote
# directory fight: one deletes the other's in-flight temp file and that run dies
# with "stat .backup_x.tar.gz.dHWyDg failed". Observed live on 2026-09-08.
# Wait rather than skip - the waiting run may hold an archive the other never saw.
LOCKFILE="/var/lock/carboncraft-backup-offsite.lock"
exec 9>"${LOCKFILE}"
if ! flock -w 1800 9; then
    echo "[$(date '+%Y-%m-%d %H:%M:%S')] [ERROR] Another offsite sync held the lock for 30m - giving up" | tee -a "${LOG_FILE}"
    exit 1
fi

log() {
    local level=$1; shift
    echo "[$(date '+%Y-%m-%d %H:%M:%S')] [${level}] $*" | tee -a "${LOG_FILE}"
}
log_info()    { log "INFO" "$@"; }
log_warn()    { log "WARN" "$@"; }
log_error()   { log "ERROR" "$@"; }
log_success() { log "SUCCESS" "$@"; }

# ===========================================
# Preflight
# ===========================================
check_remote() {
    if [ ! -f "${SSH_KEY}" ]; then
        log_error "SSH key ${SSH_KEY} not found - cannot reach the offsite host"
        return 1
    fi

    if ! ssh ${SSH_OPTS} "${REMOTE_HOST}" true 2>>"${LOG_FILE}"; then
        log_error "Cannot SSH to ${REMOTE_HOST} - offsite copy is NOT running"
        return 1
    fi

    local use_pct
    use_pct=$(ssh ${SSH_OPTS} "${REMOTE_HOST}" "df --output=pcent / | tail -1 | tr -dc 0-9" 2>/dev/null || echo 100)
    if [ "${use_pct:-100}" -ge "${REMOTE_MAX_USE_PCT}" ]; then
        log_error "Offsite host is ${use_pct}% full (limit ${REMOTE_MAX_USE_PCT}%) - refusing to sync"
        return 1
    fi
    log_info "Offsite host reachable, disk ${use_pct}% used"

    ssh ${SSH_OPTS} "${REMOTE_HOST}" "mkdir -p '${REMOTE_DIR}' && chmod 700 '${REMOTE_DIR}'" 2>>"${LOG_FILE}"
    return 0
}

# ===========================================
# Sync
# ===========================================
sync_tier() {
    local tier=$1
    local src="${BACKUP_ROOT}/${tier}/"
    local dst="${REMOTE_HOST}:${REMOTE_DIR}/${tier}/"

    if [ ! -d "${BACKUP_ROOT}/${tier}" ]; then
        log_info "${tier}: no local directory, skipping"
        return 0
    fi

    local n
    n=$(find "${BACKUP_ROOT}/${tier}" -maxdepth 1 -name 'backup_*.tar.gz' | wc -l)
    if [ "${n}" -eq 0 ]; then
        log_info "${tier}: no archives to ship"
        return 0
    fi

    local rsync_flags=(-az --delete --partial --human-readable --stats
                       --exclude 'latest.tar.gz' --exclude 'latest.tar.gz.sha256'
                       -e "ssh ${SSH_OPTS}")
    ${DRY_RUN} && rsync_flags+=(--dry-run)

    log_info "${tier}: syncing ${n} archive(s)..."

    local out
    if out=$(rsync "${rsync_flags[@]}" "${src}" "${dst}" 2>&1); then
        echo "${out}" >>"${LOG_FILE}"
        # Only count as "changed" when files actually moved. This runs hourly and
        # most runs have nothing new, so it gates the expensive checksum verify.
        local moved
        moved=$(echo "${out}" | sed -n 's/^Number of regular files transferred: *//p' | tr -d ',')
        if [ "${moved:-0}" -gt 0 ]; then
            TRANSFERRED=$((TRANSFERRED + moved))
            log_success "${tier}: ${moved} archive(s) newly shipped (${n} held offsite)"
        else
            log_info "${tier}: already up to date (${n} held offsite)"
        fi
        return 0
    fi

    echo "${out}" >>"${LOG_FILE}"
    log_error "${tier}: rsync FAILED"
    FAILURES=$((FAILURES + 1))
    return 0
}

# Prove the newest archive really arrived intact, rather than trusting rsync's
# exit code alone. Skipped when nothing moved: this runs hourly and hashing a
# 3.3 GB archive on both ends every hour would burn CPU and IO for no answer.
verify_newest() {
    if [ "${TRANSFERRED}" -eq 0 ]; then
        log_info "Nothing new shipped - skipping checksum verification"
        return 0
    fi

    local newest local_sum remote_sum tier
    for tier in weekly daily monthly; do
        newest=$(ls -1t "${BACKUP_ROOT}/${tier}"/backup_*.tar.gz 2>/dev/null | head -1 || true)
        [ -n "${newest}" ] && break
    done

    if [ -z "${newest:-}" ]; then
        log_warn "No archive available to verify"
        return 0
    fi

    local base
    base=$(basename "${newest}")
    log_info "Verifying ${base} on the offsite host..."

    local_sum=$(sha256sum "${newest}" | awk '{print $1}')
    remote_sum=$(ssh ${SSH_OPTS} "${REMOTE_HOST}" "sha256sum '${REMOTE_DIR}/${tier}/${base}' 2>/dev/null | awk '{print \$1}'" 2>/dev/null || echo "")

    if [ -z "${remote_sum}" ]; then
        log_error "Verification FAILED: ${base} is not readable on the offsite host"
        FAILURES=$((FAILURES + 1))
    elif [ "${local_sum}" = "${remote_sum}" ]; then
        log_success "Verified: ${base} checksum matches offsite"
    else
        log_error "Verification FAILED: checksum mismatch for ${base}"
        FAILURES=$((FAILURES + 1))
    fi
}

report_remote_state() {
    log_info "Offsite contents:"
    ssh ${SSH_OPTS} "${REMOTE_HOST}" "
        for t in ${TIERS[*]}; do
            d='${REMOTE_DIR}'/\$t
            if [ -d \"\$d\" ]; then
                printf '  %-8s %-6s %s archive(s)\n' \"\$t\" \"\$(du -sh \$d 2>/dev/null | cut -f1)\" \"\$(ls -1 \$d/backup_*.tar.gz 2>/dev/null | wc -l)\"
            fi
        done
        echo \"  TOTAL   \$(du -sh '${REMOTE_DIR}' 2>/dev/null | cut -f1)\"
    " 2>/dev/null | tee -a "${LOG_FILE}" || log_warn "Could not read offsite state"
}

# ===========================================
# Main
# ===========================================
main() {
    log_info "=========================================="
    log_info "Offsite sync -> ${REMOTE_HOST}:${REMOTE_DIR}"
    ${DRY_RUN} && log_info "(DRY RUN - nothing will be written)"
    log_info "=========================================="

    if ! check_remote; then
        log_error "OFFSITE SYNC FAILED - backups exist ONLY on this VPS"
        exit 1
    fi

    local tier
    for tier in "${TIERS[@]}"; do
        sync_tier "${tier}"
    done

    ${DRY_RUN} || verify_newest
    report_remote_state

    if [ "${FAILURES}" -gt 0 ]; then
        log_error "OFFSITE SYNC FAILED for ${FAILURES} item(s) - do not assume you have a second copy"
        exit 1
    fi

    log_success "Offsite sync complete - backups exist on two separate machines"
    exit 0
}

main "$@"
