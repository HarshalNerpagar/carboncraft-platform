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
#   - Git state of /opt/carboncraft every tier (HEAD, status, uncommitted diff);
#     a full `git bundle --all` in the weekly and manual tiers
#   - Mira worker state (/var/lib/carboncraft-pilot minus regenerable images),
#     every tier except hourly
#   - SHA256 checksums for integrity verification
#   - Comprehensive logging
#
# Retention Policy (see RETENTION / INCLUDE_UPLOADS below):
#   - hourly:  12 backups, DB+redis+config only  (~270 MB each)
#   - daily:    7 backups, DB+redis+config only  (~270 MB each)
#   - weekly:   2 backups, FULL incl. uploads    (~3.3 GB each)
#   - monthly:  1 backup,  FULL incl. uploads    (~3.3 GB each)
#   - manual:   1 backup,  FULL incl. uploads
#
# Why hourly/daily skip uploads: the uploads volume is ~3.8 GB and only ~100 of
# its 16,800 files change per day, so re-tarring it every hour produced 33
# near-identical copies and 86 GB of backups. The database is what changes
# constantly, and it is only ~270 MB compressed. Uploads are still captured
# every week and every month. restore.sh already treats uploads.tar.gz as
# optional, so DB-only archives restore cleanly.
#
# A global size cap (MAX_TOTAL_GB) is enforced after every run: if the backup
# root exceeds it, the oldest archives are deleted across tiers, never touching
# the newest archive of any tier.
#
# Created: December 2025
# Rebalanced: September 2026 (composition + global cap)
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
    ["hourly"]=12
    ["daily"]=7
    ["weekly"]=2
    ["monthly"]=1
    ["manual"]=1
)

# Which tiers include the ~3.8 GB uploads volume. Frequent tiers skip it so the
# database can be backed up often without dragging a near-identical copy of
# every customer image along with it.
declare -A INCLUDE_UPLOADS=(
    ["hourly"]=false
    ["daily"]=false
    ["weekly"]=true
    ["monthly"]=true
    ["manual"]=true
)

# Git repository. A full `git bundle --all` is ~2.5 GB and does not compress, so
# only weekly and manual carry it (the newest weekly is always kept by the global
# cap). Every tier records HEAD, status and the uncommitted diff (a few KB),
# because live production code has sat uncommitted before (council P4, Nov 2026).
REPO_DIR="/opt/carboncraft"
declare -A INCLUDE_GIT_BUNDLE=(
    ["hourly"]=false
    ["daily"]=false
    ["weekly"]=true
    ["monthly"]=false
    ["manual"]=true
)

# Mira worker state: Codex sign-in (.codex/auth.json), usage receipts, health and
# circuit files, bridge token, work dirs (~60 MB compressed). Regenerable images
# and caches are excluded. Contains a live OAuth refresh token, like config.tar.gz
# contains .env: do not restore auth.json blindly, prefer a fresh sign-in.
PILOT_STATE_DIR="/var/lib/carboncraft-pilot"
declare -A INCLUDE_PILOT_STATE=(
    ["hourly"]=false
    ["daily"]=true
    ["weekly"]=true
    ["monthly"]=true
    ["manual"]=true
)

# Hard ceiling for the whole backup root. Enforced after every run.
MAX_TOTAL_GB=20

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

