import React, { useEffect, useRef, useState } from 'react';
import maplibregl from 'maplibre-gl';
import 'maplibre-gl/dist/maplibre-gl.css';

import { colors, unknown } from './riskColors.js';
import { createWeatherBands } from './weatherBands.js';

const empty = { type: 'FeatureCollection', features: [] };
const color = ['match', ['get', 'risk'], ...colors.flatMap((hex, index) => [index, hex]), unknown];

function features(items) {
  return { type: 'FeatureCollection', features: items };
}

function feature(type, coordinates, properties) {
  return { type: 'Feature', geometry: { type, coordinates }, properties };
}

function addLayers(map) {
  for (const id of ['routes', 'checkpoints']) {
    map.addSource(id, { type: 'geojson', data: empty });
  }
  map.addLayer({
    id: 'route-casing', source: 'routes', type: 'line',
    layout: { 'line-join': 'round', 'line-cap': 'round', 'line-sort-key': ['get', 'selected'] },
    paint: { 'line-color': '#fff', 'line-width': ['case', ['==', ['get', 'selected'], 1], 8, 5] },
  });
  map.addLayer({
    id: 'route-risk', source: 'routes', type: 'line',
    layout: { 'line-join': 'round', 'line-cap': 'round', 'line-sort-key': ['get', 'selected'] },
    paint: {
      'line-color': color,
      'line-width': ['case', ['==', ['get', 'selected'], 1], 5, 3],
      'line-opacity': ['case', ['==', ['get', 'selected'], 1], 1, 0.69],
    },
  });
  map.addLayer({
    id: 'checkpoints', source: 'checkpoints', type: 'circle',
    paint: { 'circle-color': color, 'circle-radius': 5, 'circle-stroke-width': 2, 'circle-stroke-color': '#fff' },
  });
}

const localStyle = {
  version: 8, sources: {},
  layers: [{ id: 'background', type: 'background', paint: { 'background-color': '#e5eceb' } }],
};

export default function RouteMap({ result, selected, hour, heatmap, onSelect, onCheckpoint }) {
  const container = useRef(null);
  const instance = useRef(null);
  const weatherBands = useRef(null);
  const handlers = useRef({ onSelect, onCheckpoint });
  handlers.current = { onSelect, onCheckpoint };
  const [ready, setReady] = useState(false);
  const [basemap, setBasemap] = useState('loading');

  useEffect(() => {
    const abort = new AbortController();
    let map;
    async function initialize() {
      let style = localStyle;
      if (import.meta.env.VITE_LIVE_BASEMAP !== '0') {
        try {
          const signal = AbortSignal.any([abort.signal, AbortSignal.timeout(6000)]);
          const response = await fetch('https://tiles.openfreemap.org/styles/liberty', { signal });
          if (!response.ok) throw new Error('Basemap unavailable');
          style = await response.json();
        } catch {
          if (abort.signal.aborted) return;
        }
      }
      if (abort.signal.aborted) return;
      try {
        map = new maplibregl.Map({ container: container.current, style,
          center: [-87.08, 40.87], zoom: 6.3, attributionControl: { compact: true } });
      } catch {
        setBasemap('unsupported');
        return;
      }
      instance.current = map;
      map.addControl(new maplibregl.NavigationControl({ showCompass: false }), 'top-right');
      map.once('style.load', () => {
        addLayers(map);
        setBasemap(style === localStyle ? 'offline' : 'ready');
        setReady(true);
        map.on('click', (event) => {
          const [found] = map.queryRenderedFeatures(event.point, { layers: ['checkpoints', 'route-risk'] });
          if (!found) return;
          if (found.layer.id === 'checkpoints') handlers.current.onCheckpoint(found.properties.index);
          else handlers.current.onSelect(found.properties.id);
        });
      });
    }
    initialize();
    return () => {
      abort.abort();
      map?.remove();
      instance.current = null;
      weatherBands.current = null;
    };
  }, []);

  useEffect(() => {
    if (!result || !ready) return;
    const bounds = new maplibregl.LngLatBounds();
    for (const route of result.routes) {
      for (const segment of route.segments) {
        for (const point of segment.points) bounds.extend(point);
      }
    }
    if (!bounds.isEmpty()) instance.current.fitBounds(bounds, { padding: 50, duration: 450, maxZoom: 10 });
  }, [ready, result]);

  useEffect(() => {
    if (!ready) return;
    const map = instance.current;
    const routes = result?.routes ?? [];
    const route = routes.find((item) => item.id === selected);
    map.getSource('routes').setData(features(routes.flatMap((item) =>
      item.segments.map((segment) => feature('LineString', segment.points,
        { id: item.id, risk: segment.risk ?? -1, selected: Number(item.id === selected) })))));
    map.getSource('checkpoints').setData(features((route?.checkpoints ?? []).map((checkpoint, index) =>
      feature('Point', checkpoint.point, { risk: checkpoint.risk ?? -1, index }))));
  }, [ready, result, selected]);

  useEffect(() => {
    if (!ready) return;
    const map = instance.current;
    const cells = result?.heatCells;
    if (weatherBands.current && weatherBands.current.cells !== cells) {
      map.removeLayer('weather');
      map.removeSource('weather');
      weatherBands.current = null;
    }
    if (!cells?.length) return;
    if (!heatmap) {
      if (weatherBands.current) map.setLayoutProperty('weather', 'visibility', 'none');
      return;
    }

    const risks = result.frames[hour].risks;
    if (!weatherBands.current) {
      const bands = createWeatherBands(cells);
      bands.draw(risks);
      map.addSource('weather', {
        type: 'canvas', canvas: bands.canvas, coordinates: bands.coordinates, animate: false,
      });
      map.addLayer({ id: 'weather', type: 'raster', source: 'weather',
        paint: { 'raster-opacity': 0.48, 'raster-fade-duration': 0 } }, 'route-casing');
      weatherBands.current = { cells, draw: bands.draw };
      return;
    }
    weatherBands.current.draw(risks);
    map.setLayoutProperty('weather', 'visibility', 'visible');
    const source = map.getSource('weather');
    source.play();
    // Upload the changed canvas on the next render, then stop requesting frames.
    const pause = () => source.pause();
    map.once('render', pause);
    return () => {
      map.off('render', pause);
      source.pause();
    };
  }, [ready, result, hour, heatmap]);

  return <div className="map-wrap">
    <div className="map" ref={container} aria-label="Truck routes and weather map" />
    {basemap !== 'ready' && <p className="map-status" role="status">
      {{ loading: 'Loading map…', offline: 'Basemap unavailable', unsupported: 'Map requires WebGL' }[basemap]}
    </p>}
  </div>;
}
