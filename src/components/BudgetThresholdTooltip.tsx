import React, { useEffect, useId, useRef, useState } from 'react';
import { AlertTriangle, CheckCircle2 } from 'lucide-react';
import { HighUtilizationCategory, formatINR } from '../utils/analytics';

interface BudgetThresholdTooltipProps {
  alerts: HighUtilizationCategory[];
  periodLabel: string;
}

export function BudgetThresholdTooltip({
  alerts,
  periodLabel,
}: BudgetThresholdTooltipProps) {
  const [hovered, setHovered] = useState(false);
  const [pinned, setPinned] = useState(false);
  const containerRef = useRef<HTMLDivElement>(null);
  const tooltipId = useId();

  const isOpen = hovered || pinned;
  const breachCount = alerts.filter((a) => a.alertLevel === 'breach').length;
  const warningCount = alerts.filter((a) => a.alertLevel === 'warning').length;

  useEffect(() => {
    if (!isOpen) return;
    const handlePointerDown = (event: MouseEvent) => {
      if (
        containerRef.current &&
        !containerRef.current.contains(event.target as Node)
      ) {
        setPinned(false);
        setHovered(false);
      }
    };
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        setPinned(false);
        setHovered(false);
      }
    };
    document.addEventListener('mousedown', handlePointerDown);
    document.addEventListener('keydown', handleKeyDown);
    return () => {
      document.removeEventListener('mousedown', handlePointerDown);
      document.removeEventListener('keydown', handleKeyDown);
    };
  }, [isOpen]);

  if (alerts.length === 0) {
    return (
      <div className="inline-flex items-center gap-1.5 text-xs text-emerald-400">
        <CheckCircle2 className="h-3.5 w-3.5 shrink-0" />
        <span>All categories below 80% limit</span>
      </div>
    );
  }

  const hasBreach = breachCount > 0;

  return (
    <div
      ref={containerRef}
      className="relative inline-block"
      onMouseEnter={() => setHovered(true)}
      onMouseLeave={() => setHovered(false)}
    >
      <button
        type="button"
        aria-expanded={isOpen}
        aria-controls={tooltipId}
        onClick={() => setPinned((prev) => !prev)}
        data-testid="threshold-alert-trigger"
        className={`inline-flex items-center gap-1.5 rounded-md px-2 py-1 text-xs font-medium transition-colors whitespace-nowrap focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-amber-400 ${
          hasBreach
            ? 'bg-red-950/60 text-red-300 border border-red-900/70 hover:bg-red-950/90'
            : 'bg-amber-950/60 text-amber-300 border border-amber-800/70 hover:bg-amber-950/90'
        }`}
      >
        <AlertTriangle
          className={`h-3.5 w-3.5 shrink-0 ${
            hasBreach ? 'text-red-400' : 'text-amber-400'
          }`}
        />
        <span className="font-mono tabular-nums">{alerts.length}</span>
        <span>
          {alerts.length === 1 ? 'category ≥80% limit' : 'categories ≥80% limit'}
        </span>
      </button>

      {isOpen && (
        <div
          id={tooltipId}
          role="region"
          aria-label="Categories exceeding 80 percent of monthly budget limit"
          data-testid="threshold-alert-tooltip"
          className="absolute right-0 top-full z-40 mt-2 w-80 sm:w-96 rounded-xl border border-slate-700 bg-[#0F172A] p-4 shadow-2xl"
        >
          <div className="flex items-baseline justify-between gap-2 pb-2.5 border-b border-slate-800">
            <div>
              <div className="text-xs font-semibold text-slate-100">
                High Budget Utilization Alerts (≥80%)
              </div>
              <div className="text-[11px] text-slate-400 mt-0.5">
                {periodLabel} · {breachCount} over limit, {warningCount} nearing limit
              </div>
            </div>
          </div>

          <ul className="mt-3 space-y-3 max-h-72 overflow-y-auto pr-1">
            {alerts.map((item) => {
              const isBreach = item.alertLevel === 'breach';
              const clampedWidth = Math.min(100, Math.max(0, item.utilizationPct));
              return (
                <li key={item.category} className="space-y-1.5">
                  <div className="flex items-center justify-between gap-2 text-xs">
                    <span className="font-medium text-slate-100 truncate">
                      {item.category}
                    </span>
                    <span
                      className={`font-mono tabular-nums font-semibold whitespace-nowrap ${
                        isBreach ? 'text-red-400' : 'text-amber-400'
                      }`}
                    >
                      {item.utilizationPct}% · {isBreach ? 'Over limit' : 'Near limit'}
                    </span>
                  </div>
                  <div className="h-1.5 w-full rounded-full bg-slate-800 overflow-hidden">
                    <div
                      className={`h-full rounded-full ${
                        isBreach ? 'bg-red-500' : 'bg-amber-400'
                      }`}
                      style={{ width: `${clampedWidth}%` }}
                    />
                  </div>
                  <div className="flex items-center justify-between text-[11px] font-mono tabular-nums text-slate-400">
                    <span>
                      {formatINR(item.netSpend)} / {formatINR(item.budget)}
                    </span>
                    <span className={isBreach ? 'text-red-300' : 'text-amber-300'}>
                      {isBreach
                        ? `+${formatINR(item.variance)} over`
                        : `${formatINR(item.remainingBudget)} left`}
                    </span>
                  </div>
                </li>
              );
            })}
          </ul>
        </div>
      )}
    </div>
  );
}
