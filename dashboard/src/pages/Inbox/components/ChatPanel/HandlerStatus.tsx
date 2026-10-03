import { useQuery } from '@tanstack/react-query';
import { Bot, UserRound, PauseCircle, Workflow, CircleHelp, CircleCheck } from 'lucide-react';
import clsx from 'clsx';
import { miraApi } from '../../../../services/miraApi';
import MiraHandlingNotice from './MiraHandlingNotice';

/** Server ownership, independent of the last message author or assignment badge. */
export default function HandlerStatus({ conversationId }: { conversationId: string }) {
  const query = useQuery({ queryKey: ['conversation', conversationId, 'handler'],
    queryFn: () => miraApi.handler(conversationId), refetchInterval: 15000, staleTime: 5000, retry: 1 });
  const data = query.isError ? undefined : query.data;
  const state = data?.state;
  const Icon = state === 'mira' ? Bot : state === 'human' ? UserRound : state === 'flow' ? Workflow
    : state === 'paused' ? PauseCircle : state === 'closed' ? CircleCheck : CircleHelp;
  const label = data?.label || (query.isPending ? 'Checking handler…' : 'Handler status unavailable');
  const detail = data?.detail || 'Unable to confirm who is handling this conversation. Refresh to check again.';
  return <div data-testid="conversation-handler" role="status" title={detail}
    className="flex min-h-8 shrink-0 flex-wrap items-center gap-x-2 gap-y-1 border-b border-hairline bg-surface px-3 py-1 text-xs">
    <span className={clsx('inline-flex shrink-0 items-center gap-1.5 rounded-full px-2 py-0.5 font-medium',
      state === 'mira' ? 'bg-indigo-50 text-indigo-700' : state === 'human' ? 'bg-sky-50 text-sky-700'
      : ['paused', 'unavailable', 'flow'].includes(state || '') ? 'bg-amber-50 text-amber-800' : 'bg-slate-100 text-slate-600')}>
      <Icon className="h-3.5 w-3.5" aria-hidden="true" />{label}
    </span>
    {data?.assigned_to && <span className="min-w-0 truncate text-ink-muted">{state === 'mira' ? 'Team owner: ' : ''}{data.assigned_to}</span>}
    {data?.needs_attention && <span className="ml-auto shrink-0 text-amber-700">Team attention</span>}
    {data?.handling?.enabled && data.handling.mode !== 'auto' && <div className="w-full"><MiraHandlingNotice handling={data.handling} compact /></div>}
  </div>;
}
