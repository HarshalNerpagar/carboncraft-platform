"""
Scratchpad Stream Processor

Filters hidden reasoning from Claude CLI stream-json output.
Separates internal analysis blocks from customer-facing responses.

The scratchpad content is stored for learning system analysis,
enabling pattern extraction from successful reasoning chains.
"""

import json
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import AsyncIterator, Optional, List, Dict, Any
from enum import Enum

import structlog

logger = structlog.get_logger(__name__)


class ScratchpadMarkerType(Enum):
    """Types of internal reasoning markers."""
    INTERNAL_ANALYSIS = "internal_analysis"
    THOUGHT = "thought"
    OBSERVATION = "observation"
    REFLECTION = "reflection"
    PLAN = "plan"


@dataclass
class ScratchpadContent:
    """Container for extracted scratchpad content."""
    raw_content: str
    marker_type: ScratchpadMarkerType
    timestamp: datetime = field(default_factory=lambda: datetime.now(timezone.utc))

    # Parsed fields (populated by parse())
    intent: Optional[str] = None
    emotion: Optional[str] = None
    stage: Optional[str] = None
    concerns: List[str] = field(default_factory=list)
    strategy: Optional[str] = None
    psychological_signals: Dict[str, Any] = field(default_factory=dict)

    def parse(self) -> "ScratchpadContent":
        """Parse the raw content to extract structured fields."""
        content = self.raw_content.lower()

        # Extract intent
        if "intent:" in content:
            match = re.search(r'intent:\s*([^\n]+)', content, re.IGNORECASE)
            if match:
                self.intent = match.group(1).strip()

        # Extract emotion
        if "emotion" in content or "feeling" in content:
            match = re.search(r'(?:emotion|feeling|emotional state):\s*([^\n]+)', content, re.IGNORECASE)
            if match:
                self.emotion = match.group(1).strip()

        # Extract stage
        stage_patterns = [
            r'(?:buying )?stage:\s*([^\n]+)',
            r'stage:\s*([^\n]+)',
        ]
        for pattern in stage_patterns:
            match = re.search(pattern, content, re.IGNORECASE)
            if match:
                self.stage = match.group(1).strip()
                break

        # Extract concerns
        if "concern" in content:
            matches = re.findall(r'concern[s]?:\s*([^\n]+)', content, re.IGNORECASE)
            self.concerns = [m.strip() for m in matches]

        # Extract strategy
        if "strategy" in content or "approach" in content:
            match = re.search(r'(?:strategy|approach|best approach):\s*([^\n]+)', content, re.IGNORECASE)
            if match:
                self.strategy = match.group(1).strip()

        # Detect psychological signals
        psych_signals = {
            "excitement": any(w in content for w in ["excited", "wow", "amazing", "eager"]),
            "hesitation": any(w in content for w in ["hesitant", "unsure", "thinking", "sochta"]),
            "skepticism": any(w in content for w in ["skeptical", "doubt", "pakka", "guarantee"]),
            "ready_to_buy": any(w in content for w in ["ready", "order", "payment", "qr"]),
            "price_concern": any(w in content for w in ["expensive", "costly", "price", "budget"]),
            "trust_concern": any(w in content for w in ["trust", "scam", "safe", "genuine"]),
        }
        self.psychological_signals = {k: v for k, v in psych_signals.items() if v}

        return self


@dataclass
class ProcessedStream:
    """Result of processing a Claude CLI stream."""
    visible_response: str
    scratchpad_contents: List[ScratchpadContent]
    total_tokens: int = 0
    processing_time_ms: int = 0

    @property
    def scratchpad_text(self) -> str:
        """Combined scratchpad text."""
        return "\n---\n".join(s.raw_content for s in self.scratchpad_contents)

    @property
    def psychological_summary(self) -> Dict[str, Any]:
        """Aggregated psychological signals from all scratchpads."""
        summary = {}
        for content in self.scratchpad_contents:
            for key, value in content.psychological_signals.items():
                if value:
                    summary[key] = True
        return summary


