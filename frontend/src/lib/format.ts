import { formatWeightValue, t } from '@/i18n';

export interface WeightDisplay {
  /** True when model and CLIP weights differ and must be shown separately. */
  split: boolean;
  /** Formatted weight when model and CLIP are equal (or only one value is present). */
  combined: string | null;
  /** Formatted model weight when split. */
  model: string | null;
  /** Formatted CLIP weight when split. */
  clip: string | null;
  /** Which single side is present when only one weight exists. */
  single: 'model' | 'clip' | 'both' | null;
}

/**
 * Format a LoRA weight pair:
 * - equal model/clip weights collapse into a single value;
 * - differing weights are returned separately;
 * - missing values stay missing instead of being invented.
 */
export function formatWeights(
  strengthModel: number | null | undefined,
  strengthClip: number | null | undefined,
  locale: string,
): WeightDisplay {
  const hasModel = typeof strengthModel === 'number' && Number.isFinite(strengthModel);
  const hasClip = typeof strengthClip === 'number' && Number.isFinite(strengthClip);
  if (!hasModel && !hasClip) {
    return { split: false, combined: null, model: null, clip: null, single: null };
  }
  if (hasModel && hasClip && strengthModel === strengthClip) {
    return {
      split: false,
      combined: formatWeightValue(locale, strengthModel),
      model: null,
      clip: null,
      single: 'both',
    };
  }
  if (hasModel && hasClip) {
    return {
      split: true,
      combined: null,
      model: formatWeightValue(locale, strengthModel),
      clip: formatWeightValue(locale, strengthClip),
      single: null,
    };
  }
  if (hasModel) {
    return {
      split: false,
      combined: formatWeightValue(locale, strengthModel),
      model: null,
      clip: null,
      single: 'model',
    };
  }
  return {
    split: false,
    combined: formatWeightValue(locale, strengthClip as number),
    model: null,
    clip: null,
    single: 'clip',
  };
}

/** Human-readable weight labels for a LoRA usage, already localized. */
export function describeWeights(
  strengthModel: number | null | undefined,
  strengthClip: number | null | undefined,
  locale: string,
): string[] {
  const display = formatWeights(strengthModel, strengthClip, locale);
  if (display.split) {
    return [
      t(locale, 'weight.model', { value: display.model ?? '' }),
      t(locale, 'weight.clip', { value: display.clip ?? '' }),
    ];
  }
  if (display.combined === null) return [t(locale, 'weight.unspecified')];
  if (display.single === 'model') {
    return [t(locale, 'weight.model', { value: display.combined })];
  }
  if (display.single === 'clip') {
    return [t(locale, 'weight.clip', { value: display.combined })];
  }
  return [t(locale, 'weight.same', { value: display.combined })];
}