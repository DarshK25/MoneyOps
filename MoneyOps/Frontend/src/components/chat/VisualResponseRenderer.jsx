import { useNavigate } from "react-router-dom";
import {
  BarChart,
  Bar,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ResponsiveContainer,
  PieChart,
  Pie,
  Cell,
  Legend,
} from "recharts";
import { ArrowUpRight, ExternalLink, ShieldCheck, Sparkles, TrendingUp } from "lucide-react";

const TONE_CLASSES = {
  emerald: "border-[#4CBB1740] bg-[#4CBB1712] text-[#4CBB17]",
  amber: "border-[#F59E0B40] bg-[#F59E0B12] text-[#F59E0B]",
  crimson: "border-[#CD1C1840] bg-[#CD1C1812] text-[#FCA5A5]",
  sky: "border-[#60A5FA40] bg-[#60A5FA12] text-[#60A5FA]",
};

const FACTOR_BAR_COLOR = {
  good: "#4CBB17",
  warning: "#F59E0B",
  risk: "#CD1C18",
};

function formatCompactInr(val) {
  const n = Number(val || 0);
  if (Math.abs(n) >= 100000) return `₹${(n / 100000).toFixed(1)}L`;
  if (Math.abs(n) >= 1000) return `₹${(n / 1000).toFixed(0)}k`;
  return `₹${n.toLocaleString("en-IN")}`;
}

function ChartTooltip({ active, payload, label }) {
  if (!active || !payload?.length) return null;
  return (
    <div className="rounded-xl border border-[#2A2A2A] bg-[#141414] px-3 py-2 text-xs shadow-xl">
      {label && <p className="mb-1 font-medium text-[#A0A0A0]">{label}</p>}
      {payload.map((entry, idx) => (
        <p key={idx} style={{ color: entry.color || "#4CBB17" }} className="font-medium">
          {entry.name}: ₹{Number(entry.value || 0).toLocaleString("en-IN")}
        </p>
      ))}
    </div>
  );
}