class ScratchpadStreamProcessor:
    """
    Filter hidden reasoning from Claude CLI stream-json output.

    Separates internal analysis blocks from customer-facing responses
    and stores scratchpad content for learning system analysis.
    """

    # Markers for internal reasoning blocks
    INTERNAL_MARKERS = [
        ('<internal_analysis>', '</internal_analysis>'),
        ('<thought>', '</thought>'),
        ('<observation>', '</observation>'),
        ('<reflection>', '</reflection>'),
        ('<plan>', '</plan>'),
        ('<thinking>', '</thinking>'),
        ('<reasoning>', '</reasoning>'),
        ('<analysis>', '</analysis>'),
    ]

    # ALL possible closing tags (for fuzzy matching mismatched pairs)
    # CRITICAL: Claude sometimes opens with <internal_analysis> but closes with </analysis>
    ALL_CLOSING_TAGS = [
        '</internal_analysis>',
        '</analysis>',
        '</thinking>',
        '</thought>',
        '</observation>',
        '</reflection>',
        '</plan>',
        '</reasoning>',
        '</internal>',
    ]

    # Map markers to types
    MARKER_TYPE_MAP = {
        '<internal_analysis>': ScratchpadMarkerType.INTERNAL_ANALYSIS,
        '<thought>': ScratchpadMarkerType.THOUGHT,
        '<observation>': ScratchpadMarkerType.OBSERVATION,
        '<reflection>': ScratchpadMarkerType.REFLECTION,
        '<plan>': ScratchpadMarkerType.PLAN,
    }

    def __init__(self):
        """Initialize the scratchpad processor."""
        self._buffer = ""
        self._scratchpads: List[ScratchpadContent] = []
        self._in_internal_block = False
        self._current_marker_type: Optional[ScratchpadMarkerType] = None
        self._internal_buffer = ""

    def reset(self):
        """Reset processor state for new stream."""
        self._buffer = ""
        self._scratchpads = []
        self._in_internal_block = False
        self._current_marker_type = None
        self._internal_buffer = ""

    async def process_stream(
        self,
        stream: AsyncIterator[str]
    ) -> ProcessedStream:
        """
        Process a streaming response and separate visible/hidden content.

        Args:
            stream: Async iterator of text chunks from Claude CLI

        Returns:
            ProcessedStream with visible response and scratchpad contents
        """
        import time
        start_time = time.time()

        self.reset()
        visible_chunks = []

        async for chunk in stream:
            visible_chunk = self._process_chunk(chunk)
            if visible_chunk:
                visible_chunks.append(visible_chunk)

        # Finalize any remaining internal block
        if self._in_internal_block and self._internal_buffer:
            scratchpad = ScratchpadContent(
                raw_content=self._internal_buffer.strip(),
                marker_type=self._current_marker_type or ScratchpadMarkerType.INTERNAL_ANALYSIS
            )
            scratchpad.parse()
            self._scratchpads.append(scratchpad)

        processing_time_ms = int((time.time() - start_time) * 1000)

        result = ProcessedStream(
            visible_response="".join(visible_chunks),
            scratchpad_contents=self._scratchpads,
            processing_time_ms=processing_time_ms
        )

        logger.debug(
            "Stream processed",
            visible_length=len(result.visible_response),
            scratchpad_count=len(result.scratchpad_contents),
            psych_signals=result.psychological_summary,
            processing_time_ms=processing_time_ms
        )

        return result

    def _process_chunk(self, chunk: str) -> str:
        """
        Process a single chunk of text.

        Returns the visible portion of the chunk.
        """
        if not chunk:
            return ""

        self._buffer += chunk
        visible_parts = []

        while True:
            if self._in_internal_block:
                # Look for ANY closing marker (fuzzy matching for mismatched tags)
                # CRITICAL: Claude sometimes opens with <internal_analysis> but closes
                # with </analysis> - we must catch ALL possible closing tags
                end_marker = None
                end_pos = -1

                # Search case-insensitively for any closing tag
                buffer_lower = self._buffer.lower()
                for closing_tag in self.ALL_CLOSING_TAGS:
                    pos = buffer_lower.find(closing_tag.lower())
                    if pos != -1 and (end_pos == -1 or pos < end_pos):
                        # Find the actual tag in original case for proper length
                        end_marker = closing_tag
                        end_pos = pos

                if end_pos != -1:
                    # Found closing marker
                    self._internal_buffer += self._buffer[:end_pos]

                    # Store scratchpad content
                    scratchpad = ScratchpadContent(
                        raw_content=self._internal_buffer.strip(),
                        marker_type=self._current_marker_type or ScratchpadMarkerType.INTERNAL_ANALYSIS
                    )
                    scratchpad.parse()
                    self._scratchpads.append(scratchpad)

                    # Reset internal state
                    self._buffer = self._buffer[end_pos + len(end_marker):]
                    self._in_internal_block = False
                    self._current_marker_type = None
                    self._internal_buffer = ""
                else:
                    # No closing marker yet, buffer entire chunk
                    self._internal_buffer += self._buffer
                    self._buffer = ""
                    break
            else:
                # Look for opening marker (case-insensitive)
                start_marker = None
                start_pos = -1
                actual_marker_len = 0

                buffer_lower = self._buffer.lower()
                for start, end in self.INTERNAL_MARKERS:
                    pos = buffer_lower.find(start.lower())
                    if pos != -1 and (start_pos == -1 or pos < start_pos):
                        start_marker = start
                        start_pos = pos
                        actual_marker_len = len(start)

                if start_pos != -1:
                    # Found opening marker - emit visible content before it
                    if start_pos > 0:
                        visible_parts.append(self._buffer[:start_pos])

                    # Enter internal block
                    self._in_internal_block = True
                    self._current_marker_type = self.MARKER_TYPE_MAP.get(
                        start_marker,
                        ScratchpadMarkerType.INTERNAL_ANALYSIS
                    )
                    self._buffer = self._buffer[start_pos + actual_marker_len:]
                else:
                    # No marker found, emit all as visible
                    visible_parts.append(self._buffer)
                    self._buffer = ""
                    break

        return "".join(visible_parts)

    def process_complete_response(self, response: str) -> ProcessedStream:
        """
        Process a complete (non-streaming) response.

        CRITICAL: Uses fuzzy matching to catch mismatched tags.
        Claude sometimes opens with <internal_analysis> but closes with </analysis>.

        Args:
            response: Complete response text from Claude

        Returns:
            ProcessedStream with visible response and scratchpad contents
        """
        self.reset()

        visible_text = response
        scratchpads = []

        # Track extraction iterations to prevent infinite loops
        max_iterations = 100
        iteration = 0

        # Keep extracting blocks until no more are found
        while iteration < max_iterations:
            iteration += 1

            # Find the earliest opening marker (case-insensitive)
            visible_lower = visible_text.lower()
            best_start_pos = -1
            best_start_marker = None
            best_marker_type = None

            for start_marker, _ in self.INTERNAL_MARKERS:
                pos = visible_lower.find(start_marker.lower())
                if pos != -1 and (best_start_pos == -1 or pos < best_start_pos):
                    best_start_pos = pos
                    best_start_marker = start_marker
                    best_marker_type = self.MARKER_TYPE_MAP.get(
                        start_marker,
                        ScratchpadMarkerType.INTERNAL_ANALYSIS
                    )

            if best_start_pos == -1:
                # No more opening markers found
                break

            # Find ANY closing marker after this opening (fuzzy matching)
            search_start = best_start_pos + len(best_start_marker)
            best_end_pos = -1
            best_end_marker = None

            for closing_tag in self.ALL_CLOSING_TAGS:
                pos = visible_lower.find(closing_tag.lower(), search_start)
                if pos != -1 and (best_end_pos == -1 or pos < best_end_pos):
                    best_end_pos = pos
                    best_end_marker = closing_tag

            if best_end_pos == -1:
                # No closing marker found - remove the orphan opening tag
                logger.warning(
                    "Orphan opening tag found, removing",
                    tag=best_start_marker,
                )
                visible_text = (
                    visible_text[:best_start_pos] +
                    visible_text[best_start_pos + len(best_start_marker):]
                )
                continue

            # Extract internal content
            internal_content = visible_text[search_start:best_end_pos]

            scratchpad = ScratchpadContent(
                raw_content=internal_content.strip(),
                marker_type=best_marker_type
            )
            scratchpad.parse()
            scratchpads.append(scratchpad)

            # Log if we detected a mismatched tag pair
            expected_close = None
            for start, end in self.INTERNAL_MARKERS:
                if start == best_start_marker:
                    expected_close = end
                    break

            if expected_close and best_end_marker.lower() != expected_close.lower():
                logger.warning(
                    "Mismatched tag pair detected and handled",
                    open_tag=best_start_marker,
                    expected_close=expected_close,
                    actual_close=best_end_marker,
                )

            # Remove the entire block from visible text
            visible_text = (
                visible_text[:best_start_pos] +
                visible_text[best_end_pos + len(best_end_marker):]
            )

        # Final cleanup: remove any orphan standalone tags
        orphan_pattern = r'</?(?:internal_analysis|thought|observation|reflection|plan|thinking|reasoning|analysis|internal)>'
        visible_text = re.sub(orphan_pattern, '', visible_text, flags=re.IGNORECASE)

        # Clean up extra whitespace
        visible_text = re.sub(r'\n{3,}', '\n\n', visible_text).strip()

        return ProcessedStream(
            visible_response=visible_text,
            scratchpad_contents=scratchpads
        )


# Singleton instance for convenience
_processor: Optional[ScratchpadStreamProcessor] = None


def get_scratchpad_processor() -> ScratchpadStreamProcessor:
    """Get or create the global scratchpad processor."""
    global _processor
    if _processor is None:
        _processor = ScratchpadStreamProcessor()
    return _processor
