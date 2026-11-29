import React, { useMemo, useRef, useState } from 'react';
import { Image, Linking, PanResponder, Text, View } from 'react-native';
import PayrollButton from './ui/PayrollButton';
import { attendanceMapTiles } from './config';
import { evidencePoints, fitEvidence, mapPoint, unmapPoint } from './workforce.mjs';
import { colors } from './theme';

export default function AttendanceMap({ shift, styles }) {
  const points = useMemo(() => evidencePoints(shift), [shift]);
  const [width, setWidth] = useState(300);
  const [viewport, setViewport] = useState(null);
  const [failed, setFailed] = useState(false);
  const fitted = fitEvidence(points, width, 240);
  const view = viewport || fitted;
  const state = useRef(); state.current = { view, width };
  const panStart = useRef(null);
  const responder = useMemo(() => PanResponder.create({
    onStartShouldSetPanResponder: () => false,
    onMoveShouldSetPanResponder: (_, gesture) => Math.abs(gesture.dx) + Math.abs(gesture.dy) > 8,
    onPanResponderGrant: () => { const current = state.current.view; panStart.current = current ? { ...mapPoint(current, current.zoom), zoom: current.zoom } : null; },
    onPanResponderMove: (_, gesture) => { const start = panStart.current; if (start) setViewport({ ...unmapPoint({ x: start.x - gesture.dx, y: start.y - gesture.dy }, start.zoom), zoom: start.zoom }); },
  }), []);
  if (!points.length) return <Text style={styles.empty}>No GPS evidence was recorded for this shift.</Text>;
  const center = mapPoint(view, view.zoom), size = 2 ** view.zoom;
  const tiles = [];
  const configured = typeof attendanceMapTiles?.url === 'string' && /^https:\/\//.test(attendanceMapTiles.url) && ['{z}', '{x}', '{y}'].every(part => attendanceMapTiles.url.includes(part));
  if (configured) {
    for (let x = Math.floor((center.x - width / 2) / 256); x <= Math.floor((center.x + width / 2) / 256); x++) {
      for (let y = Math.floor((center.y - 120) / 256); y <= Math.floor((center.y + 120) / 256); y++) {
        if (y < 0 || y >= size) continue;
        const wrappedX = (x % size + size) % size;
        const uri = attendanceMapTiles.url.replace('{z}', view.zoom).replace('{x}', wrappedX).replace('{y}', y);
        tiles.push(<Image key={`${view.zoom}:${x}:${y}`} source={{ uri, headers: { 'User-Agent': 'AgrieldoPayroll/1.0 (+https://payroll.agrieldo.com)' } }} onError={() => setFailed(true)}
          style={{ position: 'absolute', width: 256, height: 256, left: x * 256 - center.x + width / 2, top: y * 256 - center.y + 120 }} />);
      }
    }
  }
  return <View style={{ gap: 8 }}>
    <View onLayout={event => setWidth(event.nativeEvent.layout.width)} {...responder.panHandlers}
      accessibilityLabel="Attendance GPS evidence map. Drag to pan or use zoom buttons."
      style={{ height: 240, overflow: 'hidden', backgroundColor: '#edf0ed', borderRadius: 12, borderWidth: 1, borderColor: colors.border }}>
      {tiles}
      {(!configured || failed) && <Text style={[styles.detail, { padding: 12 }]}>Map tiles {failed ? 'could not load' : 'are not configured'}. Markers show the recorded GPS evidence; use Open location for a mapping app.</Text>}
      {points.map(point => {
        const pixel = mapPoint(point, view.zoom);
        const left = pixel.x - center.x + width / 2, top = pixel.y - center.y + 120;
        const metresPerPixel = 156543.03392 * Math.cos(point.latitude * Math.PI / 180) / 2 ** view.zoom;
        const radius = Math.min(1200, Math.max(2, Number(point.accuracy || 0) / metresPerPixel));
        const color = point.action === 'in' ? '#1C856B' : '#B45309';
        return <React.Fragment key={point.action}>
          <View pointerEvents="none" style={{ position: 'absolute', left: left - radius, top: top - radius, width: radius * 2, height: radius * 2, borderRadius: radius, borderColor: color, borderWidth: 1, backgroundColor: color + '22' }} />
          <View pointerEvents="none" style={{ position: 'absolute', left: left - 13, top: top - 13, width: 26, height: 26, borderRadius: 13, backgroundColor: color, justifyContent: 'center', alignItems: 'center', borderColor: '#fff', borderWidth: 2 }}>
            <Text style={{ color: '#fff', fontWeight: '700', fontSize: 11 }}>{point.action.toUpperCase()}</Text>
          </View>
        </React.Fragment>;
      })}
    </View>
    <View style={styles.choices}>
      <PayrollButton variant="secondary" title="Zoom in" disabled={view.zoom >= 18} onPress={() => setViewport({ ...view, zoom: Math.min(18, view.zoom + 1) })} />
      <PayrollButton variant="secondary" title="Zoom out" disabled={view.zoom <= 2} onPress={() => setViewport({ ...view, zoom: Math.max(2, view.zoom - 1) })} />
      <PayrollButton variant="secondary" title="Show both locations" onPress={() => setViewport(null)} />
    </View>
    {configured && <Text style={styles.detail}>{attendanceMapTiles.attribution || 'Map provider attribution unavailable'}</Text>}
    {points.map(point => <View key={point.action} style={styles.record}>
      <Text style={styles.label}>{point.action === 'in' ? 'Check-in' : 'Check-out'} GPS · ±{point.accuracy} m</Text>
      <Text selectable style={styles.detail}>{point.latitude.toFixed(6)}, {point.longitude.toFixed(6)}</Text>
      <PayrollButton variant="secondary" title={`Open ${point.action === 'in' ? 'check-in' : 'check-out'} location`}
        onPress={() => Linking.openURL(`https://www.google.com/maps/search/?api=1&query=${point.latitude},${point.longitude}`)} />
    </View>)}
  </View>;
}
