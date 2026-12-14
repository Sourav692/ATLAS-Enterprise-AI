SELECT id, question, status FROM approvals ORDER BY created_at DESC LIMIT 1;

-- SELECT action, detail FROM audit_events WHERE action = 'approval_requested' ORDER BY created_at DESC LIMIT 1;