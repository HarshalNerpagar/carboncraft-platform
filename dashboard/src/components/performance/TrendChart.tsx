import {
  ResponsiveContainer,
  BarChart,
  Bar,
  XAxis,
  YAxis,
  Tooltip,
  CartesianGrid,
} from 'recharts';
import type { AgentTrendPoint } from '../../services/api';

interface Props {
  data: AgentTrendPoint[];
  metric: keyof Omit<AgentTrendPoint, 'date'>;
  color?: string;
  /** Format a value for the tooltip (e.g. rupee). */
  valueFormatter?: (v: number) => string;
  height?: number;
}

/** Short day label like "29 Jun" from a YYYY-MM-DD string. */
function dayLabel(iso: string): string {
  const d = new Date(iso + 'T00:00:00');
  return d.toLocaleDateString('en-IN', { day: 'numeric', month: 'short' });
}

/** Reusable daily-trend bar chart (replaces the old hand-rolled bar divs). */
export default function TrendChart({ data, metric, color = '#6366f1', valueFormatter, height = 220 }: Props) {
  const chartData = data.map((d) => ({ ...d, label: dayLabel(d.date) }));

  return (
    <ResponsiveContainer width="100%" height={height}>
      <BarChart data={chartData} margin={{ top: 8, right: 8, left: -16, bottom: 0 }}>
        <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="#f1f5f9" />
        <XAxis dataKey="label" tick={{ fontSize: 11, fill: '#94a3b8' }} interval="preserveStartEnd" tickLine={false} axisLine={false} />
        <YAxis tick={{ fontSize: 11, fill: '#94a3b8' }} tickLine={false} axisLine={false} width={48} />
        <Tooltip
          cursor={{ fill: 'rgba(99,102,241,0.06)' }}
          contentStyle={{ borderRadius: 8, border: '1px solid #e2e8f0', fontSize: 12 }}
          formatter={(v: number) => [valueFormatter ? valueFormatter(v) : v, '']}
        />
        <Bar dataKey={metric as string} fill={color} radius={[4, 4, 0, 0]} maxBarSize={28} />
      </BarChart>
    </ResponsiveContainer>
  );
}
