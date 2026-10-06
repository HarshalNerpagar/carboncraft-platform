import { useState } from 'react';
import { Link } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { getPickupTasks, updatePickupTask } from '../services/agentPilotApi';
import type { PickupTask } from '../services/agentPilotApi';
import ForwardPickupPilot, { ForwardPickupSummary } from './ForwardPickupPilot';

const labels: Record<string, string> = { awaiting_address: 'Waiting for address', verify_address: 'Call to verify address', ready_for_booking: 'Ready for pickup booking', on_hold: 'Payment / order review', dtdc_trial: 'DTDC trial · carrier review' };

export function PickupRow({ task }: { task: PickupTask }) {
  const [note, setNote] = useState('');
  const client = useQueryClient();
  const mutation = useMutation({
    mutationFn: (action: 'verify_address' | 'complete') => updatePickupTask(task.id, action, note),
    onSuccess: () => { setNote(''); client.invalidateQueries({ queryKey: ['pickup-tasks'] }); },
  });
  const canAct = !task.forward_intent && ['verify_address', 'ready_for_booking'].includes(task.status);
  return <div className="rounded-xl border border-gray-200 p-4">
    <div className="flex flex-wrap items-start justify-between gap-3">
      <div><Link to={`/orders?order=${task.order_id}`} className="font-semibold text-primary-600">{task.order_number}</Link><p className="mt-1 text-sm text-gray-600">{task.customer_name || 'Customer'} · {task.phone || 'No phone saved'}</p></div>
      <span className="rounded-full bg-amber-50 px-3 py-1 text-xs font-medium text-amber-800">{task.forward_intent ? 'Automated collection' : labels[task.status] || task.status}</span>
    </div>
    {task.forward_intent ? <ForwardPickupSummary intent={task.forward_intent} /> : <p className="mt-3 text-sm text-gray-600">{task.status === 'awaiting_address' ? 'The secure order-details form collects the address. Do not book collection yet.' : task.status === 'verify_address' ? 'Open the order, call the customer and verify that the saved address is also the pickup address.' : task.status === 'ready_for_booking' ? 'Address verified. Arrange customer-to-workshop collection and record the courier reference below.' : task.status === 'dtdc_trial' ? 'Review the DTDC trial result below. Booking acceptance and doorstep collection are separate; resolve this trial before arranging another courier.' : 'Review payment and order eligibility before proceeding.'}</p>}
    {task.notice_state === 'unknown' && <p className="mt-2 text-sm text-red-700">Pickup message delivery is uncertain. Check the chat before resending.</p>}
    {task.note && <p className="mt-2 text-sm text-gray-500">Last update: {task.note}</p>}
    {canAct && <form className="mt-3 flex flex-col gap-2 sm:flex-row" onSubmit={e => { e.preventDefault(); mutation.mutate(task.status === 'verify_address' ? 'verify_address' : 'complete'); }}>
      <input aria-label={`Pickup update for ${task.order_number}`} value={note} onChange={e => setNote(e.target.value)} minLength={5} maxLength={1200} required placeholder={task.status === 'verify_address' ? 'Call outcome and pickup address confirmation' : 'Courier reference and booking details'} className="min-w-0 flex-1 rounded-lg border border-gray-300 px-3 py-2 text-sm" />
      <button disabled={mutation.isPending || note.trim().length < 5} className="rounded-lg bg-primary-600 px-3 py-2 text-sm font-medium text-white disabled:opacity-50">{mutation.isPending ? 'Saving…' : task.status === 'verify_address' ? 'Address verified' : 'Record booking'}</button>
    </form>}
    {mutation.isError && <p role="alert" className="mt-2 text-sm text-red-700">Could not save. Refresh the order and check the address and payment before trying again.</p>}
  </div>;
}

export default function PickupQueue() {
  const query = useQuery({ queryKey: ['pickup-tasks'], queryFn: getPickupTasks, refetchInterval: 30000 });
  return <div className="space-y-4"><ForwardPickupPilot /><section className="rounded-2xl border border-gray-200 bg-white p-4 sm:p-6" aria-label="Pickup requests">
    <h2 className="text-base font-semibold text-gray-900">Pickup requests</h2>
    <p className="mt-1 text-sm text-gray-500">Paid pickup add-ons. Automated collections show their own inbound status. Other requests retain the staff verification workflow.</p>
    {query.isError ? <p role="alert" className="mt-3 text-sm text-red-700">Could not load pickup requests. <button onClick={() => query.refetch()} className="underline">Retry</button></p> : query.isLoading ? <p className="mt-3 text-sm text-gray-500">Loading pickup requests…</p> : query.data?.length ? <div className="mt-4 grid gap-3 lg:grid-cols-2">{query.data.map(task => <PickupRow key={task.id} task={task} />)}</div> : <p className="mt-3 text-sm text-gray-500">No pickup requests need action.</p>}
  </section></div>;
}
