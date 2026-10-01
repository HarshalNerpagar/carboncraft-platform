import { useLayoutEffect, useRef, type TextareaHTMLAttributes } from 'react';

/** Grow only this editor; the conversation retains a single independent viewport. */
export default function MiraTextarea(props: TextareaHTMLAttributes<HTMLTextAreaElement>) {
  const ref = useRef<HTMLTextAreaElement>(null);
  useLayoutEffect(() => {
    const node = ref.current;
    if (!node) return;
    node.style.height = 'auto';
    node.style.height = `${Math.min(240, Math.max(64, node.scrollHeight))}px`;
  }, [props.value]);
  return <textarea {...props} ref={ref} rows={2} />;
}
