-- Reset Failed Training Conversation Analyses
-- Run this AFTER applying migration fix_analysis_column_sizes
--
-- Purpose: Reset all FAILED conversations to PENDING so they can be retried
--          with the new expanded column sizes and validation layer.
--
-- Usage:
--   docker exec carboncraft_postgres psql -U carboncraft -d carboncraft_db -f /tmp/reset_failed_analyses.sql
--   OR copy and paste into psql session

-- First, check current status counts (informational)
SELECT
    'BEFORE RESET' as status_phase,
    analysis_status,
    COUNT(*) as count
FROM training_conversations
GROUP BY analysis_status
ORDER BY analysis_status;

-- Reset all FAILED conversations to PENDING
UPDATE training_conversations
SET
    analysis_status = 'PENDING',
    analyzed_at = NULL,
    processing_started_at = NULL,
    last_heartbeat_at = NULL,
    processing_worker_id = NULL
WHERE analysis_status = 'FAILED';

-- Also reset any PROCESSING conversations that appear stuck
-- (no heartbeat in last 30 minutes)
UPDATE training_conversations
SET
    analysis_status = 'PENDING',
    analyzed_at = NULL,
    processing_started_at = NULL,
    last_heartbeat_at = NULL,
    processing_worker_id = NULL
WHERE analysis_status = 'PROCESSING'
  AND (
    last_heartbeat_at IS NULL
    OR last_heartbeat_at < NOW() - INTERVAL '30 minutes'
  );

-- Show results after reset
SELECT
    'AFTER RESET' as status_phase,
    analysis_status,
    COUNT(*) as count
FROM training_conversations
GROUP BY analysis_status
ORDER BY analysis_status;

-- Show analysis success metrics
SELECT
    (SELECT COUNT(DISTINCT conversation_id) FROM conversation_analyses) as analyzed,
    (SELECT COUNT(*) FROM training_conversations) as total,
    ROUND(
        100.0 * (SELECT COUNT(DISTINCT conversation_id) FROM conversation_analyses) /
        NULLIF((SELECT COUNT(*) FROM training_conversations), 0),
        2
    ) as success_rate_percent;

-- Show recent error types if error_logs table exists
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM information_schema.tables WHERE table_name = 'error_logs') THEN
        RAISE NOTICE 'Recent error types (last 24 hours):';
        EXECUTE '
            SELECT error_type, COUNT(*) as count
            FROM error_logs
            WHERE occurred_at > NOW() - INTERVAL ''24 hours''
            GROUP BY error_type
            ORDER BY count DESC
            LIMIT 10
        ';
    END IF;
END $$;
