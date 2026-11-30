// Minimal ISO/IEC 18004 Byte-mode QR Code SVG encoder (Versions 1..10, ECC Level L).
// Zero external dependencies; designed for offline local-first pairing URLs up to 271 UTF-8 bytes.

const ALIGNS = [
  [], [], [6, 18], [6, 22], [6, 26], [6, 30], [6, 34],
  [6, 22, 38], [6, 24, 42], [6, 26, 46], [6, 28, 50],
];

// [totalCodewords, ecPerBlock, blocksGroup1, dataPerBlock1, blocksGroup2, dataPerBlock2] for ECC Level L
const SPEC_L = [
  null,
  [26, 7, 1, 19, 0, 0],
  [44, 10, 1, 34, 0, 0],
  [70, 15, 1, 55, 0, 0],
  [100, 20, 1, 80, 0, 0],
  [134, 26, 1, 108, 0, 0],
  [172, 18, 2, 68, 0, 0],
  [196, 20, 2, 78, 0, 0],
  [242, 24, 2, 97, 0, 0],
  [292, 30, 2, 116, 0, 0],
  [346, 18, 2, 68, 2, 69],
];

const GF_EXP = new Uint8Array(512);
const GF_LOG = new Uint8Array(256);
{
  let x = 1;
  for (let i = 0; i < 255; i += 1) {
    GF_EXP[i] = x;
    GF_LOG[x] = i;
    x <<= 1;
    if (x & 0x100) x ^= 0x11d;
  }
  for (let i = 255; i < 512; i += 1) GF_EXP[i] = GF_EXP[i - 255];
}

function gfMul(a, b) {
  return a === 0 || b === 0 ? 0 : GF_EXP[GF_LOG[a] + GF_LOG[b]];
}

function rsGenerator(degree) {
  let poly = [1];
  for (let i = 0; i < degree; i += 1) {
    const next = new Array(poly.length + 1).fill(0);
    const factor = GF_EXP[i];
    for (let j = 0; j < poly.length; j += 1) {
      next[j] ^= poly[j];
      next[j + 1] ^= gfMul(poly[j], factor);
    }
    poly = next;
  }
  return poly;
}

function rsRemainder(data, ecCount) {
  const gen = rsGenerator(ecCount);
  const res = new Uint8Array(ecCount);
  for (const byte of data) {
    const factor = byte ^ res[0];
    res.copyWithin(0, 1);
    res[ecCount - 1] = 0;
    for (let j = 0; j < ecCount; j += 1) res[j] ^= gfMul(gen[j + 1], factor);
  }
  return res;
}

function chooseVersion(byteLen) {
  for (let v = 1; v < SPEC_L.length; v += 1) {
    const [, , b1, d1, b2, d2] = SPEC_L[v];
    const dataBytes = b1 * d1 + b2 * d2;
    const countBits = v < 10 ? 8 : 16;
    const capacity = Math.floor((dataBytes * 8 - 4 - countBits) / 8);
    if (byteLen <= capacity) return v;
  }
  throw new Error('Nội dung mã QR quá dài.');
}

function encodeCodewords(bytes, version) {
  const [, ecPerBlock, b1, d1, b2, d2] = SPEC_L[version];
  const totalData = b1 * d1 + b2 * d2;
  const bits = [];
  const push = (val, len) => {
    for (let i = len - 1; i >= 0; i -= 1) bits.push((val >>> i) & 1);
  };
  push(0b0100, 4); // Byte mode
  push(bytes.length, version < 10 ? 8 : 16);
  for (const b of bytes) push(b, 8);
  const maxBits = totalData * 8;
  for (let i = 0; i < 4 && bits.length < maxBits; i += 1) bits.push(0);
  while (bits.length % 8 !== 0) bits.push(0);
  const data = [];
  for (let i = 0; i < bits.length; i += 8) {
    let byte = 0;
    for (let j = 0; j < 8; j += 1) byte = (byte << 1) | bits[i + j];
    data.push(byte);
  }
  const pads = [0xec, 0x11];
  for (let i = 0; data.length < totalData; i += 1) data.push(pads[i & 1]);

  const blocks = [];
  const ecs = [];
  let offset = 0;
  for (const [count, size] of [[b1, d1], [b2, d2]]) {
    for (let i = 0; i < count; i += 1) {
      const slice = data.slice(offset, offset + size);
      offset += size;
      blocks.push(slice);
      ecs.push(rsRemainder(slice, ecPerBlock));
    }
  }
  const out = [];
  const maxDataLen = Math.max(d1, d2);
  for (let i = 0; i < maxDataLen; i += 1) {
    for (const blk of blocks) if (i < blk.length) out.push(blk[i]);
  }
  for (let i = 0; i < ecPerBlock; i += 1) {
    for (const ec of ecs) out.push(ec[i]);
  }
  return out;
}

