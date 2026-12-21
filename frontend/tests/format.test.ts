import { describe, expect, it } from 'vitest';
import { describeWeights, formatWeights } from '@/lib/format';

describe('LoRA weight formatting', () => {
  it('merges equal model/clip weights into one value', () => {
    const w = formatWeights(0.8, 0.8, 'en');
    expect(w.split).toBe(false);
    expect(w.combined).toBe('0.8');
    expect(describeWeights(0.8, 0.8, 'en')).toEqual(['Model/CLIP 0.8']);
  });

  it('keeps different model/clip weights separate', () => {
    const w = formatWeights(0.6, 0.4, 'zh-CN');
    expect(w.split).toBe(true);
    expect(w.model).toBe('0.6');
    expect(w.clip).toBe('0.4');
    expect(describeWeights(0.6, 0.4, 'zh-CN')).toEqual(['模型 0.6', 'CLIP 0.4']);
  });

  it('handles model-only and clip-only weights', () => {
    expect(describeWeights(0.9, null, 'en')).toEqual(['Model 0.9']);
    expect(describeWeights(null, 0.3, 'en')).toEqual(['CLIP 0.3']);
  });

  it('does not invent weights when both are missing', () => {
    expect(formatWeights(null, null, 'en')).toEqual({
      split: false,
      combined: null,
      model: null,
      clip: null,
      single: null,
    });
    expect(describeWeights(undefined, null, 'en')).toEqual(['Unspecified']);
  });

  it('keeps precision up to three decimals', () => {
    expect(formatWeights(0.125, 0.125, 'en').combined).toBe('0.125');
  });
});