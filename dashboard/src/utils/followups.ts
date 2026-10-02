import type { PilotFollowup } from '../services/agentPilotApi';

export const followupTime = (value: string) => new Date(value).toLocaleString('en-IN', {
  day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit', timeZone: 'Asia/Kolkata',
});
export const followupPending = (item: PilotFollowup) => ['scheduled', 'queued', 'needs_review'].includes(item.status);
export function orderedFollowups(items: PilotFollowup[]) {
  return [...items].sort((a, b) => {
    const active = Number(followupPending(b)) - Number(followupPending(a));
    if (active) return active;
    return followupPending(a) ? a.due_at.localeCompare(b.due_at) : (b.created_at || b.due_at).localeCompare(a.created_at || a.due_at);
  });
}
export const nextFollowup = (items: PilotFollowup[] = []) => orderedFollowups(items).find(followupPending);
