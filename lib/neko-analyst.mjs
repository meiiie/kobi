import { spawn } from 'node:child_process';
import { existsSync } from 'node:fs';
import { join } from 'node:path';

const ALLOWED_KINDS = new Set([
  'motion', 'cry', 'crySustained', 'faceLost', 'faceReturned',
  'lost', 'recovered', 'dim', 'quality', 'note',
]);
const ALLOWED_FEEDBACK = new Set(['true', 'false', 'unclear']);
const ALLOWED_SOURCES = new Set(['visible', 'offscreen', 'unclear', 'baby', 'other']);
const ALLOWED_STATUS = new Set(['ok', 'warn', 'attention']);
const ANSI_PATTERN = /\u001b\[[0-9;?]*[ -/]*[@-~]/g;

export function formatLocalTime(value) {
  const date = value instanceof Date ? value : new Date(value);
  if (Number.isNaN(date.getTime())) return null;
  const pad = n => String(n).padStart(2, '0');
  const offsetMin = -date.getTimezoneOffset();
  const sign = offsetMin >= 0 ? '+' : '-';
  const absMin = Math.abs(offsetMin);
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}:${pad(date.getSeconds())} ${sign}${pad(Math.floor(absMin / 60))}:${pad(absMin % 60)}`;
}

export function resolveNekoBinary(env = process.env, exists = existsSync) {
  const configured = env.KOBI_NEKO_BIN?.trim();
  if (configured) {
    if (configured.toLowerCase() === 'off' || configured.toLowerCase() === 'none') return null;
    return exists(configured) ? configured : null;
  }
  if (process.platform === 'win32' && env.LOCALAPPDATA) {
    const candidate = join(env.LOCALAPPDATA, 'Programs', 'neko', 'neko.exe');
    if (exists(candidate)) return candidate;
  }
  return null;
}

export function sanitizeAnalysisPayload(body = {}, runtime = {}) {
  const rawEvents = Array.isArray(body.events) ? body.events : [];
  const bounded = rawEvents.slice(0, 120);
  const events = [];
  const feedbackCounts = { true: 0, false: 0, unclear: 0 };
  const kindCounts = {};

  for (const row of bounded) {
    if (!row || typeof row !== 'object') continue;
    const kind = typeof row.kind === 'string' && ALLOWED_KINDS.has(row.kind) ? row.kind : null;
    if (!kind) continue;
    const at = Number(row.at);
    const feedback = typeof row.feedback === 'string' && ALLOWED_FEEDBACK.has(row.feedback) ? row.feedback : null;
    const source = typeof row.source === 'string' && ALLOWED_SOURCES.has(row.source) ? row.source : null;
    const score = Number.isFinite(row.score) ? Math.round(row.score * 1000) / 1000 : null;
    kindCounts[kind] = (kindCounts[kind] || 0) + 1;
    if (feedback) feedbackCounts[feedback] += 1;
    events.push({
      at: Number.isFinite(at) ? formatLocalTime(at) : null,
      kind,
      ...(score !== null ? { score } : {}),
      ...(feedback ? { feedback } : {}),
      ...(source ? { source } : {}),
    });
  }

  const rawSummary = body.summary && typeof body.summary === 'object' ? body.summary : {};
  const summary = {
    total: Number.isFinite(rawSummary.total) ? Math.max(0, Math.floor(rawSummary.total)) : events.length,
    cries: Number.isFinite(rawSummary.cries) ? Math.max(0, Math.floor(rawSummary.cries)) : (kindCounts.cry || 0) + (kindCounts.crySustained || 0),
    motions: Number.isFinite(rawSummary.motions) ? Math.max(0, Math.floor(rawSummary.motions)) : (kindCounts.motion || 0),
    outages: Number.isFinite(rawSummary.outages) ? Math.max(0, Math.floor(rawSummary.outages)) : (kindCounts.lost || 0),
    faceEvents: Number.isFinite(rawSummary.faceEvents) ? Math.max(0, Math.floor(rawSummary.faceEvents)) : (kindCounts.faceLost || 0),
  };

  const clientState = body.client && typeof body.client === 'object' ? body.client : {};
  const cleanRuntime = {
    feedState: typeof clientState.feedState === 'string' ? clientState.feedState.slice(0, 24) : 'unknown',
    transport: typeof clientState.transport === 'string' ? clientState.transport.slice(0, 40) : 'unknown',
    roiActive: Boolean(clientState.roiActive),
    aiAudioOn: Boolean(clientState.aiAudioOn),
    aiPoseOn: Boolean(clientState.aiPoseOn),
    inspectAiOn: Boolean(clientState.inspectAiOn),
    rtspReady: Boolean(runtime.rtspReady),
    rtspClients: Number.isFinite(runtime.rtspClients) ? runtime.rtspClients : 0,
    stayAwake: Boolean(runtime.stayAwake),
    ramMb: Number.isFinite(runtime.ramMb) ? Math.round(runtime.ramMb) : null,
    uptimeMin: Number.isFinite(runtime.uptimeMin) ? Math.round(runtime.uptimeMin) : null,
    recentSleepEvents: Array.isArray(runtime.recentSleepEvents) ? runtime.recentSleepEvents.slice(0, 6) : [],
  };

  return {
    schema: 1,
    privacy: 'metadata_only_no_media',
    summary,
    feedbackCounts,
    kindCounts,
    runtime: cleanRuntime,
    recentEvents: events.slice(0, 40),
  };
}

export function buildPrompt(input) {
  return [
    'Bạn là lớp hậu kiểm metadata cho hệ thống quan sát trẻ em cục bộ KoBi (chỉ hỗ trợ quan sát, KHÔNG chẩn đoán y tế, KHÔNG nhắc SIDS/sinh hiệu).',
    'Dữ liệu dưới đây chỉ là số liệu nhật ký & sức khỏe máy tính (không có hình ảnh hay âm thanh).',
    'Hãy phân tích ngắn gọn, trung thực bằng tiếng Việt và TRẢ VỀ DUY NHẤT 1 đối tượng JSON hợp lệ (không thêm chữ giải thích bên ngoài):',
    '{"status":"ok|warn|attention","headline":"1 câu tối đa 90 ký tự","summary":"2-3 câu tóm tắt nhịp sự kiện và độ ổn định","systemIssues":["tối đa 3 vấn đề kỹ thuật nếu có"],"recommendations":["tối đa 3 gợi ý thiết thực cho người dùng"]}',
    'Quy tắc: nếu có recentSleepEvents (Modern Standby/Sleep) hoặc outages > 0 thì phải nêu rõ trong systemIssues; nếu feedbackCounts.false >= 2 thì gợi ý chỉnh lại vùng Chọn vùng (ROI) hoặc kiểm tra nguồn báo nhầm; nếu chưa có sự kiện và hệ thống khỏe thì trả status="ok".',
    'DATA:',
    JSON.stringify(input),
  ].join('\n');
}

function cleanStringList(value, maxItems = 3, maxLen = 180) {
  if (!Array.isArray(value)) return [];
  const out = [];
  for (const item of value) {
    if (typeof item !== 'string') continue;
    const text = item.trim().replace(/\s+/g, ' ').slice(0, maxLen);
    if (text) out.push(text);
    if (out.length >= maxItems) break;
  }
  return out;
}

export function parseNekoJson(rawStdout) {
  if (typeof rawStdout !== 'string' || !rawStdout.trim()) return null;
  const cleaned = rawStdout
    .replace(ANSI_PATTERN, '')
    .replace(/\[session cumulative:[\s\S]*$/m, '')
    .trim();
  const fenced = cleaned.match(/```(?:json)?\s*([\s\S]*?)```/i);
  const candidates = [];
  if (fenced?.[1]) candidates.push(fenced[1].trim());
  const first = cleaned.indexOf('{');
  const last = cleaned.lastIndexOf('}');
  if (first >= 0 && last > first) candidates.push(cleaned.slice(first, last + 1));

  for (const candidate of candidates) {
    try {
      const parsed = JSON.parse(candidate);
      if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) continue;
      const status = ALLOWED_STATUS.has(parsed.status) ? parsed.status : 'warn';
      const headline = typeof parsed.headline === 'string' && parsed.headline.trim()
        ? parsed.headline.trim().replace(/\s+/g, ' ').slice(0, 120)
        : null;
      const summary = typeof parsed.summary === 'string' && parsed.summary.trim()
        ? parsed.summary.trim().replace(/\s+/g, ' ').slice(0, 500)
        : null;
      if (!summary) continue;
      return {
        status,
        headline: headline || summary.slice(0, 90),
        summary,
        systemIssues: cleanStringList(parsed.systemIssues),
        recommendations: cleanStringList(parsed.recommendations),
      };
    } catch { /* try next candidate */ }
  }
  return null;
}

export function buildLocalFallback(input) {
  const { summary, feedbackCounts, runtime } = input;
  const systemIssues = [];
  const recommendations = [];
  let status = 'ok';

  if (runtime.recentSleepEvents.some(e => e.kind === 'modern_standby_enter' || e.kind === 'sleep')) {
    status = 'warn';
    const last = runtime.recentSleepEvents.find(e => e.kind === 'modern_standby_enter' || e.kind === 'sleep');
    const localAt = formatLocalTime(last.at) || String(last.at);
    systemIssues.push(`Windows từng vào chế độ ngủ/Modern Standby gần đây (${localAt.slice(11, 16)}).`);
    if (!runtime.stayAwake) {
      recommendations.push('Khởi động lại KoBi bằng Start-CanhNoiLan.ps1 bản mới để bật tự giữ máy thức.');
    }
  } else if (!runtime.stayAwake) {
    recommendations.push('Bật tự giữ máy thức qua Start-CanhNoiLan.ps1 trước khi để chạy qua đêm.');
  }

  if (summary.outages > 0) {
    status = 'warn';
    systemIssues.push(`Ghi nhận ${summary.outages} lần mất hình trong nhật ký hiện tại.`);
    recommendations.push('Kiểm tra tín hiệu Wi-Fi của camera IP và nguồn sạc laptop.');
  }

  if (summary.cries > 0 || summary.faceEvents > 0) {
    status = 'attention';
  }

  if (feedbackCounts.false >= 2) {
    recommendations.push(`Có ${feedbackCounts.false} mốc được gắn Báo nhầm — nên thu gọn vùng Chọn vùng (ROI) quanh vị trí bé.`);
  }
  if (!runtime.roiActive && (summary.motions > 0 || summary.faceEvents > 0)) {
    recommendations.push('Nên bấm Chọn vùng quanh chỗ bé nằm để giảm nhiễu từ người lớn và tăng độ nét nhận diện mặt.');
  }
  if (runtime.inspectAiOn) {
    recommendations.push('Tắt Soi AI khi chạy qua đêm để máy mát và tiết kiệm CPU hơn.');
  }

  const headline = summary.total === 0
    ? (systemIssues.length ? 'Chưa có sự kiện, có cảnh báo hệ thống cần kiểm tra' : 'Hệ thống ổn định, chưa ghi nhận sự kiện bất thường')
    : `Đã ghi nhận ${summary.total} mốc (Khóc: ${summary.cries}, Chuyển động: ${summary.motions}, Mất hình: ${summary.outages})`;

  const parts = [];
  if (summary.total === 0) {
    parts.push('Nhật ký phiên hiện chưa có sự kiện nào.');
  } else {
    parts.push(`Nhật ký hiện có ${summary.total} mốc gồm ${summary.cries} tiếng khóc, ${summary.motions} chuyển động, ${summary.outages} mất hình và ${summary.faceEvents} mất dấu mặt.`);
  }
  if (runtime.ramMb !== null) {
    parts.push(`PC Hub đang dùng khoảng ${runtime.ramMb} MB RAM${runtime.stayAwake ? ', chế độ chống ngủ Modern Standby đang bật' : ''}.`);
  }

  return {
    status,
    headline,
    summary: parts.join(' '),
    systemIssues: systemIssues.slice(0, 3),
    recommendations: recommendations.slice(0, 3),
  };
}

export function readRecentWindowsSleepEvents(timeoutMs = 2500) {
  if (process.platform !== 'win32') return Promise.resolve([]);
  const script = [
    '$since = (Get-Date).AddHours(-12);',
    '$ev = Get-WinEvent -FilterHashtable @{LogName="System"; ProviderName="Microsoft-Windows-Kernel-Power"; Id=506,507,42; StartTime=$since} -MaxEvents 8 -ErrorAction SilentlyContinue;',
    'if (-not $ev) { "[]"; exit 0 }',
    '$out = @($ev | ForEach-Object { [pscustomobject]@{ id=$_.Id; at=$_.TimeCreated.ToUniversalTime().ToString("o") } });',
    'ConvertTo-Json -InputObject $out -Compress',
  ].join(' ');
  return new Promise(resolve => {
    let stdout = '';
    const child = spawn('powershell.exe', ['-NoProfile', '-NonInteractive', '-Command', script], {
      windowsHide: true,
      stdio: ['ignore', 'pipe', 'ignore'],
    });
    const timer = setTimeout(() => { try { child.kill(); } catch {} resolve([]); }, timeoutMs);
    child.stdout.on('data', chunk => { stdout += chunk.toString('utf8'); });
    child.once('error', () => { clearTimeout(timer); resolve([]); });
    child.once('close', () => {
      clearTimeout(timer);
      try {
        const parsed = JSON.parse(stdout.trim() || '[]');
        const list = Array.isArray(parsed) ? parsed : [parsed];
        const mapKind = id => id === 506 ? 'modern_standby_enter' : id === 507 ? 'modern_standby_exit' : 'sleep';
        resolve(list
          .filter(x => x && Number.isFinite(x.id) && typeof x.at === 'string')
          .map(x => ({ id: x.id, kind: mapKind(x.id), at: formatLocalTime(x.at) || x.at })));
      } catch {
        resolve([]);
      }
    });
  });
}

function defaultExecNeko(binary, args, timeoutMs) {
  return new Promise((resolve, reject) => {
    let stdout = '';
    let stderr = '';
    let settled = false;
    const child = spawn(binary, args, {
      windowsHide: true,
      stdio: ['ignore', 'pipe', 'pipe'],
    });
    const done = (err, res) => {
      if (settled) return;
      settled = true;
      clearTimeout(timer);
      if (err) reject(err); else resolve(res);
    };
    const timer = setTimeout(() => {
      try { child.kill(); } catch {}
      done(new Error('Neko Core quá thời gian phản hồi.'));
    }, timeoutMs);
    child.stdout.on('data', chunk => { if (stdout.length < 128_000) stdout += chunk.toString('utf8'); });
    child.stderr.on('data', chunk => { if (stderr.length < 32_000) stderr += chunk.toString('utf8'); });
    child.once('error', err => done(err));
    child.once('close', code => {
      if (code !== 0) return done(new Error(`Neko Core thoát mã ${code}.`));
      done(null, { stdout, stderr });
    });
  });
}

export class NekoAnalyst {
  constructor({
    binary = resolveNekoBinary(),
    timeoutMs = 75_000,
    exec = defaultExecNeko,
    sleepProbe = readRecentWindowsSleepEvents,
  } = {}) {
    this.binary = binary;
    this.timeoutMs = timeoutMs;
    this.exec = exec;
    this.sleepProbe = sleepProbe;
    this.busy = false;
    this.versionPromise = null;
  }

  get available() {
    return Boolean(this.binary);
  }

  async getVersion() {
    if (!this.binary) return null;
    if (!this.versionPromise) {
      this.versionPromise = this.exec(this.binary, ['--version'], 3_000)
        .then(({ stdout }) => {
          const match = String(stdout).match(/neko-core\s+([0-9]+\.[0-9]+\.[0-9]+[^\s]*)/i);
          return match ? match[1] : null;
        })
        .catch(() => null);
    }
    return this.versionPromise;
  }

  async analyze(body, runtime = {}) {
    if (this.busy) {
      const err = new Error('Neko Core đang phân tích yêu cầu trước đó.');
      err.status = 429;
      throw err;
    }
    this.busy = true;
    const started = Date.now();
    try {
      const recentSleepEvents = await this.sleepProbe().catch(() => []);
      const input = sanitizeAnalysisPayload(body, {
        ...runtime,
        ramMb: Math.round(process.memoryUsage().rss / (1024 * 1024)),
        uptimeMin: Math.round(process.uptime() / 60),
        recentSleepEvents,
      });
      const version = await this.getVersion();
      if (!this.binary) {
        return {
          ok: true,
          source: 'local-fallback',
          version: null,
          elapsedMs: Date.now() - started,
          checkedAt: new Date().toISOString(),
          ...buildLocalFallback(input),
        };
      }
      const prompt = buildPrompt(input);
      try {
        const { stdout } = await this.exec(this.binary, ['run', '--no-tools', '--once', prompt], this.timeoutMs);
        const parsed = parseNekoJson(stdout);
        if (parsed) {
          return {
            ok: true,
            source: 'neko-core',
            version,
            elapsedMs: Date.now() - started,
            checkedAt: new Date().toISOString(),
            ...parsed,
          };
        }
      } catch {
        /* Fall back cleanly to deterministic local summary when offline or timed out. */
      }
      return {
        ok: true,
        source: 'local-fallback',
        version,
        elapsedMs: Date.now() - started,
        checkedAt: new Date().toISOString(),
        ...buildLocalFallback(input),
      };
    } finally {
      this.busy = false;
    }
  }
}
