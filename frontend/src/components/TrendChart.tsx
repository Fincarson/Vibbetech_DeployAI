import { useEffect, useId, useRef, useState } from "react";
import { ChevronLeft, ChevronRight } from "lucide-react";
import type { OverviewPoint, OverviewSeries } from "../lib/overview";

type Props = {
  points: OverviewPoint[];
  series: OverviewSeries;
  showComparison: boolean;
  monthly: boolean;
};

export default function TrendChart({
  points,
  series,
  showComparison,
  monthly,
}: Props) {
  const id = useId().replaceAll(":", "");
  const [hover, setHover] = useState<number | null>(null);
  const [pin, setPin] = useState<number | null>(null);
  const svgRef = useRef<SVGSVGElement>(null);
  const [{ width, height }, setSize] = useState({ width: 640, height: 200 });
  useEffect(() => {
    const svg = svgRef.current;
    if (!svg || typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(([entry]) => {
      const { width, height } = entry.contentRect;
      if (width > 0 && height > 0) setSize({ width, height });
    });
    observer.observe(svg);
    return () => observer.disconnect();
  }, []);

  const last = points.length - 1;
  const hasBasis = points.some((item) => item.detail);
  const selected = pin ?? hover ?? last;
  const point = points[selected];
  const dateFormat = new Intl.DateTimeFormat("en", {
    month: "short",
    ...(monthly ? {} : { day: "numeric" }),
    year: "numeric",
    timeZone: "UTC",
  });
  const shortDate = new Intl.DateTimeFormat("en", {
    month: "short",
    ...(monthly ? { year: "numeric" } : { day: "numeric" }),
    timeZone: "UTC",
  });
  const left = 10;
  const ratePer100 = series.id === "churn" || series.id === "review";
  const right = width - (ratePer100 ? 48 : 90);
  const top = 13;
  const bottom = height - 27;
  const dates = points.map((item) => Date.parse(item.date));
  const x = (index: number) =>
    last === 0
      ? (left + right) / 2
      : left +
        ((right - left) * (dates[index] - dates[0])) /
          (dates[last] - dates[0] || 1);
  const values = points.flatMap((item) =>
    showComparison && item.comparison !== undefined
      ? [item.value, item.comparison]
      : [item.value],
  );
  const low = Math.min(0, ...values);
  const high = Math.max(0, ...values);
  const target = (high - low || 1) / 4;
  const order = 10 ** Math.floor(Math.log10(target));
  const step =
    ([1, 2, 2.5, 5, 10].find((n) => n * order >= target) ?? 10) * order;
  const min = Math.floor(low / step) * step;
  const max = Math.ceil((high || (low === 0 ? 1 : 0)) / step) * step;
  const valueTicks = Array.from(
    { length: Math.round((max - min) / step) + 1 },
    (_, index) => min + index * step,
  );
  const y = (value: number) =>
    bottom - ((value - min) * (bottom - top)) / (max - min);
  const line = (key: "value" | "comparison") =>
    points
      .map(
        (item, index) =>
          `${index ? "L" : "M"} ${x(index)} ${y(item[key] ?? 0)}`,
      )
      .join(" ");
  const nearest = (clientX: number, element: SVGSVGElement) => {
    const box = element.getBoundingClientRect();
    const pointer = ((clientX - box.left) * width) / box.width;
    return dates.reduce(
      (closest, _, index) =>
        Math.abs(x(index) - pointer) < Math.abs(x(closest) - pointer)
          ? index
          : closest,
      0,
    );
  };
  const tickSteps =
    width < 400 ? 2 : last <= 5 && width >= 560 ? Math.max(last, 1) : 3;
  const dateTicks = new Set(
    Array.from({ length: tickSteps + 1 }, (_, index) =>
      Math.round((index * last) / tickSteps),
    ),
  );

  return (
    <div className="trend-chart interactive-trend">
      <div className="trend-inspector">
        <div aria-live="polite" aria-atomic="true">
          <div className="trend-point-value">
            <time dateTime={point.date}>
              {dateFormat.format(new Date(point.date))}
            </time>
            <strong className="sensitive">
              {series.format(point.value)}
              {ratePer100 ? " per 100" : ""}
            </strong>
            {showComparison && point.comparison !== undefined && (
              <small>
                Attributed{" "}
                <span className="sensitive">
                  {series.format(point.comparison)}
                </span>
              </small>
            )}
          </div>
          {point.detail && <p className="sensitive">{point.detail}</p>}
        </div>
        <div className="trend-step">
          <button
            type="button"
            className="icon-button"
            aria-label="Previous data point"
            disabled={selected === 0}
            onClick={() => setPin(selected - 1)}
          >
            <ChevronLeft size={16} />
          </button>
          <button
            type="button"
            className="icon-button"
            aria-label="Next data point"
            disabled={selected === last}
            onClick={() => setPin(selected + 1)}
          >
            <ChevronRight size={16} />
          </button>
        </div>
      </div>
      <svg
        ref={svgRef}
        viewBox={`0 0 ${width} ${height}`}
        role="img"
        tabIndex={0}
        aria-label={`${series.title}. ${series.unit}. Use left and right arrow keys to inspect data points.`}
        onPointerMove={(e) => {
          if (pin === null && e.pointerType === "mouse")
            setHover(nearest(e.clientX, e.currentTarget));
        }}
        onPointerLeave={() => setHover(null)}
        onClick={(e) => {
          const index = nearest(e.clientX, e.currentTarget);
          setPin(pin === index ? null : index);
        }}
        onKeyDown={(e) => {
          const targets: Record<string, number | null> = {
            ArrowLeft: Math.max(0, selected - 1),
            ArrowRight: Math.min(last, selected + 1),
            Home: 0,
            End: last,
            Escape: null,
          };
          if (Object.hasOwn(targets, e.key)) {
            e.preventDefault();
            setHover(null);
            setPin(targets[e.key]);
          }
        }}
      >
        <defs>
          <linearGradient id={`fill-${id}`} x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor="var(--accent)" stopOpacity=".16" />
            <stop offset="100%" stopColor="var(--accent)" stopOpacity="0" />
          </linearGradient>
        </defs>
        {valueTicks.map((value) => (
          <g key={value}>
            <line
              x1={left}
              x2={right}
              y1={y(value)}
              y2={y(value)}
              className="chart-grid"
            />
            <text x={right + 9} y={y(value) + 4} className="axis sensitive">
              {series.format(value, true)}
            </text>
          </g>
        ))}
        <path
          d={`${line("value")} L ${x(last)} ${y(0)} L ${x(0)} ${y(0)} Z`}
          fill={`url(#fill-${id})`}
        />
        {showComparison && (
          <path d={line("comparison")} className="attributed-line" />
        )}
        <path d={line("value")} className="incremental-line" />
        {points.map((item, index) => (
          <circle
            key={item.date}
            cx={x(index)}
            cy={y(item.value)}
            r="2.3"
            fill="var(--accent)"
          />
        ))}
        {[...dateTicks].map((index) => (
          <text
            key={index}
            x={x(index)}
            y={height - 5}
            textAnchor={
              last === 0
                ? "middle"
                : index === 0
                  ? "start"
                  : index === last
                    ? "end"
                    : "middle"
            }
            className="axis"
          >
            {shortDate.format(new Date(points[index].date))}
          </text>
        ))}
        <line
          x1={x(selected)}
          x2={x(selected)}
          y1={top}
          y2={bottom}
          className="crosshair"
        />
        {showComparison && point.comparison !== undefined && (
          <circle
            cx={x(selected)}
            cy={y(point.comparison)}
            r="4"
            fill="var(--purple)"
            stroke="var(--surface-panel)"
            strokeWidth="2"
          />
        )}
        <circle
          cx={x(selected)}
          cy={y(point.value)}
          r="5.5"
          fill="var(--accent)"
          stroke="var(--surface-panel)"
          strokeWidth="2"
        />
      </svg>
      <div className="chart-legend">
        <span>
          <i className="dot green" />
          {series.unit}
        </span>
        {showComparison && (
          <span>
            <i className="dot purple" />
            Attributed net NT$
          </span>
        )}
        <span className="trend-point-count">{points.length} data points</span>
      </div>
      <details className="chart-data">
        <summary>View chart data</summary>
        <div className="table-scroll">
          <table>
            <thead>
              <tr>
                <th scope="col">{monthly ? "Month" : "Date"}</th>
                <th scope="col">{series.unit}</th>
                {showComparison && <th scope="col">Attributed net NT$</th>}
                {hasBasis && <th scope="col">Basis</th>}
              </tr>
            </thead>
            <tbody>
              {points.map((item) => (
                <tr key={item.date}>
                  <th scope="row">{dateFormat.format(new Date(item.date))}</th>
                  <td className="sensitive">{series.format(item.value)}</td>
                  {showComparison && (
                    <td className="sensitive">
                      {item.comparison === undefined
                        ? "Unavailable"
                        : series.format(item.comparison)}
                    </td>
                  )}
                  {hasBasis && <td className="sensitive">{item.detail}</td>}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
    </div>
  );
}