function formatBits(mask) {
  // ECC Level L = 01 (2 bits), mask = 3 bits
  const data = (0b01 << 3) | mask;
  let rem = data << 10;
  for (let i = 14; i >= 10; i -= 1) {
    if ((rem >>> i) & 1) rem ^= 0x537 << (i - 10);
  }
  return ((data << 10) | rem) ^ 0x5412;
}

function versionBits(version) {
  let rem = version << 12;
  for (let i = 17; i >= 12; i -= 1) {
    if ((rem >>> i) & 1) rem ^= 0x1f25 << (i - 12);
  }
  return (version << 12) | rem;
}

function maskBit(mask, r, c) {
  switch (mask) {
    case 0: return (r + c) % 2 === 0;
    case 1: return r % 2 === 0;
    case 2: return c % 3 === 0;
    case 3: return (r + c) % 3 === 0;
    case 4: return (Math.floor(r / 2) + Math.floor(c / 3)) % 2 === 0;
    case 5: return ((r * c) % 2) + ((r * c) % 3) === 0;
    case 6: return (((r * c) % 2) + ((r * c) % 3)) % 2 === 0;
    case 7: return (((r + c) % 2) + ((r * c) % 3)) % 2 === 0;
    default: return false;
  }
}

function buildMatrix(codewords, version) {
  const size = version * 4 + 17;
  const grid = Array.from({ length: size }, () => new Uint8Array(size));
  const fixed = Array.from({ length: size }, () => new Uint8Array(size));
  const set = (r, c, val) => {
    if (r < 0 || c < 0 || r >= size || c >= size) return;
    grid[r][c] = val ? 1 : 0;
    fixed[r][c] = 1;
  };
  const finder = (r0, c0) => {
    for (let r = -1; r <= 7; r += 1) {
      for (let c = -1; c <= 7; c += 1) {
        const inside = r >= 0 && r <= 6 && c >= 0 && c <= 6;
        const dark = inside && (r === 0 || r === 6 || c === 0 || c === 6 || (r >= 2 && r <= 4 && c >= 2 && c <= 4));
        set(r0 + r, c0 + c, dark);
      }
    }
  };
  finder(0, 0);
  finder(0, size - 7);
  finder(size - 7, 0);
  for (let i = 8; i < size - 8; i += 1) {
    set(6, i, i % 2 === 0);
    set(i, 6, i % 2 === 0);
  }
  const aligns = ALIGNS[version];
  const lastAlign = aligns[aligns.length - 1];
  for (const r0 of aligns) {
    for (const c0 of aligns) {
      if ((r0 === 6 && c0 === 6) || (r0 === 6 && c0 === lastAlign) || (r0 === lastAlign && c0 === 6)) continue;
      for (let r = -2; r <= 2; r += 1) {
        for (let c = -2; c <= 2; c += 1) {
          set(r0 + r, c0 + c, Math.max(Math.abs(r), Math.abs(c)) !== 1);
        }
      }
    }
  }
  // Reserve format info areas + dark module
  for (let i = 0; i < 9; i += 1) {
    if (!fixed[8][i]) set(8, i, 0);
    if (!fixed[i][8]) set(i, 8, 0);
  }
  for (let i = 0; i < 8; i += 1) {
    set(8, size - 1 - i, 0);
    set(size - 1 - i, 8, 0);
  }
  set(size - 8, 8, 1);
  if (version >= 7) {
    const vb = versionBits(version);
    for (let i = 0; i < 18; i += 1) {
      const bit = (vb >>> i) & 1;
      const r = Math.floor(i / 3);
      const c = size - 11 + (i % 3);
      set(r, c, bit);
      set(c, r, bit);
    }
  }

  // Place data bits in zigzag columns
  let bitIdx = 0;
  const totalBits = codewords.length * 8;
  for (let right = size - 1; right >= 1; right -= 2) {
    if (right === 6) right = 5;
    const upward = ((right + 1) & 2) === 0;
    for (let step = 0; step < size; step += 1) {
      const r = upward ? size - 1 - step : step;
      for (let dx = 0; dx < 2; dx += 1) {
        const c = right - dx;
        if (fixed[r][c]) continue;
        const bit = bitIdx < totalBits ? (codewords[bitIdx >> 3] >>> (7 - (bitIdx & 7))) & 1 : 0;
        grid[r][c] = bit;
        bitIdx += 1;
      }
    }
  }

  const applyFormat = (mat, mask) => {
    const bits = formatBits(mask);
    for (let i = 0; i < 6; i += 1) mat[8][i] = (bits >>> (14 - i)) & 1;
    mat[8][7] = (bits >>> 8) & 1;
    mat[8][8] = (bits >>> 7) & 1;
    mat[7][8] = (bits >>> 6) & 1;
    for (let i = 0; i < 6; i += 1) mat[5 - i][8] = (bits >>> (5 - i)) & 1;
    for (let i = 0; i < 8; i += 1) mat[8][size - 1 - i] = (bits >>> i) & 1;
    for (let i = 0; i < 7; i += 1) mat[size - 7 + i][8] = (bits >>> (14 - i)) & 1;
  };

  const penalty = mat => {
    let score = 0;
    for (let r = 0; r < size; r += 1) {
      let run = 1;
      for (let c = 1; c < size; c += 1) {
        if (mat[r][c] === mat[r][c - 1]) run += 1;
        else { if (run >= 5) score += run - 2; run = 1; }
      }
      if (run >= 5) score += run - 2;
    }
    for (let c = 0; c < size; c += 1) {
      let run = 1;
      for (let r = 1; r < size; r += 1) {
        if (mat[r][c] === mat[r - 1][c]) run += 1;
        else { if (run >= 5) score += run - 2; run = 1; }
      }
      if (run >= 5) score += run - 2;
    }
    for (let r = 0; r < size - 1; r += 1) {
      for (let c = 0; c < size - 1; c += 1) {
        const v = mat[r][c];
        if (v === mat[r][c + 1] && v === mat[r + 1][c] && v === mat[r + 1][c + 1]) score += 3;
      }
    }
    return score;
  };

  let best = null;
  let bestScore = Infinity;
  for (let mask = 0; mask < 8; mask += 1) {
    const cand = grid.map((row, r) => row.map((val, c) => (fixed[r][c] ? val : val ^ (maskBit(mask, r, c) ? 1 : 0))));
    applyFormat(cand, mask);
    const sc = penalty(cand);
    if (sc < bestScore) { bestScore = sc; best = cand; }
  }
  return best;
}

export function qrMatrix(text) {
  const bytes = new TextEncoder().encode(String(text));
  const version = chooseVersion(bytes.length);
  return buildMatrix(encodeCodewords(bytes, version), version);
}

export function qrSvg(text, { margin = 4 } = {}) {
  const mat = qrMatrix(text);
  const size = mat.length;
  const full = size + margin * 2;
  const paths = [];
  for (let r = 0; r < size; r += 1) {
    for (let c = 0; c < size; c += 1) {
      if (mat[r][c]) paths.push(`M${c + margin},${r + margin}h1v1h-1z`);
    }
  }
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${full} ${full}" shape-rendering="crispEdges" role="img" aria-label="Mã QR kết nối KoBi"><rect width="100%" height="100%" fill="#fff"/><path fill="#101820" d="${paths.join('')}"/></svg>`;
}
