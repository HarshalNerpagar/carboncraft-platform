import { useState } from 'react';
import { GraduationCap } from 'lucide-react';
import { retirePilotLesson } from '../../../../services/agentPilotApi';
import type { MiraEntry } from '../../../../services/miraApi';

type Lesson = NonNullable<NonNullable<MiraEntry['result']>['lesson']>;

/** What a staff reply taught Mira. A live lesson can be undone by an admin; a candidate waits for review. */
export default function MiraLessonNote({ lesson, canUndo }: { lesson: Lesson; canUndo: boolean }) {
  const [state, setState] = useState<'idle' | 'busy' | 'undone' | 'failed'>('idle');
  const removed = state === 'undone' || lesson.status === 'retired';
  const live = lesson.status === 'live' && !removed;
  const undo = async () => {
    setState('busy');
    try { await retirePilotLesson(lesson.id, 'Undone from the chat panel'); setState('undone'); } catch { setState('failed'); }
  };
  const tone = removed ? 'border-slate-200 bg-slate-50 text-slate-500' : live ? 'border-emerald-100 bg-emerald-50 text-emerald-900' : 'border-amber-100 bg-amber-50 text-amber-900';
  return <div role="status" className={`flex items-start gap-2 rounded-lg border px-3 py-2 text-xs leading-relaxed ${tone}`}>
    <GraduationCap aria-hidden="true" size={14} className="mt-0.5 shrink-0" />
    <p className="min-w-0 flex-1 break-words"><span className="font-semibold">{removed ? 'Lesson removed:' : live ? 'Learned for all chats:' : 'Sent for review:'}</span> {lesson.lesson}
      {state === 'failed' && <span role="alert" className="ml-1 text-red-700">Could not undo. Retire it from the learning review.</span>}</p>
    {live && canUndo && <button type="button" disabled={state === 'busy'} onClick={() => void undo()} className="shrink-0 rounded-md border border-emerald-200 bg-white px-2 py-1 font-medium text-emerald-800 hover:bg-emerald-100 disabled:opacity-40">Undo</button>}
  </div>;
}
