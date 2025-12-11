#!/bin/bash
#
# Docker Safety Wrapper
# =====================
# Prevents accidental deletion of Docker volumes
#
# Installation:
#   Add to ~/.bashrc: alias docker='/opt/carboncraft/scripts/docker-safety.sh'
#
# Created: December 2025
# ===========================================

# Check for dangerous volume deletion commands
check_dangerous_command() {
    local args="$*"
    
    # Check for volume deletion patterns
    if [[ "$args" == *"down -v"* ]] || \
       [[ "$args" == *"down --volumes"* ]] || \
       [[ "$args" == *"volume rm"* ]] || \
       [[ "$args" == *"volume prune"* ]] || \
       [[ "$args" == *"system prune -a"* ]] || \
       [[ "$args" == *"system prune --volumes"* ]]; then
        return 0  # Dangerous
    fi
    return 1  # Safe
}

# Main
if check_dangerous_command "$@"; then
    echo ""
    echo "╔═══════════════════════════════════════════════════════════════╗"
    echo "║  ⚠️   WARNING: DESTRUCTIVE COMMAND DETECTED   ⚠️              ║"
    echo "╠═══════════════════════════════════════════════════════════════╣"
    echo "║  This command will DELETE DATA VOLUMES!                       ║"
    echo "║                                                               ║"
    echo "║  Data at risk:                                                ║"
    echo "║    • PostgreSQL database (all customer data)                  ║"
    echo "║    • Redis cache                                              ║"
    echo "║    • File uploads                                             ║"
    echo "║    • WAL archives                                             ║"
    echo "╚═══════════════════════════════════════════════════════════════╝"
    echo ""
    echo "Current volumes:"
    /usr/bin/docker volume ls | grep carboncraft
    echo ""
    echo "Command: docker $*"
    echo ""
    read -p "Type 'DELETE ALL DATA' to confirm (or anything else to cancel): " confirm
    echo ""
    
    if [[ "$confirm" == "DELETE ALL DATA" ]]; then
        echo "⚠️  Proceeding with destructive command..."
        /usr/bin/docker "$@"
    else
        echo "✅ Command cancelled. Your data is safe."
        exit 1
    fi
else
    # Safe command - execute normally
    /usr/bin/docker "$@"
fi
