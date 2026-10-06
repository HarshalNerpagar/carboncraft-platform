import { useQuery } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import { getForwardPickups } from '../../services/agentPilotApi';
import { ForwardPickupSummary } from '../ForwardPickupPilot';

export default function InboundPickupPanel({ orderId }: { orderId: string }) {
  const query = useQuery({ queryKey: ['forward-pickups', 'order', orderId], queryFn: () => getForwardPickups(orderId), refetchInterval: 15000 });
  const intent = query.data?.intents.find(row => row.order_id === orderId);
  if (query.isLoading) return <p role="status" className="text-xs text-gray-500">Checking inbound collection…</p>;
  if (query.isError) return <p role="alert" className="text-xs text-amber-800">Inbound collection status unavailable. <button className="underline" onClick={() => void query.refetch()}>Retry</button></p>;
  if (!intent) return null;
  return <section aria-label="Original card collection"><div className="flex flex-wrap justify-between gap-2"><h3 className="text-sm font-semibold text-gray-900">Original card · inbound collection</h3><Link to="/pickups" className="text-xs text-primary-700 underline">Collection desk</Link></div><ForwardPickupSummary intent={intent} /><p className="mt-2 text-xs text-gray-500">This tracking is for the original card coming to CarbonCraft. The finished-card delivery is recorded separately below.</p></section>;
}
