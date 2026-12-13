import { MercatorCoordinate } from 'maplibre-gl';
import { colors, unknown } from './riskColors.js';

export function createWeatherBands(cells) {
  const projected = cells.map(([west, south, east, north]) => [
    MercatorCoordinate.fromLngLat([west, north]),
    MercatorCoordinate.fromLngLat([east, south]),
  ]);
  const [firstTop, firstBottom] = projected[0];
  const cellWidth = firstBottom.x - firstTop.x;
  const cellHeight = firstBottom.y - firstTop.y;
  const bounds = projected.reduce((extent, [top, bottom]) => ({
    left: Math.min(extent.left, top.x), top: Math.min(extent.top, top.y),
    right: Math.max(extent.right, bottom.x), bottom: Math.max(extent.bottom, bottom.y),
  }), { left: Infinity, top: Infinity, right: -Infinity, bottom: -Infinity });

  // Allow room for the feathered edges outside the last sampled cell.
  const left = bounds.left - cellWidth;
  const top = bounds.top - cellHeight;
  const right = bounds.right + cellWidth;
  const bottom = bounds.bottom + cellHeight;
  const scale = Math.min(32 / cellWidth, 768 / Math.max(right - left, bottom - top));
  const width = Math.ceil((right - left) * scale);
  const height = Math.ceil((bottom - top) * scale);
  const x = (value) => Math.round((value - left) / (right - left) * width);
  const y = (value) => Math.round((value - top) / (bottom - top) * height);
  const rectangles = projected.map(([start, end]) =>
    [x(start.x), y(start.y), x(end.x) - x(start.x), y(end.y) - y(start.y)]);

  const buffer = document.createElement('canvas');
  const canvas = document.createElement('canvas');
  buffer.width = canvas.width = width;
  buffer.height = canvas.height = height;
  const base = buffer.getContext('2d');
  const output = canvas.getContext('2d');
  output.filter = `blur(${Math.max(1, Math.min(cellWidth, cellHeight) * scale * 0.24)}px)`;
  const coordinates = [[left, top], [right, top], [right, bottom], [left, bottom]]
    .map(([mx, my]) => new MercatorCoordinate(mx, my).toLngLat().toArray());

  function draw(risks) {
    base.clearRect(0, 0, width, height);
    rectangles.forEach((rect, index) => {
      base.fillStyle = colors[risks[index]] ?? unknown;
      base.fillRect(...rect);
    });
    output.clearRect(0, 0, width, height);
    // Feather the boundaries of a classified forecast, without adding up risk scores.
    output.drawImage(buffer, 0, 0);
  }

  return { canvas, coordinates, draw };
}
