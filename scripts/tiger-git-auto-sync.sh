#!/data/data/com.termux/files/usr/bin/bash
set -u

cd "$HOME/projects/TIGER-AI" || exit 1

BRANCH="feature/backend-ollama-deployment"
REMOTE="origin"
LOG="$HOME/projects/TIGER-AI/logs/tiger-git-auto-sync.log"
STATE="$HOME/projects/TIGER-AI/.git/tiger-auto-sync-state"

mkdir -p logs

log() {
    echo "[$(date '+%F %T')] $*" >> "$LOG"
}

while true; do
    if [ "$(git branch --show-current)" != "$BRANCH" ]; then
        log "STOP: branch si sahihi; hakuna mabadiliko yaliyofanywa."
        sleep 60
        continue
    fi

    if [ -d .git/rebase-merge ] || [ -d .git/rebase-apply ] ||
       [ -f .git/MERGE_HEAD ]; then
        log "Git operation inaendelea; nasubiri."
        sleep 60
        continue
    fi

    git fetch "$REMOTE" "$BRANCH" >> "$LOG" 2>&1 || {
        log "FETCH imeshindwa."
        sleep 60
        continue
    }

    if [ -z "$(git status --porcelain)" ]; then
        git merge --ff-only "$REMOTE/$BRANCH" >> "$LOG" 2>&1 ||
            log "Fast-forward haikuwezekana; hakuna force operation."
        sleep 60
        continue
    fi

    SNAPSHOT="$(git status --porcelain --untracked-files=all | cksum)"
    OLD="$(cat "$STATE" 2>/dev/null || true)"

    if [ "$SNAPSHOT" != "$OLD" ]; then
        echo "$SNAPSHOT" > "$STATE"
        log "Mabadiliko mapya; nasubiri yawe stable."
        sleep 60
        continue
    fi

    # .git/info/exclude inalinda backups za kifaa hiki.
    # .gitignore inalinda .env, .venv na runtime files.
    if ! git add -A -- . >> "$LOG" 2>&1; then
        log "STAGE imeshindwa; hakuna commit."
        sleep 60
        continue
    fi

    if git diff --cached --quiet; then
        log "Hakuna mabadiliko mapya ya ku-commit."
        sleep 60
        continue
    fi

    if ! git diff --cached --check >> "$LOG" 2>&1; then
        log "DIFF CHECK imeshindwa; hakuna commit."
        sleep 60
        continue
    fi

    log "Backend tests zinaanza."
    if ! .venv/bin/python -m pytest backend/tests -q >> "$LOG" 2>&1; then
        log "TESTS FAILED; hakuna commit wala push."
        sleep 60
        continue
    fi

    if [ "$(git branch --show-current)" != "$BRANCH" ]; then
        log "Branch imebadilika; nasitisha checkpoint."
        sleep 60
        continue
    fi

    if ! git commit -m "chore: verified automatic checkpoint" >> "$LOG" 2>&1; then
        log "COMMIT imeshindwa; staged work imeachwa."
        sleep 60
        continue
    fi

    log "LOCAL CHECKPOINT imehifadhiwa."

    if ! git fetch "$REMOTE" "$BRANCH" >> "$LOG" 2>&1; then
        log "Fetch baada ya commit imeshindwa; local checkpoint ipo."
        sleep 60
        continue
    fi

    if ! git rebase "$REMOTE/$BRANCH" >> "$LOG" 2>&1; then
        log "REBASE imeshindwa; najaribu kurudisha hali salama."
        git rebase --abort >> "$LOG" 2>&1 || true
        log "Hakuna push; local checkpoint imehifadhiwa."
        sleep 60
        continue
    fi

    if git push "$REMOTE" "$BRANCH" >> "$LOG" 2>&1; then
        log "SUCCESS: checkpoint imefika GitHub."
        rm -f "$STATE"
    else
        log "PUSH imeshindwa; local checkpoint imehifadhiwa."
    fi

    sleep 60
done
