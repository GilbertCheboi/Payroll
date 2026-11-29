// Use the deployed API for both debug and release builds.
export const payrollApiUrl = 'https://payroll.agrieldo.com/api/';

// Set only to an explicitly approved private/contracted HTTPS map tile service.
// Templates use {z}/{x}/{y}; empty configuration never sends employee map views to a public tile provider.
export const attendanceMapTiles = { url: 'https://payroll.agrieldo.com/map-tiles/{z}/{x}/{y}.png', attribution: '© OpenStreetMap contributors (ODbL)' };
