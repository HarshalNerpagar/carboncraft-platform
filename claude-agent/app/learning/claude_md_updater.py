"""
CLAUDE.md Auto-Updater - Automatically update training based on learnings.

Uses Claude Code CLI to:
- Reads current CLAUDE.md
- Generate updates based on insights
- Apply changes only for high-impact insights
- Maintains version history for rollback
- Rate limits updates (max 3 per week)
"""

import json
import shutil
from datetime import datetime, timedelta
from pathlib import Path
from typing import List, Dict, Any, Optional
import structlog

from app.learning.claude_cli import get_claude_opus

logger = structlog.get_logger(__name__)


class ClaudeMDUpdater:
    """Automatically update CLAUDE.md with learnings."""

    # Container paths (volume-mounted from host)
    # Host: ./claude-agent/app/claude_config -> Container: /app/app/claude_config
    # Host: ./claude-agent/training -> Container: /app/training (via claude_agent_training volume)
    CLAUDE_MD_PATH = Path("/app/app/claude_config/CLAUDE.md")
    HISTORY_DIR = Path("/app/training/claude_md_history")

    # Rate limiting
    MAX_UPDATES_PER_WEEK = 3
    MIN_IMPACT_SCORE = 0.6

    def __init__(self, db_session=None):
        self.claude = get_claude_opus()
        self.db = db_session
        self.HISTORY_DIR.mkdir(parents=True, exist_ok=True)

    async def apply_learnings(
        self,
        insights: List[Dict[str, Any]]
    ) -> List[Dict[str, Any]]:
        """
        Apply learnings to CLAUDE.md.

        1. Check rate limits
        2. Filter high-impact insights
        3. Read current CLAUDE.md
        4. Use Claude to suggest updates
        5. Apply updates
        6. Save backup

        Returns list of changes made.
        """
        # Check if we should update
        if not await self._can_update():
            logger.info("Rate limit reached, skipping CLAUDE.md update")
            return []

        # Filter high-impact insights
        high_impact = [
            i for i in insights
            if i.get('impact_score', 0) >= self.MIN_IMPACT_SCORE
        ]

        if not high_impact:
            logger.info("No high-impact insights to apply")
            return []

        # Read current content
        try:
            current_content = self.CLAUDE_MD_PATH.read_text()
        except FileNotFoundError:
            logger.error("CLAUDE.md not found")
            return []

        # Generate update suggestions using Claude
        changes = await self._generate_updates(current_content, high_impact)

        if not changes.get('updates') and not changes.get('new_sections'):
            logger.info("No updates suggested")
            return []

        # Backup current version
        self._backup_current()

        # Apply changes
        updated_content = self._apply_changes(current_content, changes)

        # Save updated content
        self.CLAUDE_MD_PATH.write_text(updated_content)

        # Record update
        await self._record_update(changes)

        applied_changes = changes.get('updates', []) + changes.get('new_sections', [])
        logger.info("CLAUDE.md updated",
                   updates=len(changes.get('updates', [])),
                   new_sections=len(changes.get('new_sections', [])))

        return applied_changes

    async def _can_update(self) -> bool:
        """Check if we're within rate limits."""
        if not self.db:
            return True

        try:
            # Count updates in last 7 days
            week_ago = datetime.now() - timedelta(days=7)
            result = await self.db.execute(
                """
                SELECT COUNT(*) as update_count
                FROM daily_analysis_reports
                WHERE claude_md_changes IS NOT NULL
                AND created_at > :week_ago
                """,
                {"week_ago": week_ago}
            )
            row = result.fetchone()
            count = row['update_count'] if row else 0

            return count < self.MAX_UPDATES_PER_WEEK

        except Exception as e:
            logger.error("Failed to check rate limit", error=str(e))
            return True  # Allow on error

    async def _generate_updates(
        self,
        current_content: str,
        insights: List[Dict]
    ) -> Dict[str, Any]:
        """Use Claude to generate specific updates."""

        formatted_insights = self._format_insights(insights)

        prompt = f"""You are updating the CLAUDE.md training file for a WhatsApp sales agent.

**Current CLAUDE.md content:**
```
{current_content[:15000]}
```
{"[Content truncated for length]" if len(current_content) > 15000 else ""}

**New learnings to incorporate (sorted by impact):**
{formatted_insights}

Generate specific updates to CLAUDE.md. Return ONLY valid JSON (no markdown):
{{
    "updates": [
        {{
            "section": "Section name where this goes (e.g., OBJECTION HANDLING, BUYING SIGNALS)",
            "action": "add|update",
            "original_text": "Exact text to find and replace (null for add)",
            "new_text": "New or updated text to insert",
            "reason": "Why this change improves the agent"
        }}
    ],
    "new_sections": [
        {{
            "title": "New Section Title (if needed)",
            "content": "Full section content",
            "insert_after": "Section name to insert after",
            "reason": "Why this section is needed"
        }}
    ]
}}

Guidelines:
1. BE CONSERVATIVE - only add truly valuable learnings
2. Maintain existing format and style (Hinglish, casual tone)
3. Don't duplicate existing content
4. Focus on actionable additions (new objection scripts, buying signals, etc.)
5. Prefer adding to existing sections over creating new ones
6. Keep additions concise (max 10 lines per addition)
7. Maximum 3 updates and 1 new section per run

Return empty arrays if no changes needed."""

        try:
            # Use Claude Code CLI instead of API
            result = await self.claude.prompt_json(prompt, max_tokens=4000)
            return self._normalize_updates(result)

        except Exception as e:
            logger.error("Failed to generate updates", error=str(e))
            return {"updates": [], "new_sections": []}

    def _format_insights(self, insights: List[Dict]) -> str:
        """Format insights for the prompt."""
        formatted = []
        for i, insight in enumerate(sorted(insights, key=lambda x: x.get('impact_score', 0), reverse=True)[:10], 1):
            formatted.append(f"""
**Insight {i}:** (Impact: {insight.get('impact_score', 0):.2f})
- Type: {insight.get('insight_type', 'unknown')}
- Category: {insight.get('category', 'general')}
- Title: {insight.get('title', 'Untitled')}
- Description: {insight.get('description', '')}
- Example Response: {insight.get('example_response', insight.get('better_response', insight.get('winning_template', 'N/A')))}
""")
        return "\n".join(formatted)

    def _normalize_updates(self, result: Dict[str, Any]) -> Dict[str, Any]:
        """Normalize and validate the updates from Claude CLI."""
        if not result:
            return {"updates": [], "new_sections": []}

        # Validate structure
        return {
            "updates": list(result.get("updates", []))[:3],  # Max 3 updates
            "new_sections": list(result.get("new_sections", []))[:1]  # Max 1 new section
        }

    def _backup_current(self):
        """Backup current CLAUDE.md before changes."""
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        backup_path = self.HISTORY_DIR / f"CLAUDE_{timestamp}.md"

        try:
            shutil.copy(self.CLAUDE_MD_PATH, backup_path)
            logger.info("Backed up CLAUDE.md", path=str(backup_path))

            # Keep only last 30 backups
            backups = sorted(self.HISTORY_DIR.glob("CLAUDE_*.md"))
            for old_backup in backups[:-30]:
                old_backup.unlink()
                logger.debug("Removed old backup", path=str(old_backup))

        except Exception as e:
            logger.error("Failed to backup CLAUDE.md", error=str(e))

    def _apply_changes(self, content: str, changes: Dict) -> str:
        """Apply changes to content."""
        updated = content

        # Apply updates (find and replace or add to section)
        for update in changes.get('updates', []):
            try:
                if update.get('action') == 'update' and update.get('original_text'):
                    # Find and replace
                    if update['original_text'] in updated:
                        updated = updated.replace(
                            update['original_text'],
                            update['new_text']
                        )
                        logger.info("Applied update",
                                   section=update.get('section'),
                                   reason=update.get('reason'))
                    else:
                        logger.warning("Original text not found for update",
                                      section=update.get('section'))

                elif update.get('action') == 'add':
                    # Add to section
                    section = update.get('section', '')
                    if f"## {section}" in updated or f"### {section}" in updated:
                        # Find section end and add before next section
                        section_header = f"## {section}" if f"## {section}" in updated else f"### {section}"
                        section_start = updated.find(section_header)
                        if section_start != -1:
                            # Find next section (## or ---)
                            next_section = len(updated)
                            for marker in ["\n## ", "\n---"]:
                                pos = updated.find(marker, section_start + len(section_header))
                                if pos != -1 and pos < next_section:
                                    next_section = pos

                            # Insert before next section
                            insert_text = f"\n\n{update['new_text']}\n"
                            updated = (
                                updated[:next_section] +
                                insert_text +
                                updated[next_section:]
                            )
                            logger.info("Added content to section",
                                       section=section,
                                       reason=update.get('reason'))

            except Exception as e:
                logger.error("Failed to apply update", error=str(e), update=update)

        # Add new sections
        for new_section in changes.get('new_sections', []):
            try:
                insert_after = new_section.get('insert_after', '')
                if insert_after and f"## {insert_after}" in updated:
                    # Find end of target section
                    target_header = f"## {insert_after}"
                    target_start = updated.find(target_header)
                    if target_start != -1:
                        # Find next section
                        next_section = updated.find("\n## ", target_start + len(target_header))
                        if next_section == -1:
                            next_section = len(updated)

                        # Insert new section
                        section_content = f"\n\n## {new_section['title']}\n\n{new_section['content']}\n"
                        updated = (
                            updated[:next_section] +
                            section_content +
                            updated[next_section:]
                        )
                        logger.info("Added new section",
                                   title=new_section['title'],
                                   reason=new_section.get('reason'))

            except Exception as e:
                logger.error("Failed to add new section", error=str(e))

        return updated

    async def _record_update(self, changes: Dict):
        """Record update in database."""
        if not self.db:
            return

        # This will be called from daily_analyzer which handles the report record

    async def rollback(self, version_date: str = None) -> bool:
        """
        Rollback to a previous version.

        If version_date not specified, rolls back to most recent backup.
        """
        try:
            if version_date:
                backup_path = self.HISTORY_DIR / f"CLAUDE_{version_date}.md"
            else:
                # Get most recent backup
                backups = sorted(self.HISTORY_DIR.glob("CLAUDE_*.md"))
                if not backups:
                    logger.error("No backups available for rollback")
                    return False
                backup_path = backups[-1]

            if not backup_path.exists():
                logger.error("Backup not found", path=str(backup_path))
                return False

            # Backup current before rollback
            self._backup_current()

            # Restore from backup
            shutil.copy(backup_path, self.CLAUDE_MD_PATH)
            logger.info("Rolled back CLAUDE.md", from_backup=str(backup_path))

            return True

        except Exception as e:
            logger.error("Rollback failed", error=str(e))
            return False

    def get_version_history(self, limit: int = 10) -> List[Dict]:
        """Get recent version history."""
        try:
            backups = sorted(self.HISTORY_DIR.glob("CLAUDE_*.md"), reverse=True)[:limit]
            history = []

            for backup in backups:
                name = backup.name
                # Parse timestamp from filename
                timestamp_str = name.replace("CLAUDE_", "").replace(".md", "")
                try:
                    dt = datetime.strptime(timestamp_str, "%Y%m%d_%H%M%S")
                    history.append({
                        "filename": name,
                        "path": str(backup),
                        "timestamp": dt.isoformat(),
                        "size_bytes": backup.stat().st_size
                    })
                except ValueError:
                    continue

            return history

        except Exception as e:
            logger.error("Failed to get version history", error=str(e))
            return []
