import { useEffect, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { getOrderAttachmentBlob } from '../../services/api';

/** Receipts stay behind staff authentication; never expose a public upload URL. */
export default function PaymentProofPreview({ id, compact = false }: { id: string; compact?: boolean }) {
  const { data, isPending, isError, refetch } = useQuery({
    queryKey: ['order-attachment', id, 'blob'],
    queryFn: ({ signal }) => getOrderAttachmentBlob(id, signal),
    staleTime: 60_000,
  });
  const [objectUrl, setObjectUrl] = useState<{ blob: Blob; url: string } | null>(null);
  useEffect(() => {
    if (!data) return;
    const url = URL.createObjectURL(data);
    setObjectUrl({ blob: data, url });
    return () => URL.revokeObjectURL(url);
  }, [data]);
  const url = objectUrl && objectUrl.blob === data ? objectUrl.url : null;
  if (isError) return <button type="button" onClick={() => refetch()} className="text-xs underline text-amber-800">Retry loading screenshot</button>;
  if (isPending || !url) return <p className="text-xs text-gray-500">Loading screenshot…</p>;
  return <a href={url} target="_blank" rel="noopener noreferrer" className="block rounded-lg focus-visible:outline focus-visible:outline-2 focus-visible:outline-blue-500">
    {data?.type.startsWith('image/') ? <img src={url} alt="Customer payment screenshot" className={compact ? 'h-28 w-full object-contain rounded-lg bg-white' : 'max-h-56 w-auto max-w-full object-contain rounded-lg border border-amber-200 bg-white'} /> : null}
    <span className="text-xs underline text-amber-800">{compact ? 'Payment screenshot' : 'Open original screenshot'}</span>
  </a>;
}