backup_git_state() {
    local dir=$1
    local full=$2
    log_info "Recording git state of ${REPO_DIR}..."

    if ! git -C "${REPO_DIR}" rev-parse HEAD >/dev/null 2>&1; then
        log_error "Git state FAILED: ${REPO_DIR} is not a git checkout"
        return 1
    fi

    # output/ and backups/ are not git-ignored and are huge; keep them out of the listing.
    # GIT_OPTIONAL_LOCKS=0: never take index.lock, so a concurrent commit is not disturbed.
    {
        echo "head=$(git -C "${REPO_DIR}" rev-parse HEAD)"
        echo "branch=$(git -C "${REPO_DIR}" rev-parse --abbrev-ref HEAD)"
        echo "--- git status --porcelain (output/ and backups/ excluded; untracked files are listed, not copied)"
        GIT_OPTIONAL_LOCKS=0 git -C "${REPO_DIR}" status --porcelain -- . ':(exclude)output' ':(exclude)backups'
    } > "${dir}/git-head.txt" 2>>"${LOG_FILE}"

    if ! git -C "${REPO_DIR}" diff --binary HEAD > "${dir}/git-uncommitted.diff" 2>>"${LOG_FILE}"; then
        log_error "Git uncommitted diff FAILED"
        return 1
    fi

    if [ "${full}" = "true" ]; then
        log_info "Creating git bundle (--all)..."
        if git -C "${REPO_DIR}" bundle create "${dir}/repo.bundle" --all 2>>"${LOG_FILE}" \
            && git -C "${REPO_DIR}" bundle verify "${dir}/repo.bundle" >/dev/null 2>>"${LOG_FILE}"; then
            log_info "Git bundle complete: $(du -h "${dir}/repo.bundle" | cut -f1)"
        else
            log_error "Git bundle FAILED!"
            rm -f "${dir}/repo.bundle"
            return 1
        fi
    fi

    log_info "Git state complete ($(wc -c < "${dir}/git-uncommitted.diff") bytes uncommitted diff)"
    return 0
}

