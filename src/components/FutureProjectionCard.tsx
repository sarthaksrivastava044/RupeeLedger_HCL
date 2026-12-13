import React from 'react';
import {
  Bar,
  CartesianGrid,
  Cell,
  ComposedChart,
  Line,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import {
  AlertTriangle,
  CheckCircle2,
  TrendingDown,
  TrendingUp,
  Minus,
} from 'lucide-react';
import { FutureProjectionResult, formatINR } from '../utils/analytics';

interface FutureProjectionCardProps {
  projection: FutureProjectionResult;
  selectedCategory: string;
}

function ProjectionTooltip({
  active,
  payload,
  label,
}: {
  active?: boolean;
  payload?: Array<{
    name?: string;
    value?: number | null;
    color?: string;
    dataKey?: string;
  }>;
  label?: string;
}) {
  if (!active || !payload || payload.length === 0) return null;
  const visibleEntries = payload.filter(
    (entry) => entry.value !== null && entry.value !== undefined
  );
  if (visibleEntries.length === 0) return null;

  return (
    <div className="rounded-lg border border-slate-700 bg-slate-900 px-3 py-2.5 shadow-xl text-xs">
      <div className="font-semibold text-slate-100 mb-1.5">{label}</div>
      <div className="space-y-1">
        {visibleEntries.map((entry, idx) => (
          <div key={idx} className="flex items-center justify-between gap-4">
            <span className="text-slate-400">{entry.name}</span>
            <span
              className="font-mono tabular-nums font-semibold"
              style={{ color: entry.color || '#F1F5F9' }}
            >
              {formatINR(Number(entry.value ?? 0))}
            </span>
          </div>
        ))}
      </div>
    </div>
  );
}

export function FutureProjectionCard({
  projection,
  selectedCategory,
}: FutureProjectionCardProps) {
  const scopeLabel =
    selectedCategory === 'ALL' ? 'All Categories' : selectedCategory;

  const projectedBarColor =
    projection.status === 'over_budget'
      ? '#EF4444'
      : projection.status === 'near_limit'
      ? '#F59E0B'
      : '#10B981';

  const statusMeta =
    projection.status === 'over_budget'
      ? {
          label: 'Projected Over Budget',
          textClass: 'text-red-400',
          Icon: AlertTriangle,
        }
      : projection.status === 'near_limit'
      ? {
          label: 'Projected Near Limit (≥80%)',
          textClass: 'text-amber-400',
          Icon: AlertTriangle,
        }
      : {
          label: 'Projected Within Budget',
          textClass: 'text-emerald-400',
          Icon: CheckCircle2,
        };

  const StatusIcon = statusMeta.Icon;

  const TrendIcon =
    projection.trendDirection === 'rising'
      ? TrendingUp
      : projection.trendDirection === 'falling'
      ? TrendingDown
      : Minus;

  const slopeColorClass =
    projection.trendDirection === 'rising'
      ? 'text-red-400'
      : projection.trendDirection === 'falling'
      ? 'text-emerald-400'
      : 'text-slate-300';

  const varianceLabel =
    projection.projectedVariance > 0
      ? `${formatINR(projection.projectedVariance, true)} above ceiling`
      : `${formatINR(Math.abs(projection.projectedVariance))} under ceiling`;

  return (
    <section
      aria-label="Future Projection Linear Regression"
      data-testid="future-projection-card"
      className="rounded-xl border border-slate-800 bg-[#111827] p-5"
    >
      {/* Header Row */}
      <div className="flex flex-wrap items-start justify-between gap-3 pb-4 border-b border-slate-800">
        <div>
          <h2 className="text-sm font-semibold text-slate-100">
            Future Projection · End-of-Month Forecast
          </h2>
          <p className="text-xs text-slate-400 mt-0.5">
            OLS linear regression over {projection.dataPointsUsed} monthly cycles blended with{' '}
            {projection.targetMonthLabel} activity pace · {scopeLabel}
          </p>
        </div>

        <div
          data-testid="projection-status"
          className={`inline-flex items-center gap-1.5 text-xs font-medium whitespace-nowrap ${statusMeta.textClass}`}
        >
          <StatusIcon className="h-3.5 w-3.5 shrink-0" />
          <span>{statusMeta.label}</span>
        </div>
      </div>

      {/* Content Grid: Left Regression KPIs, Right Trend + Forecast Chart */}
      <div className="mt-5 grid grid-cols-1 lg:grid-cols-12 gap-6 items-center">
        {/* Left: Primary Projection & OLS Regression Telemetry */}
        <div className="lg:col-span-5 space-y-4">
          <div>
            <div className="text-xs font-medium text-slate-400">
              Projected End-of-Month Spend ({projection.targetMonthLabel})
            </div>
            <div className="mt-1.5 flex items-baseline gap-3 flex-wrap">
              <div
                data-testid="projected-eom-spend"
                className="text-3xl font-bold font-mono tabular-nums text-slate-100"
              >
                {formatINR(projection.projectedSpend)}
              </div>
              <span
                className={`text-xs font-mono tabular-nums font-medium ${
                  projection.projectedVariance > 0
                    ? 'text-red-400'
                    : projection.status === 'near_limit'
                    ? 'text-amber-400'
                    : 'text-emerald-400'
                }`}
              >
                {projection.projectedUtilizationPct}% of{' '}
                {formatINR(projection.monthlyBudgetTarget)} limit
              </span>
            </div>
            <div className="mt-1 text-xs text-slate-400 font-mono tabular-nums">
              {varianceLabel}
            </div>
          </div>

          {/* Flat 2x2 Analytical Breakdown (hairline dividers, no nested cards) */}
          <dl className="grid grid-cols-2 gap-x-6 gap-y-3 border-t border-slate-800 pt-4 text-xs">
            <div>
              <dt className="text-slate-400">Linear Slope (OLS)</dt>
              <dd
                data-testid="projection-slope"
                className={`mt-1 inline-flex items-center gap-1 font-mono tabular-nums font-semibold ${slopeColorClass}`}
              >
                <TrendIcon className="h-3.5 w-3.5 shrink-0" />
                <span>{formatINR(projection.slopePerMonth, true)}/mo</span>
              </dd>
            </div>

            <div>
              <dt className="text-slate-400">Regression Fit (R²)</dt>
              <dd
                data-testid="projection-r2"
                className="mt-1 font-mono tabular-nums font-semibold text-slate-100"
              >
                {projection.rSquared.toFixed(2)}{' '}
                <span className="font-sans font-normal text-slate-400">
                  ({projection.rSquared >= 0.7 ? 'strong' : projection.rSquared >= 0.35 ? 'moderate' : 'variable'})
                </span>
              </dd>
            </div>

            <div>
              <dt className="text-slate-400">OLS Trend Estimate</dt>
              <dd className="mt-1 font-mono tabular-nums font-semibold text-sky-400">
                {formatINR(projection.regressionEstimate)}
              </dd>
            </div>

            <div>
              <dt className="text-slate-400">
                Current Pace (Day {projection.daysElapsed}/{projection.daysInMonth})
              </dt>
              <dd className="mt-1 font-mono tabular-nums font-semibold text-slate-200">
                {formatINR(projection.paceEstimate)}
              </dd>
            </div>
          </dl>
        </div>

        {/* Right: Composed Bar + OLS Regression Line Chart */}
        <div className="lg:col-span-7">
          <div className="flex flex-wrap items-center justify-between gap-2 mb-2 text-xs text-slate-400">
            <span>Recent Net Spend vs. OLS Trend Line &amp; EOM Estimate</span>
            <div className="flex items-center gap-4">
              <span className="inline-flex items-center gap-1.5">
                <span className="h-2 w-2 rounded-xs bg-slate-500" />
                Actual
              </span>
              <span className="inline-flex items-center gap-1.5">
                <span className="h-0.5 w-3 bg-sky-400" />
                OLS Fit
              </span>
              <span className="inline-flex items-center gap-1.5">
                <span
                  className="h-2 w-2 rounded-xs"
                  style={{ backgroundColor: projectedBarColor }}
                />
                Projected
              </span>
            </div>
          </div>

          <div className="h-[196px] w-full min-w-0">
            <ResponsiveContainer width="100%" height="100%" minWidth={0} minHeight={190}>
              <ComposedChart
                data={projection.series}
                margin={{ top: 8, right: 12, left: 4, bottom: 0 }}
              >
                <CartesianGrid
                  stroke="#1E293B"
                  strokeDasharray="3 3"
                  vertical={false}
                />
                <XAxis
                  dataKey="label"
                  stroke="#64748B"
                  tick={{ fill: '#94A3B8', fontSize: 11 }}
                  tickLine={false}
                  axisLine={{ stroke: '#1E293B' }}
                />
                <YAxis
                  stroke="#64748B"
                  tick={{ fill: '#94A3B8', fontSize: 11 }}
                  tickLine={false}
                  axisLine={false}
                  width={56}
                  tickFormatter={(v: number) =>
                    v >= 1000 ? `₹${Math.round(v / 1000)}k` : `₹${v}`
                  }
                />
                <Tooltip content={<ProjectionTooltip />} />
                {projection.monthlyBudgetTarget > 0 && (
                  <ReferenceLine
                    y={projection.monthlyBudgetTarget}
                    stroke="#EF4444"
                    strokeDasharray="4 4"
                    strokeWidth={1.25}
                  />
                )}
                <Bar
                  dataKey="actualNet"
                  name="Actual Net Spend"
                  fill="#475569"
                  radius={[4, 4, 0, 0]}
                  maxBarSize={32}
                />
                <Bar
                  dataKey="projectedEndOfMonth"
                  name="Projected EOM Spend"
                  radius={[4, 4, 0, 0]}
                  maxBarSize={32}
                >
                  {projection.series.map((entry, idx) => (
                    <Cell
                      key={`proj-cell-${idx}`}
                      fill={
                        entry.projectedEndOfMonth !== null
                          ? projectedBarColor
                          : 'transparent'
                      }
                    />
                  ))}
                </Bar>
                <Line
                  type="monotone"
                  dataKey="trendLine"
                  name="OLS Linear Trend"
                  stroke="#38BDF8"
                  strokeWidth={2}
                  strokeDasharray="5 3"
                  dot={{ r: 3, fill: '#38BDF8', strokeWidth: 0 }}
                  activeDot={{ r: 5, fill: '#38BDF8' }}
                />
              </ComposedChart>
            </ResponsiveContainer>
          </div>
        </div>
      </div>
    </section>
  );
}
