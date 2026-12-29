import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { axisProps, gridProps, legendProps, tooltipProps } from './chartTheme';

export default function QuestionsChart({ data }) {
  const hasActivity = data.some((d) => d.questions > 0 || d.evidenced > 0 || (d.documents ?? 0) > 0);
  if (!hasActivity) {
    return (
      <p className="h-full flex items-center justify-center text-center text-sm text-inkMuted">
        No activity in the last seven days.
      </p>
    );
  }
  return (
    <ResponsiveContainer width="100%" height="100%">
      <BarChart data={data} margin={{ top: 8, right: 4, left: -22, bottom: 0 }} barGap={2} barCategoryGap="24%">
        <CartesianGrid {...gridProps} />
        <XAxis dataKey="day" {...axisProps} />
        <YAxis {...axisProps} axisLine={false} allowDecimals={false} />
        <Tooltip {...tooltipProps} labelFormatter={(day, rows) => `${day}, ${rows?.[0]?.payload?.date ?? ''}`} />
        <Legend {...legendProps} />
        <Bar dataKey="questions" name="Questions" fill="var(--chart-3)" radius={[4, 4, 0, 0]} maxBarSize={18} isAnimationActive={false} />
        <Bar dataKey="evidenced" name="Answers with evidence" fill="var(--chart-1)" radius={[4, 4, 0, 0]} maxBarSize={18} isAnimationActive={false} />
        <Bar dataKey="documents" name="Documents uploaded" fill="var(--chart-4)" radius={[4, 4, 0, 0]} maxBarSize={18} isAnimationActive={false} />
      </BarChart>
    </ResponsiveContainer>
  );
}
