import { useNavigate } from 'react-router-dom';
import { Inbox, Layers, Sparkles } from 'lucide-react';
import { useSummary } from '../hooks';
import { cx, greeting, initials, PIPELINE, SIDE, todayLabel, useOps } from '../lib';
import { Empty, OrderTile, Skeleton } from '../ui';

export default function Today() {
  const { me, stage } = useOps();
  const navigate = useNavigate();
  const { data, isLoading, isError, refetch } = useSummary();
  const first = me.staff.display_name.split(' ')[0];
  const counts = data?.counts ?? {};
  const rail = [...PIPELINE.filter((s) => s !== 'delivered' || (counts[s] ?? 0) > 0), ...SIDE.filter((s) => (counts[s] ?? 0) > 0)];

  return (
    <>
      <div className="o-top">
        <span>{todayLabel()}</span>
        <span className="o-avatar" aria-label={me.staff.display_name}>{initials(me.staff.display_name)}</span>
      </div>
      <h1 className="o-hello">{greeting(first)}</h1>
      <p className="o-sub">
        {data ? (
          data.total_live === 0 ? 'The board is empty right now.'
            : `${data.total_live} live ${data.total_live === 1 ? 'order' : 'orders'}${data.stuck ? `, ${data.stuck} stuck for more than 3 days` : ''}.`
        ) : ' '}
      </p>

      <nav className="o-rail" aria-label="Orders per stage">
        {rail.map((key) => {
          const m = stage(key);
          const n = counts[key] ?? 0;
          return (
            <button key={key} type="button" className={cx('o-rail-seg', `ph-${m.phase}`, n === 0 && 'zero')}
              onClick={() => navigate(`/ops/board?stage=${key}`)} aria-label={`${m.title}: ${n}`}>
              <span className="n num">{isLoading ? '–' : n}</span>
              <span className="t">{m.title}</span>
            </button>
          );
        })}
      </nav>

      {data?.triage_count ? (
        <button type="button" className="o-tile ph-hold" style={{ marginTop: 14 }} onClick={() => navigate('/ops/triage')}>
          <div className="row">
            <Sparkles size={18} style={{ color: 'var(--brass)' }} aria-hidden />
            <strong>{data.triage_count} orders to check before they join the board</strong>
          </div>
          <div className="what" style={{ marginTop: 4 }}>Confirm each stage once and the team takes it from there.</div>
        </button>
      ) : null}

      <h2 className="o-h2">Waiting on you {data && <span className="count num">{data.my_tasks.length}</span>}</h2>
      {isLoading && <Skeleton />}
      {isError && (
        <Empty icon={<Inbox size={24} />} title="Couldn't load your queue"
          action={<button className="o-btn small" onClick={() => refetch()}>Try again</button>}>
          Check the connection; the board refreshes itself every 20 seconds.
        </Empty>
      )}
      {data && data.my_tasks.length === 0 && (
        <Empty icon={<Layers size={24} />} title="Nothing waiting on you"
          action={<button className="o-btn small" onClick={() => navigate('/ops/board')}>Open the board</button>}>
          New work for your role shows up here the moment it reaches your stage.
        </Empty>
      )}
      {data && data.my_tasks.length > 0 && (
        <div className="o-tiles grid">
          {data.my_tasks.map((it) => <OrderTile key={it.order_number} item={it} showStage />)}
        </div>
      )}
    </>
  );
}
