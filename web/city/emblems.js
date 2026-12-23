// One symbol per kind of building, shown inside its marker.
// Drawn on a 24 x 24 field and filled with the even-odd rule.
export const EMBLEMS = {
  P: 'M2.500 21.500V11h5.500v10.500zM9.300 21.500V2.500h5.400v19zM16 21.500V7.500h5.500v14z',
  H: 'M12 2.500a4.700 4.700 0 1 1 0 9.400 4.700 4.700 0 0 1 0-9.400zM3 21.500c0-5.200 4-8 9-8s9 2.800 9 8z',
  L: 'M1.500 4.500 11 8v13.500L1.500 18zM22.500 4.500 13 8v13.500l9.500-3.500z',
  O: 'M4.500 2.500H7v19H4.500zM8.500 3.500h12.500l-3.200 4.700 3.200 4.700H8.500z',
  A: 'M12 1.800a7.700 7.700 0 0 0-7.700 7.700c0 5.700 7.700 12.700 7.700 12.700s7.700-7 7.700-12.700A7.700 7.700 0 0 0 12 1.800zM12 6.500a3 3 0 1 1 0 6 3 3 0 0 1 0-6z',
  M: 'M3.500 4.500h3.300V2.500h2.400v2h5.600v-2h2.400v2h3.300v17h-17zM6 10v9h12v-9z',
  T: 'M9.500 20 2.500 13l3-3 4 4L18.500 5l3 3z',
  R: 'M10.700 21.500v-8.200L5.800 8.400v3.200H3.200V4h7.600v2.600H7.600L12 11l4.400-4.400h-3.200V4h7.600v7.600h-2.600V8.400l-4.900 4.900v8.200z',
  G: 'M12 1.800a7.300 7.300 0 0 0-4 13.400V17.500h8v-2.300a7.300 7.300 0 0 0-4-13.400zM8.500 18.800h7v1.600h-7zM10 21.300h4v1.400h-4z',
  X: 'M12 2 1.800 11.300h3V21.500H10v-6h4v6h5.200V11.300h3z',
  B: 'M2.800 3.500h18.400v5.300H2.800zM4.300 10.300h15.400v10.700H4.300zM9 12.500v2.300h6v-2.300z',
  E: 'M4.800 2h9.700l4.700 4.700V22H4.800zM7.800 9v2h8.400V9zM7.800 12.800v2h8.400v-2zM7.800 16.600v2h5.400v-2z',
  I: 'M4 3.500h16L22.500 14v6.500h-19L1.500 14zM6 6l-1.700 7.500h4.200l1.400 2.700h4.200l1.400-2.700h4.200L18 6z',
  W: 'M11 1.800v13.400H2.800zM13 4.800l8.200 10.400H13zM1.800 17h20.400l-3.200 5H5z',
};
/** All symbols side by side, for the neurons' shader. */
export function sheet() {
  const codes = Object.keys(EMBLEMS), size = 64, canvas = document.createElement('canvas');
  canvas.width = size * codes.length;
  canvas.height = size;
  const ink = canvas.getContext('2d');
  ink.fillStyle = '#fff';
  codes.forEach((code, i) => {
    ink.setTransform(size / 32, 0, 0, size / 32, i * size + size / 8, size / 8);
    ink.fill(new Path2D(EMBLEMS[code]), 'evenodd');
  });
  return { canvas, codes };
}