export function VisualResponseRenderer({ visuals }) {
  const navigate = useNavigate();
  if (!Array.isArray(visuals) || visuals.length === 0) return null;

  return (
    <div className="mt-4 space-y-4">
      {visuals.map((block, index) => {
        if (!block || !block.type) return null;

        if (block.type === "kpi_grid" && Array.isArray(block.items)) {
          return (
            <div key={index} className="rounded-2xl border border-[#242424] bg-[#101010] p-3 sm:p-4 overflow-hidden min-w-0">
              {block.title && (
                <p className="mb-3 flex items-center gap-2 text-xs font-semibold uppercase tracking-[0.16em] text-[#A0A0A0]">
                  <Sparkles className="h-3.5 w-3.5 text-[#4CBB17]" />
                  {block.title}
                </p>
              )}
              <div className="grid grid-cols-2 gap-2.5 lg:grid-cols-4">
                {block.items.map((item, idx) => {
                  const tone = TONE_CLASSES[item.tone] || TONE_CLASSES.emerald;
                  return (
                    <div key={idx} className={`rounded-xl border px-3 py-2.5 ${tone}`}>
                      <p className="text-[11px] font-medium uppercase tracking-wide opacity-80">{item.label}</p>
                      <p className="mt-1 text-lg font-bold text-white">{item.value}</p>
                      {item.sub && <p className="mt-0.5 text-[11px] opacity-85">{item.sub}</p>}
                    </div>
                  );
                })}
              </div>
            </div>
          );
        }

        if (block.type === "health_breakdown" && Array.isArray(block.factors)) {
          const score = Number(block.score || 0);
          const scoreColor = score >= 75 ? "#4CBB17" : score >= 50 ? "#F59E0B" : "#CD1C18";
          return (
            <div key={index} className="rounded-2xl border border-[#242424] bg-[#101010] p-3 sm:p-4 overflow-hidden min-w-0">
              <div className="mb-3 flex items-center justify-between gap-3">
                <div className="flex items-center gap-2">
                  <ShieldCheck className="h-4 w-4" style={{ color: scoreColor }} />
                  <p className="text-xs font-semibold uppercase tracking-[0.14em] text-[#D0D0D0]">
                    {block.title || "Business Health Score"}
                  </p>
                </div>
                <span
                  className="rounded-full px-2.5 py-0.5 text-xs font-semibold"
                  style={{ backgroundColor: `${scoreColor}20`, color: scoreColor }}
                >
                  {score}/100 · {block.grade}
                </span>
              </div>
              <div className="space-y-3">
                {block.factors.map((factor) => {
                  const barColor = FACTOR_BAR_COLOR[factor.status] || "#60A5FA";
                  return (
                    <div key={factor.key || factor.label}>
                      <div className="mb-1 flex items-center justify-between text-xs">
                        <span className="font-medium text-white">{factor.label}</span>
                        <span className="text-[#A0A0A0]">
                          {factor.score}/{factor.max} pts ({factor.pct}%)
                        </span>
                      </div>
                      <div className="h-2 w-full overflow-hidden rounded-full bg-[#1E1E1E]">
                        <div
                          className="h-full rounded-full transition-all duration-500"
                          style={{ width: `${Math.max(4, Math.min(100, factor.pct || 0))}%`, backgroundColor: barColor }}
                        />
                      </div>
                      {factor.detail && <p className="mt-1 text-[11px] text-[#8A8A8A]">{factor.detail}</p>}
                    </div>
                  );
                })}
              </div>
            </div>
          );
        }

        if (block.type === "bar_chart" && Array.isArray(block.data) && block.data.length > 0) {
          const series = Array.isArray(block.series) ? block.series : [];
          return (
            <div key={index} className="rounded-2xl border border-[#242424] bg-[#101010] p-3 sm:p-4 overflow-hidden min-w-0">
              {block.title && (
                <p className="mb-3 flex items-center gap-2 text-xs font-semibold uppercase tracking-[0.14em] text-[#D0D0D0]">
                  <TrendingUp className="h-3.5 w-3.5 text-[#60A5FA]" />
                  {block.title}
                </p>
              )}
              <div className="h-56 w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={block.data} margin={{ top: 6, right: 12, left: 0, bottom: 4 }}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#222222" />
                    <XAxis
                      dataKey={block.xKey || "name"}
                      tick={{ fill: "#888888", fontSize: 11 }}
                      tickFormatter={(v) => (String(v).length > 14 ? `${String(v).slice(0, 14)}…` : v)}
                    />
                    <YAxis tick={{ fill: "#888888", fontSize: 11 }} tickFormatter={formatCompactInr} />
                    <Tooltip content={<ChartTooltip />} />
                    <Legend wrapperStyle={{ fontSize: "11px" }} />
                    {series.map((s) => (
                      <Bar
                        key={s.key}
                        dataKey={s.key}
                        name={s.label || s.key}
                        fill={s.color || "#4CBB17"}
                        radius={[4, 4, 0, 0]}
                      />
                    ))}
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </div>
          );
        }

        if (block.type === "donut_chart" && Array.isArray(block.data) && block.data.length > 0) {
          const chartRows = block.data.filter((d) => Number(d.value || 0) > 0);
          if (!chartRows.length) return null;
          return (
            <div key={index} className="rounded-2xl border border-[#242424] bg-[#101010] p-3 sm:p-4 overflow-hidden min-w-0">
              {block.title && (
                <p className="mb-3 text-xs font-semibold uppercase tracking-[0.14em] text-[#D0D0D0]">
                  {block.title}
                </p>
              )}
              <div className="grid items-center gap-4 sm:grid-cols-[200px_1fr]">
                <div className="h-44 w-full">
                  <ResponsiveContainer width="100%" height="100%">
                    <PieChart>
                      <Pie
                        data={chartRows}
                        dataKey="value"
                        nameKey="name"
                        innerRadius={44}
                        outerRadius={70}
                        paddingAngle={3}
                      >
                        {chartRows.map((entry, idx) => (
                          <Cell key={idx} fill={entry.color || "#4CBB17"} />
                        ))}
                      </Pie>
                      <Tooltip content={<ChartTooltip />} />
                    </PieChart>
                  </ResponsiveContainer>
                </div>
                <div className="space-y-2">
                  {chartRows.map((entry, idx) => (
                    <div key={idx} className="flex items-center justify-between text-xs">
                      <span className="flex items-center gap-2 text-[#D4D4D4]">
                        <span className="h-2.5 w-2.5 rounded-full" style={{ backgroundColor: entry.color || "#4CBB17" }} />
                        {entry.name}
                      </span>
                      <span className="font-semibold text-white">₹{Number(entry.value || 0).toLocaleString("en-IN")}</span>
                    </div>
                  ))}
                </div>
              </div>
            </div>
          );
        }

        if (block.type === "lead_cards" && Array.isArray(block.items) && block.items.length > 0) {
          return (
            <div key={index} className="rounded-2xl border border-[#242424] bg-[#101010] p-3 sm:p-4 overflow-hidden min-w-0">
              {block.title && (
                <p className="mb-3 text-xs font-semibold uppercase tracking-[0.14em] text-[#4CBB17]">
                  {block.title}
                </p>
              )}
              <div className="grid gap-2.5 sm:grid-cols-2">
                {block.items.map((lead, idx) => (
                  <div key={idx} className="rounded-xl border border-[#2A2A2A] bg-[#151515] p-3 text-xs">
                    <div className="flex items-start justify-between gap-2">
                      <p className="font-semibold text-white">{lead.company_or_segment}</p>
                      <span className="rounded bg-[#4CBB1720] px-1.5 py-0.5 text-[10px] font-medium text-[#4CBB17]">
                        {lead.estimated_deal_inr || "B2B"}
                      </span>
                    </div>
                    {lead.outreach_angle && <p className="mt-1.5 text-[#B0B0B0]">{lead.outreach_angle}</p>}
                    {lead.source_url && (
                      <a
                        href={lead.source_url}
                        target="_blank"
                        rel="noreferrer"
                        className="mt-2 inline-flex items-center gap-1 text-[11px] text-[#60A5FA] hover:underline"
                      >
                        View signal <ExternalLink className="h-3 w-3" />
                      </a>
                    )}
                  </div>
                ))}
              </div>
            </div>
          );
        }

        if (block.type === "action_chips" && Array.isArray(block.items) && block.items.length > 0) {
          return (
            <div key={index} className="flex flex-wrap gap-2 pt-1">
              {block.items.map((chip, idx) => (
                <button
                  key={idx}
                  type="button"
                  onClick={() => chip.path && navigate(chip.path)}
                  className="inline-flex items-center gap-1.5 rounded-full border border-[#2A2A2A] bg-[#151515] px-3 py-1.5 text-xs font-medium text-[#D4D4D4] transition-colors hover:border-[#4CBB17] hover:text-white"
                >
                  {chip.label}
                  <ArrowUpRight className="h-3.5 w-3.5 text-[#4CBB17]" />
                </button>
              ))}
            </div>
          );
        }

        return null;
      })}
    </div>
  );
}
