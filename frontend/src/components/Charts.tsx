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
ChartJS.defaults.color = "#4a5868";
ChartJS.defaults.borderColor = "#e3e8ef";
ChartJS.defaults.font.family = '"IBM Plex Sans", ui-sans-serif, system-ui, sans-serif';
ChartJS.defaults.font.size = 13;

/** Chart colours, chosen for contrast on white and on a projector. */
export const C = {
  navy: "#0a66d1",
  blue: "#0a66d1",
  red: "#c62828",
  orange: "#c2410c",
  gold: "#8a5a00",
  green: "#137333",
  grey: "#8392a5",
};

const legend = { position: "bottom" as const, labels: { boxWidth: 12, boxHeight: 12, padding: 16, font: { size: 13 } } };
const tooltip = { backgroundColor: "#101921", borderColor: "#101921", borderWidth: 1, titleFont: { size: 13 }, bodyFont: { size: 13 }, padding: 10 };

const base: ChartOptions<"line"> = {
  responsive: true,
  maintainAspectRatio: false,
  interaction: { mode: "index", intersect: false },
  plugins: { legend, tooltip },
  scales: { y: { min: 0, max: 100, ticks: { stepSize: 25 } }, x: { grid: { display: false } } },
};

export type Series = { label: string; data: number[]; color: string; fill?: boolean; dashed?: boolean };

export function LineChart({
  labels,
  series,
  height = 260,
  yMax = 100,
  yTitle,
  xTitle,
}: {
  labels: string[];
  series: Series[];
  height?: number;
  yMax?: number;
  yTitle?: string;
  xTitle?: string;
}) {
  return (
    <div style={{ height }}>
      <Line
        options={{
          ...base,
          scales: {
            x: { grid: { display: false }, title: xTitle ? { display: true, text: xTitle } : undefined },
            y: { min: 0, max: yMax, title: yTitle ? { display: true, text: yTitle } : undefined, ticks: { precision: 0 } },
          },
        }}
        data={{
          labels,
          datasets: series.map((s) => ({
            label: s.label,
            data: s.data,
            borderColor: s.color,
            backgroundColor: s.fill ? `${s.color}26` : s.color,
            fill: s.fill ?? false,
            tension: 0.3,
            pointRadius: labels.length <= 12 ? 4 : 0,
            pointHoverRadius: 5,
            borderWidth: 2.5,
            borderDash: s.dashed ? [6, 4] : undefined,
          })),
        }}
      />
    </div>
  );
}

export function BarChart({
  labels,
  data,
  colors,
  height = 240,
  horizontal = false,
}: {
  labels: string[];
  data: number[];
  colors: string[] | string;
  height?: number;
  horizontal?: boolean;
}) {
  return (
    <div style={{ height }}>
      <Bar
        options={{
          responsive: true,
          maintainAspectRatio: false,
          indexAxis: horizontal ? "y" : "x",
          plugins: { legend: { display: false }, tooltip },
          scales: {
            x: { grid: { display: !horizontal }, beginAtZero: true, ticks: { precision: 0 } },
            y: { grid: { display: !horizontal }, beginAtZero: true, ticks: { precision: 0 } },
          },
        }}
        data={{ labels, datasets: [{ data, backgroundColor: colors, borderRadius: 4, maxBarThickness: 40 }] }}
      />
    </div>
  );
}

/** Stacked bars, e.g. attacks stopped vs attacks that got through, per round. */
export function StackedBarChart({
  labels,
  series,
  height = 260,
  yTitle,
}: {
  labels: string[];
  series: { label: string; data: number[]; color: string }[];
  height?: number;
  yTitle?: string;
}) {
  return (
    <div style={{ height }}>
      <Bar
        options={{
          responsive: true,
          maintainAspectRatio: false,
          interaction: { mode: "index", intersect: false },
          plugins: { legend, tooltip },
          scales: {
            x: { stacked: true, grid: { display: false } },
            y: { stacked: true, beginAtZero: true, ticks: { precision: 0 }, title: yTitle ? { display: true, text: yTitle } : undefined },
          },
        }}
        data={{
          labels,
          datasets: series.map((s) => ({ label: s.label, data: s.data, backgroundColor: s.color, borderRadius: 3, maxBarThickness: 56 })),
        }}
      />
    </div>
  );
}
