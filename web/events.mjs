export const observerLabels = {
  faceClear: 'Thấy rõ mặt', faceCovered: 'Mặt bị che', faceUnknown: 'Mặt chưa rõ',
  supine: 'Nằm ngửa', side: 'Nằm nghiêng', prone: 'Nằm sấp', postureUnknown: 'Tư thế chưa rõ',
  asleep: 'Đang ngủ', awake: 'Đang thức', sleepUnknown: 'Ngủ/thức chưa rõ',
};

export const eventNames = {
  lost: 'Mất hình',
  restored: 'Hình đã trở lại',
  motion: 'Phát hiện chuyển động',
  dim: 'Hình không đủ rõ',
  cry: 'Có thể có tiếng khóc',
  crySustained: 'Tín hiệu khóc lặp lại',
  faceLost: 'Mất dấu mũi và mắt',
  faceRecovered: 'Đã thấy lại mũi và mắt',
  clip: 'Đoạn xem lại',
  ...observerLabels,
};

export const feedbackNames = { correct: 'Đúng', incorrect: 'Báo nhầm', unknown: 'Không rõ' };
export const crySourceNames = {
  inFrame: 'Bé trong khung hình',
  multiFace: 'Nhiều khuôn mặt',
  unknown: 'Chưa rõ nguồn phát',
};
const storageKey = 'canh-noi-events-v1';
const maximumRetained = 500;
const lifetime = 7 * 24 * 60 * 60 * 1_000;

export function summarizeEvents(rows) {
  const summary = { total: rows.length, cries: 0, motions: 0, outages: 0, faceEvents: 0 };
  for (const { kind } of rows) {
    switch (kind) {
      case 'cry':
      case 'crySustained': summary.cries += 1; break;
      case 'motion': summary.motions += 1; break;
      case 'lost': summary.outages += 1; break;
      case 'faceLost': summary.faceEvents += 1; break;
    }
  }
  return summary;
}

export class EventJournal {
  constructor(storage, now = Date.now) {
    this.storage = storage;
    this.now = now;
    this.rows = [];
    try {
      const saved = JSON.parse(storage.getItem(storageKey) ?? '[]');
      if (Array.isArray(saved)) {
        this.rows = saved.filter(row => row && typeof row.id === 'string' && Object.hasOwn(eventNames, row.kind)
          && Number.isFinite(row.at) && !row.fixture);
      }
    } catch { /* An unavailable store still permits a temporary journal. */ }
    this.persist();
  }

  add(kind, { position = null, score = null, source = null } = {}) {
    const validSource = source && Object.hasOwn(crySourceNames, source) ? source : null;
    const row = { id: crypto.randomUUID(), at: this.now(), kind, position, score, feedback: null,
      ...(validSource ? { source: validSource } : {}) };
    this.rows.unshift(row);
    this.persist();
    return row;
  }

  adopt({ id, at, kind, source = null, feedback = null }) {
    if (typeof id !== 'string' || !Object.hasOwn(eventNames, kind) || !Number.isFinite(at)) return null;
    const known = this.rows.find(row => row.id === id);
    if (known) {
      known.feedback = Object.hasOwn(feedbackNames, feedback) ? feedback : null;
      known.kind = kind;
      this.persist();
      return known;
    }
    const row = { id, at, kind, position: null, score: null, hub: true,
      feedback: Object.hasOwn(feedbackNames, feedback) ? feedback : null,
      ...(source && Object.hasOwn(crySourceNames, source) ? { source } : {}) };
    this.rows.push(row);
    this.rows.sort((a, b) => b.at - a.at);
    this.persist();
    return row;
  }

  mark(id, feedback) {
    const row = this.rows.find(entry => entry.id === id);
    if (row && (feedback === null || Object.hasOwn(feedbackNames, feedback))) row.feedback = feedback;
    this.persist();
  }

  clear() {
    this.rows = [];
    this.persist();
  }

  persist() {
    const now = this.now();
    this.rows = this.rows.filter(row => now - row.at < lifetime);
    for (let i = this.rows.length - 1; i >= 0 && this.rows.length > maximumRetained; i -= 1) {
      const { kind } = this.rows[i];
      if (kind === 'motion' || kind === 'dim') this.rows.splice(i, 1);
    }
    if (this.rows.length > maximumRetained) this.rows.length = maximumRetained;
    try { this.storage.setItem(storageKey, JSON.stringify(this.rows)); } catch { /* Memory remains usable. */ }
  }
}
