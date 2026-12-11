import {
  BarElement,
  CategoryScale,
  Chart as ChartJS,
  Filler,
  Legend,
  LinearScale,
  LineElement,
  PointElement,
  Tooltip,
  type ChartOptions,
} from "chart.js";
import { Bar, Line } from "react-chartjs-2";

ChartJS.register(CategoryScale, LinearScale, PointElement, LineElement, BarElement, Filler, Tooltip, Legend);
ChartJS.defaults.color = "#8b98b4";
ChartJS.defaults.borderColor = "rgba(148,163,196,0.12)";
ChartJS.defaults.font.family = "ui-sans-serif, system-ui, sans-serif";

const base: ChartOptions<"line"> = {
  responsive: true,
  maintainAspectRatio: false,
  interaction: { mode: "index", intersect: false },
  plugins: { legend: { position: "bottom", labels: { boxWidth: 10, boxHeight: 10 } } },
  scales: { y: { min: 0, max: 100, ticks: { stepSize: 25 } }, x: { grid: { display: false } } },
};

export type Series = { label: string; data: number[]; color: string; fill?: boolean; dashed?: boolean };

export function LineChart({ labels, series, height = 240, yMax = 100 }: { labels: string[]; series: Series[]; height?: number; yMax?: number }) {
  return (
    <div style={{ height }}>
      <Line
        options={{ ...base, scales: { ...base.scales, y: { min: 0, max: yMax } } }}
        data={{
          labels,
          datasets: series.map((s) => ({
            label: s.label,
            data: s.data,
            borderColor: s.color,
            backgroundColor: s.fill ? `${s.color}22` : s.color,
            fill: s.fill ?? false,
            tension: 0.3,
            pointRadius: 0,
            pointHoverRadius: 4,
            borderWidth: 2,
            borderDash: s.dashed ? [5, 4] : undefined,
          })),
        }}
      />
    </div>
  );
}

export function BarChart({ labels, data, colors, height = 220, horizontal = false }: { labels: string[]; data: number[]; colors: string[] | string; height?: number; horizontal?: boolean }) {
  return (
    <div style={{ height }}>
      <Bar
        options={{
          responsive: true,
          maintainAspectRatio: false,
          indexAxis: horizontal ? "y" : "x",
          plugins: { legend: { display: false } },
          scales: {
            x: { grid: { display: !horizontal }, beginAtZero: true, ticks: { precision: 0 } },
            y: { grid: { display: !horizontal }, beginAtZero: true, ticks: { precision: 0 } },
          },
        }}
        data={{ labels, datasets: [{ data, backgroundColor: colors, borderRadius: 6, maxBarThickness: 36 }] }}
      />
    </div>
  );
}
