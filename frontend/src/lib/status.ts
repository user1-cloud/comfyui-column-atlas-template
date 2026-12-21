import type { MessageKey } from '@/i18n';

export type StatusTone = 'ok' | 'warn' | 'bad' | 'neutral';

export interface StatusDescriptor {
  key: MessageKey;
  tone: StatusTone;
  /** Text glyph so state never relies on colour alone. */
  glyph: string;
}

export function localStatusDescriptor(status: string): StatusDescriptor {
  switch (status) {
    case 'present':
      return { key: 'status.local.present', tone: 'ok', glyph: '✓' };
    case 'missing':
      return { key: 'status.local.missing', tone: 'bad', glyph: '✕' };
    default:
      return { key: 'status.local.not_checked', tone: 'neutral', glyph: '?' };
  }
}

export function civitaiStatusDescriptor(status: string): StatusDescriptor {
  switch (status) {
    case 'exact':
      return { key: 'status.civitai.exact', tone: 'ok', glyph: '✓' };
    case 'derived':
      return { key: 'status.civitai.derived', tone: 'warn', glyph: '≈' };
    case 'unmatched':
      return { key: 'status.civitai.unmatched', tone: 'neutral', glyph: '–' };
    case 'query_failed':
      return { key: 'status.civitai.query_failed', tone: 'bad', glyph: '!' };
    default:
      return { key: 'status.civitai.not_checked', tone: 'neutral', glyph: '?' };
  }
}

export function parseStatusDescriptor(status: string): StatusDescriptor {
  switch (status) {
    case 'ok':
      return { key: 'parseStatus.ok', tone: 'ok', glyph: '✓' };
    case 'no_workflow':
      return { key: 'parseStatus.no_workflow', tone: 'neutral', glyph: '–' };
    case 'no_prompt_entries':
      return { key: 'parseStatus.no_prompt_entries', tone: 'warn', glyph: '!' };
    case 'malformed_json':
      return { key: 'parseStatus.malformed_json', tone: 'bad', glyph: '✕' };
    case 'corrupt':
      return { key: 'parseStatus.corrupt', tone: 'bad', glyph: '✕' };
    case 'unsupported':
      return { key: 'parseStatus.unsupported', tone: 'warn', glyph: '!' };
    default:
      return { key: 'parseStatus.no_workflow', tone: 'neutral', glyph: '–' };
  }
}

export function reportStatusDescriptor(status: string): StatusDescriptor {
  switch (status) {
    case 'complete':
      return { key: 'report.complete', tone: 'ok', glyph: '✓' };
    case 'partial':
      return { key: 'report.partial', tone: 'warn', glyph: '◐' };
    case 'degraded':
      return { key: 'report.degraded', tone: 'warn', glyph: '!' };
    default:
      return { key: 'report.failed', tone: 'bad', glyph: '✕' };
  }
}

export function toneClasses(tone: StatusTone): string {
  switch (tone) {
    case 'ok':
      return 'border-emerald-300 bg-emerald-50 text-emerald-800';
    case 'warn':
      return 'border-amber-300 bg-amber-50 text-amber-900';
    case 'bad':
      return 'border-rose-300 bg-rose-50 text-rose-900';
    default:
      return 'border-slate-300 bg-slate-100 text-slate-700';
  }
}