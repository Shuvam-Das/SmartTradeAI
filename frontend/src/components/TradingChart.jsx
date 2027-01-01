import React, { useEffect, useRef, useState } from 'react';
import { createChart, ColorType, CrosshairMode } from 'lightweight-charts';
import { getHistorical } from '../services/api';

const CHART_COLORS = {
  bg: '#0f172a',
  grid: '#1e2d3d',
  border: '#1e293b',
  text: '#94a3b8',
  up: '#22c55e',
  down: '#ef4444',
};

export default function TradingChart({ symbol = 'INFY', exchange = 'NSE', interval = 'day', height = 400 }) {
  const chartRef = useRef(null);
  const chartInstance = useRef(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  useEffect(() => {
    if (!chartRef.current) return;

    const chart = createChart(chartRef.current, {
      width: chartRef.current.clientWidth,
      height,
      layout: { background: { type: ColorType.Solid, color: CHART_COLORS.bg }, textColor: CHART_COLORS.text },
      grid: { vertLines: { color: CHART_COLORS.grid }, horzLines: { color: CHART_COLORS.grid } },
      crosshair: { mode: CrosshairMode.Normal },
      rightPriceScale: { borderColor: CHART_COLORS.border },
      timeScale: { borderColor: CHART_COLORS.border, timeVisible: true, secondsVisible: false },
    });

    const candleSeries = chart.addCandlestickSeries({
      upColor: CHART_COLORS.up,
      downColor: CHART_COLORS.down,
      borderVisible: false,
      wickUpColor: CHART_COLORS.up,
      wickDownColor: CHART_COLORS.down,
    });

    const volumeSeries = chart.addHistogramSeries({
      color: '#1e40af',
      priceFormat: { type: 'volume' },
      priceScaleId: 'vol',
      scaleMargins: { top: 0.8, bottom: 0 },
    });

    chartInstance.current = { chart, candleSeries, volumeSeries };

    // Load data
    const fromDate = new Date();
    fromDate.setMonth(fromDate.getMonth() - 3);
    const from = fromDate.toISOString().split('T')[0];
    const to = new Date().toISOString().split('T')[0];

    setLoading(true);
    getHistorical(exchange, symbol, from, to, interval)
      .then(res => {
        const rawData = res.data?.data || [];
        const candles = rawData.map(d => ({
          time: Math.floor(new Date(d.date || d[0]).getTime() / 1000),
          open: d.open || d[1],
          high: d.high || d[2],
          low: d.low || d[3],
          close: d.close || d[4],
        })).sort((a, b) => a.time - b.time);

        const vol = rawData.map(d => ({
          time: Math.floor(new Date(d.date || d[0]).getTime() / 1000),
          value: d.volume || d[5] || 0,
          color: (d.close || d[4]) >= (d.open || d[1]) ? '#22c55e44' : '#ef444444',
        })).sort((a, b) => a.time - b.time);

        candleSeries.setData(candles);
        volumeSeries.setData(vol);
        chart.timeScale().fitContent();
        setLoading(false);
      })
      .catch(e => { setError('Chart data unavailable'); setLoading(false); });

    const handleResize = () => {
      if (chartRef.current) chart.applyOptions({ width: chartRef.current.clientWidth });
    };
    window.addEventListener('resize', handleResize);
    return () => {
      window.removeEventListener('resize', handleResize);
      chart.remove();
    };
  }, [symbol, exchange, interval, height]);

  return (
    <div className="relative">
      {loading && (
        <div className="absolute inset-0 flex items-center justify-center bg-slate-900/80 z-10 rounded-lg">
          <div className="animate-spin h-8 w-8 border-2 border-blue-500 border-t-transparent rounded-full" />
        </div>
      )}
      {error && <div className="text-red-400 text-sm p-2">{error}</div>}
      <div ref={chartRef} className="w-full rounded-lg overflow-hidden" style={{ height: `${height}px` }} />
    </div>
  );
}
