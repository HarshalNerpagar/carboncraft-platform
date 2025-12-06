"""
CarbonCraft AI System - Training Import Service

Imports results from Claude analysis back into the system.
Validates prompts and patterns before saving.
"""

import re
from datetime import datetime
from typing import Dict, List, Optional

import structlog
from pydantic import BaseModel
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.training import PromptVersion

logger = structlog.get_logger(__name__)


class PromptValidationResult(BaseModel):
    """Result of prompt validation."""
    is_valid: bool
    token_count: int
    has_required_sections: bool
    encoding_ok: bool
    errors: List[str]
    warnings: List[str]


class ParsedClaudeOutput(BaseModel):
    """Parsed output from Claude analysis."""
    system_prompt: Optional[str] = None
    patterns: List[Dict] = []
    insights: List[str] = []
    recommendations: List[str] = []


class TrainingImportService:
    """
    Service for importing training results from Claude analysis.

    Supports:
    - Validating system prompts before import
    - Parsing Claude output to extract components
    - Saving new prompt versions
    """

    # Required sections in a valid system prompt
    REQUIRED_SECTIONS = [
        "ROLE",
        "PRODUCT",
        "THINK",
        "PATTERN",
        "ESCALATION"
    ]

    # Optional but recommended sections
    RECOMMENDED_SECTIONS = [
        "SAFETY",
        "LANGUAGE",
        "CLOSING"
    ]

    def __init__(self, db: AsyncSession):
        self.db = db

    def validate_prompt_format(self, prompt_text: str) -> PromptValidationResult:
        """
        Validate imported system prompt.

        Checks:
        - Token count < 3000 (leave room for conversation)
        - Required sections present
        - No encoding issues
        - Valid structure
        """
        errors = []
        warnings = []

        if not prompt_text or not prompt_text.strip():
            return PromptValidationResult(
                is_valid=False,
                token_count=0,
                has_required_sections=False,
                encoding_ok=True,
                errors=["Prompt text is empty"],
                warnings=[]
            )

        # Token count (rough estimate: 1 token ~ 4 chars for English, ~2 for Hindi)
        token_count = len(prompt_text) // 4

        if token_count > 3000:
            errors.append(f"Token count too high: ~{token_count} (recommended max: 2500, hard limit: 3000)")
        elif token_count > 2500:
            warnings.append(f"Token count is high: ~{token_count} (recommended max: 2500)")
        elif token_count < 500:
            warnings.append(f"Token count seems low: ~{token_count} (typical: 1500-2500)")

        # Check required sections (case-insensitive partial match)
        prompt_upper = prompt_text.upper()
        has_required = True
        for section in self.REQUIRED_SECTIONS:
            if section not in prompt_upper:
                has_required = False
                errors.append(f"Missing required section: {section}")

        # Check recommended sections
        for section in self.RECOMMENDED_SECTIONS:
            if section not in prompt_upper:
                warnings.append(f"Missing recommended section: {section}")

        # Check encoding issues
        encoding_ok = True
        encoding_issues = [
            ("a]!", "INR symbol"),  # Rupee symbol mojibake
            ("\xc3\xa2\xe2\x82\xac\xe2\x84\xa2", "apostrophe"),  # Apostrophe mojibake
            ("\xc3\x83\xc2\xa9", "accented e"),  # Accented characters mojibake
        ]
        for broken, correct in encoding_issues:
            if broken in prompt_text:
                encoding_ok = False
                errors.append(f"Encoding issue detected: '{broken}' should be '{correct}'")

        # Check for common prompt issues
        if "{{" in prompt_text or "}}" in prompt_text:
            warnings.append("Contains placeholder syntax {{ }} - ensure variables are filled")

        if "TODO" in prompt_text.upper() or "FIXME" in prompt_text.upper():
            warnings.append("Contains TODO/FIXME markers - review before deploying")

        # Check for Think mode format
        if "<think>" not in prompt_text.lower() and "think" in prompt_text.lower():
            warnings.append("Mentions 'think' but no <think> tag example found")

        return PromptValidationResult(
            is_valid=len(errors) == 0,
            token_count=token_count,
            has_required_sections=has_required,
            encoding_ok=encoding_ok,
            errors=errors,
            warnings=warnings
        )

    def parse_claude_output(self, output_text: str) -> ParsedClaudeOutput:
        """
        Parse Claude's analysis output to extract components.

        Looks for:
        - System prompt (in code blocks or after specific headers)
        - Extracted patterns
        - Key insights
        - Recommendations
        """
        result = ParsedClaudeOutput()

        # Try to extract system prompt from code blocks
        code_block_pattern = r'```(?:text|markdown)?\s*(.*?)```'
        code_blocks = re.findall(code_block_pattern, output_text, re.DOTALL)

        for block in code_blocks:
            # Check if this looks like a system prompt
            if any(section in block.upper() for section in ["ROLE", "PRODUCT KNOWLEDGE", "PATTERN"]):
                result.system_prompt = block.strip()
                break

        # If no code block, try to find section after "System Prompt" header
        if not result.system_prompt:
            prompt_section_pattern = r'(?:System Prompt|SYSTEM PROMPT|Final Prompt)[:\s]*\n+(.*?)(?:\n##|\n#|\Z)'
            match = re.search(prompt_section_pattern, output_text, re.DOTALL | re.IGNORECASE)
            if match:
                result.system_prompt = match.group(1).strip()

        # Extract patterns (looking for numbered or bulleted pattern lists)
        pattern_section = re.search(
            r'(?:Patterns?|PATTERNS?)[:\s]*\n+(.*?)(?:\n##|\n#|\Z)',
            output_text, re.DOTALL | re.IGNORECASE
        )
        if pattern_section:
            pattern_text = pattern_section.group(1)
            # Extract individual patterns
            pattern_items = re.findall(r'(?:\d+\.|[-*])\s*\*?\*?([^:\n]+)\*?\*?[:\s]*(.*?)(?=(?:\d+\.|[-*])|\Z)',
                                       pattern_text, re.DOTALL)
            for name, description in pattern_items:
                if name.strip():
                    result.patterns.append({
                        "name": name.strip(),
                        "description": description.strip()[:500]
                    })

        # Extract insights
        insights_section = re.search(
            r'(?:Key Insights?|INSIGHTS?|Findings?)[:\s]*\n+(.*?)(?:\n##|\n#|\Z)',
            output_text, re.DOTALL | re.IGNORECASE
        )
        if insights_section:
            insight_text = insights_section.group(1)
            insight_items = re.findall(r'(?:\d+\.|[-*])\s*(.+?)(?=(?:\d+\.|[-*])|\n\n|\Z)',
                                       insight_text, re.DOTALL)
            result.insights = [i.strip() for i in insight_items if i.strip()][:10]

        # Extract recommendations
        rec_section = re.search(
            r'(?:Recommendations?|RECOMMENDATIONS?|Suggestions?)[:\s]*\n+(.*?)(?:\n##|\n#|\Z)',
            output_text, re.DOTALL | re.IGNORECASE
        )
        if rec_section:
            rec_text = rec_section.group(1)
            rec_items = re.findall(r'(?:\d+\.|[-*])\s*(.+?)(?=(?:\d+\.|[-*])|\n\n|\Z)',
                                   rec_text, re.DOTALL)
            result.recommendations = [r.strip() for r in rec_items if r.strip()][:10]

        return result

    async def import_new_system_prompt(
        self,
        prompt_text: str,
        version: str,
        source: str = "manual_claude_max",
        notes: str = ""
    ) -> Dict:
        """
        Save new system prompt to database.

        Args:
            prompt_text: The new prompt content
            version: Version string (e.g., "3.1.0")
            source: "manual_claude_max" or "auto_api"
            notes: Changelog/notes about this version

        Returns:
            Saved prompt record dict
        """
        # Validate first
        validation = self.validate_prompt_format(prompt_text)
        if not validation.is_valid:
            raise ValueError(f"Invalid prompt: {'; '.join(validation.errors)}")

        # Deactivate current active prompt
        await self.db.execute(
            PromptVersion.__table__.update()
            .where(PromptVersion.is_active == True)
            .values(is_active=False)
        )

        # Create new prompt version
        new_prompt = PromptVersion(
            version=version,
            version_type="manual",
            system_prompt=prompt_text,
            change_summary=notes or f"Manual import from {source}",
            generated_by=source,
            is_active=True,
            activated_at=datetime.utcnow(),
            created_at=datetime.utcnow(),
        )

        self.db.add(new_prompt)
        await self.db.commit()
        await self.db.refresh(new_prompt)

        logger.info(
            "Imported new system prompt",
            version=version,
            source=source,
            token_count=validation.token_count
        )

        return {
            "id": str(new_prompt.id),
            "version": new_prompt.version,
            "is_active": new_prompt.is_active,
            "token_count": validation.token_count,
            "created_at": new_prompt.created_at.isoformat() if new_prompt.created_at else None,
            "warnings": validation.warnings
        }

    async def suggest_next_version(self, current_version: Optional[str] = None) -> Dict:
        """
        Suggest next version number based on current version.

        Returns both minor and major version suggestions.
        """
        if not current_version:
            # Get current active version from DB
            result = await self.db.execute(
                select(PromptVersion)
                .where(PromptVersion.is_active == True)
                .limit(1)
            )
            prompt = result.scalar_one_or_none()
            current_version = prompt.version if prompt else "1.0.0"

        try:
            parts = current_version.split(".")
            major = int(parts[0]) if len(parts) > 0 else 1
            minor = int(parts[1]) if len(parts) > 1 else 0
            patch = int(parts[2]) if len(parts) > 2 else 0
        except (ValueError, IndexError):
            major, minor, patch = 1, 0, 0

        return {
            "current_version": current_version,
            "suggested_minor": f"{major}.{minor + 1}.0",
            "suggested_patch": f"{major}.{minor}.{patch + 1}",
            "suggested_major": f"{major + 1}.0.0"
        }

    async def get_version_history(self, limit: int = 10) -> List[Dict]:
        """
        Get recent version history for reference.
        """
        result = await self.db.execute(
            select(PromptVersion)
            .order_by(desc(PromptVersion.created_at))
            .limit(limit)
        )
        versions = result.scalars().all()

        return [
            {
                "id": str(v.id),
                "version": v.version,
                "is_active": v.is_active,
                "change_summary": v.change_summary,
                "generated_by": v.generated_by,
                "created_at": v.created_at.isoformat() if v.created_at else None,
                "conversations_handled": v.conversations_handled or 0,
                "conversion_rate": v.conversion_rate
            }
            for v in versions
        ]
