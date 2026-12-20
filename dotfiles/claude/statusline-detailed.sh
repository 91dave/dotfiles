#!/bin/bash
# Detailed status line showing a wide variety of information

# Read JSON input from stdin
input=$(cat)
export PATH="$HOME/AppData/Local/Programs/bin:$HOME/AppData/Local/Programs/Git/cmd:$PATH"

# ANSI color codes
CYAN='\033[0;36m'
GREEN='\033[0;32m'
YELLOW='\033[0;33m'
BLUE='\033[0;34m'
MAGENTA='\033[0;35m'
RED='\033[0;31m'
RESET='\033[0m'

# Extract all available values
MODEL=$(echo "$input" | jq -r '.model.display_name')
CURRENT_DIR=$(echo "$input" | jq -r '.workspace.current_dir')
PROJECT_DIR=$(echo "$input" | jq -r '.workspace.project_dir')
VERSION=$(echo "$input" | jq -r '.version')

# Cost and usage metrics
COST=$(echo "$input" | jq -r '.cost.total_cost_usd')
DURATION_MS=$(echo "$input" | jq -r '.cost.total_duration_ms')
LINES_ADDED=$(echo "$input" | jq -r '.cost.total_lines_added')
LINES_REMOVED=$(echo "$input" | jq -r '.cost.total_lines_removed')

# Context window information
CONTEXT_SIZE=$(echo "$input" | jq -r '.context_window.context_window_size')
USAGE=$(echo "$input" | jq '.context_window.current_usage')

# Calculate context percentage
if [ "$USAGE" != "null" ]; then
    CURRENT_TOKENS=$(echo "$USAGE" | jq '.input_tokens + .cache_creation_input_tokens + .cache_read_input_tokens')
    PERCENT_USED=$((CURRENT_TOKENS * 100 / CONTEXT_SIZE))
    #CONTEXT_INFO="🧠 ${CURRENT_TOKENS}/${CONTEXT_SIZE} (${PERCENT_USED}%)"
    CONTEXT_INFO="🧠 ${PERCENT_USED}%"
else
    PERCENT_USED=0
    #CONTEXT_INFO="🧠 0%"
fi

# Git branch if available
GIT_BRANCH=""
if git rev-parse --git-dir > /dev/null 2>&1; then
    BRANCH=$(git branch --show-current 2>/dev/null)
    if [ -n "$BRANCH" ]; then
        GIT_BRANCH="🌿 $BRANCH"
    fi
fi

# Format duration (convert ms to seconds)
if [ "$DURATION_MS" != "null" ] && [ "$DURATION_MS" != "0" ]; then
    DURATION_SEC=$((DURATION_MS / 1000))
    if [ $DURATION_SEC -lt 3600 ]; then
        DURATION_INFO="⌛ $(printf '%02d:%02d' $((DURATION_SEC/60)) $((DURATION_SEC%60)))"
    else
        DURATION_INFO="⌛ $(printf '%02d:%02d:%02d' $((DURATION_SEC/3600)) $(((DURATION_SEC%3600)/60)) $((DURATION_SEC%60)))"
    fi
else
    DURATION_INFO=""
fi

# Format cost
if [ "$COST" != "null" ] && [ "$COST" != "0" ]; then
    COST_D=$(echo ${COST} | cut -d. -f1)
    COST_C=$(echo ${COST} | cut -d. -f2 | head -c3)
    COST_INFO="💰 \$${COST_D}.${COST_C}"
else
    COST_INFO=""
fi

# Format lines changed
if [ "$LINES_ADDED" != "null" ] && [ "$LINES_REMOVED" != "null" ]; then
    if [ "$LINES_ADDED" != "0" ] || [ "$LINES_REMOVED" != "0" ]; then
        LINES_INFO="📝 ${BLUE}+${LINES_ADDED}${RESET}/${RED}-${LINES_REMOVED}"
    else
        LINES_INFO=""
    fi
else
    LINES_INFO=""
fi

# Directory name (basename)
DIR_NAME="${CURRENT_DIR##*[/\\]}"

# Context color based on usage
if [ "$PERCENT_USED" -gt 80 ]; then
    CONTEXT_COLOR=$RED
elif [ "$PERCENT_USED" -gt 60 ]; then
    CONTEXT_COLOR=$YELLOW
else
    CONTEXT_COLOR=$GREEN
fi

# Build status line with colors
STATUS_LINE="${CYAN}[${MODEL}]${RESET}"
STATUS_LINE="${STATUS_LINE} ${BLUE}📁 ${DIR_NAME}${RESET}"

if [ -n "$GIT_BRANCH" ]; then
    STATUS_LINE="${STATUS_LINE} ${GREEN}${GIT_BRANCH}${RESET}"
fi

if [ -n "$CONTEXT_INFO" ]; then
    STATUS_LINE="\n${STATUS_LINE} ${CONTEXT_COLOR}${CONTEXT_INFO}${RESET}"
fi

if [ -n "$COST_INFO" ]; then
    STATUS_LINE="${STATUS_LINE} ${YELLOW}${COST_INFO}${RESET}"
fi

if [ -n "$DURATION_INFO" ]; then
    STATUS_LINE="${STATUS_LINE} ${MAGENTA}${DURATION_INFO}${RESET}"
fi

if [ -n "$LINES_INFO" ]; then
    STATUS_LINE="${STATUS_LINE} ${LINES_INFO}${RESET}"
fi

echo -e "$STATUS_LINE"

#echo $input | jq > /mnt/c/Users/DaveA/.claude/status.json
