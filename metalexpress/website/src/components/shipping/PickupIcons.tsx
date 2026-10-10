import { ArrowRight, CheckIcon as Check, LockIcon as Lock } from '@/components/Icons';
type Props = { size?: number; className?: string };
export function ArrowRightIcon({ size = 20, className }: Props) { return <ArrowRight width={size} height={size} className={className} aria-hidden />; }
export function CheckIcon({ size = 20, className }: Props) { return <Check width={size} height={size} className={className} aria-hidden />; }
export function LockIcon({ size = 20, className }: Props) { return <Lock width={size} height={size} className={className} aria-hidden />; }
export function AlertTriangleIcon({ size = 20, className }: Props) {
  return <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" className={className} aria-hidden><path d="m10.3 3.8-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.7-3.2l-8-14a2 2 0 0 0-3.4 0Z" /><path d="M12 9v4M12 17h.01" /></svg>;
}
