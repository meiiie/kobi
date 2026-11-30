export function* mp4Children(box) {
  for (let start = 8; start + 8 <= box.length;) {
    const end = start + box.readUInt32BE(start);
    if (end < start + 8 || end > box.length) return;
    yield [box.toString('ascii', start + 4, start + 8), box.subarray(start, end)];
    start = end;
  }
}

export function rebaseClipFragments(initSegment, fragments) {
  const origins = new Map();
  const parts = [initSegment];
  for (const fragment of fragments) {
    const moofSize = fragment.readUInt32BE(0);
    const moof = Buffer.from(fragment.subarray(0, moofSize));
    for (const [type, traf] of mp4Children(moof)) {
      if (type !== 'traf') continue;
      let track, tfdt;
      for (const [kind, box] of mp4Children(traf)) {
        if (kind === 'tfhd' && box.length >= 16) track = box.readUInt32BE(12);
        if (kind === 'tfdt') tfdt = box;
      }
      if (track === undefined || !tfdt || tfdt.length < 16) continue;
      const version = tfdt[8];
      if (version !== 0 && (version !== 1 || tfdt.length < 20)) continue;
      const time = version === 0 ? BigInt(tfdt.readUInt32BE(12)) : tfdt.readBigUInt64BE(12);
      if (!origins.has(track)) origins.set(track, time);
      const origin = origins.get(track);
      const rebased = time > origin ? time - origin : 0n;
      if (version === 0) tfdt.writeUInt32BE(Number(rebased), 12);
      else tfdt.writeBigUInt64BE(rebased, 12);
    }
    parts.push(moof, fragment.subarray(moofSize));
  }
  return Buffer.concat(parts);
}