backup_pilot_state() {
    local backup_file=$1
    log_info "Backing up Mira worker state..."

    if [ ! -d "${PILOT_STATE_DIR}" ]; then
        log_warn "Pilot state directory not found at ${PILOT_STATE_DIR} - skipping"
        return 0
    fi

    # sqlite files are copied live; Codex rebuilds its caches, and auth.json is
    # rewritten atomically, so a torn copy only affects disposable caches.
    # GNU tar exits 1 when a file changed while being read (the live worker writes
    # receipts continuously); the archive is still complete, so only >1 is a failure.
    local rc=0
    tar -czf "${backup_file}" -C "${PILOT_STATE_DIR}" --warning=no-file-changed \
        --exclude=./design-previews \
        --exclude=./.codex/generated_images \
        --exclude=./.codex/tmp \
        --exclude=./.codex/plugins \
        --exclude=./.codex/cache \
        --exclude=./studio-cache \
        . 2>>"${LOG_FILE}" || rc=$?
    if [ "${rc}" -le 1 ] && [ -s "${backup_file}" ]; then
        log_info "Pilot state backup complete: ${backup_file} ($(du -h "${backup_file}" | cut -f1))"
        return 0
    else
        log_error "Pilot state backup FAILED (tar exit ${rc})!"
        return 1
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
    local git_ok=false
    local pilot_ok=false

    if backup_postgres "${temp_dir}/postgres.dump"; then
        postgres_ok=true
    fi

    if backup_redis "${temp_dir}/redis.rdb"; then
        redis_ok=true
    fi

    local uploads_skipped=false
    if [ "${INCLUDE_UPLOADS[$tier]}" = "true" ]; then
        if backup_uploads "${temp_dir}/uploads.tar.gz"; then
            uploads_ok=true
        fi
    else
        uploads_skipped=true
        log_info "Skipping uploads for '${tier}' tier by policy (captured weekly + monthly)"
    fi

    if backup_config "${temp_dir}/config.tar.gz"; then
        config_ok=true
    fi

    if backup_git_state "${temp_dir}" "${INCLUDE_GIT_BUNDLE[$tier]}"; then
        git_ok=true
    fi

    local pilot_skipped=false
    if [ "${INCLUDE_PILOT_STATE[$tier]}" = "true" ]; then
        if backup_pilot_state "${temp_dir}/pilot-state.tar.gz"; then
            pilot_ok=true
        fi
    else
        pilot_skipped=true
    fi

    # Create manifest file
    cat > "${temp_dir}/manifest.json" << EOF
{
    "version": "1.2",
    "timestamp": "${TIMESTAMP}",
    "tier": "${tier}",
    "hostname": "$(hostname)",
    "components": {
        "postgres": ${postgres_ok},
        "redis": ${redis_ok},
        "uploads": ${uploads_ok},
        "config": ${config_ok},
        "git": ${git_ok},
        "pilot_state": ${pilot_ok}
    },
    "uploads_skipped_by_policy": ${uploads_skipped},
    "git_bundle_included": ${INCLUDE_GIT_BUNDLE[$tier]},
    "pilot_state_skipped_by_policy": ${pilot_skipped}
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

# Loose one-off dumps live at the backup root (pre_*.sql.gz / pre_*.dump) and
# belong to no tier, so nothing ever rotated them. Keep the newest few and any
# taken recently; retire the rest.
cleanup_loose_dumps() {
    local keep_newest=2
    local max_age_days=30

    local loose
    loose=$(ls -1t "${BACKUP_ROOT}"/*.sql.gz "${BACKUP_ROOT}"/*.dump 2>/dev/null || true)
    if [ -z "${loose}" ]; then
        return 0
    fi

    local n=0
    local f age
    while IFS= read -r f; do
        [ -n "${f}" ] || continue
        n=$((n + 1))
        if [ ${n} -le ${keep_newest} ]; then
            continue
        fi
        age=$(( ( $(date +%s) - $(stat -c %Y "${f}" 2>/dev/null || date +%s) ) / 86400 ))
        if [ ${age} -ge ${max_age_days} ]; then
            log_info "Retiring loose dump (${age}d old): $(basename "${f}")"
            rm -f "${f}" "${f}.sha256"
        fi
    done <<< "${loose}"
}

# Hard ceiling on the whole backup root. Deletes oldest-first across every tier
# but never the newest archive of any tier, so each tier always keeps one.
enforce_global_cap() {
    local cap_bytes=$(( MAX_TOTAL_GB * 1073741824 ))
    local total
    total=$(du -sb "${BACKUP_ROOT}" 2>/dev/null | cut -f1)
    total=${total:-0}

    if [ "${total}" -le "${cap_bytes}" ]; then
        log_info "Global cap OK: $(( total / 1073741824 )) GB of ${MAX_TOTAL_GB} GB"
        return 0
    fi

    log_warn "Backup root at $(( total / 1073741824 )) GB exceeds the ${MAX_TOTAL_GB} GB cap - trimming oldest"

    local protected=()
    local t newest
    for t in hourly daily weekly monthly manual; do
        newest=$(ls -1t "${BACKUP_ROOT}/${t}"/backup_*.tar.gz 2>/dev/null | head -1 || true)
        if [ -n "${newest}" ]; then
            protected+=("${newest}")
        fi
    done

    local f p sz is_protected
    while IFS= read -r f; do
        [ -n "${f}" ] || continue
        if [ "${total}" -le "${cap_bytes}" ]; then
            break
        fi
        is_protected=false
        for p in "${protected[@]}"; do
            if [ "${f}" = "${p}" ]; then
                is_protected=true
                break
            fi
        done
        if [ "${is_protected}" = "true" ]; then
            continue
        fi
        sz=$(stat -c %s "${f}" 2>/dev/null || echo 0)
        log_warn "Global cap: deleting $(basename "${f}")"
        rm -f "${f}" "${f}.sha256"
        total=$(( total - sz ))
    done < <(ls -1tr "${BACKUP_ROOT}"/*/backup_*.tar.gz 2>/dev/null || true)

    log_info "Global cap enforced: backup root now $(( total / 1073741824 )) GB"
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

    # Only one backup at a time. The hourly cron can collide with a manual run
    # or with weekly/monthly, and two runs sharing pg_dump, the same tier
    # directory and the same offsite target corrupt each other's work.
    exec 8>"/var/lock/carboncraft-backup.lock"
    if ! flock -w 3600 8; then
        log_error "Another backup held the lock for 60m - aborting ${tier} run"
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
        cleanup_loose_dumps
        enforce_global_cap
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
    # Cloudflare R2 was dropped in September 2026 (paid plan required; it had
    # been failing with 403 NotEntitled since 2026-07-15). Offsite is now a
    # straight rsync to the MetalExpress VPS, which the owner already pays for.
    local sync_script="/opt/carboncraft/scripts/backup-offsite.sh"

    if [ ! -x "$sync_script" ]; then
        log_error "No offsite sync script at ${sync_script} - this backup exists ONLY on this VPS"
        return 0
    fi

    log_info "Syncing to offsite host..."
    if ! "$sync_script" >>"${LOG_FILE}" 2>&1; then
        log_error "OFFSITE SYNC FAILED - this backup exists ONLY on this VPS. Check ${LOG_DIR}/backup-offsite.log"
    fi
}

main "$@"
