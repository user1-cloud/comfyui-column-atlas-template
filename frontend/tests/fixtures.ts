import type {
  ArticleDetail,
  ArticleSummary,
  Author,
  ModelRecord,
} from '@/types/data';

export const authorsFixture: Author[] = [
  { uid: '900000000001', name: 'Synthetic Author One', profile_url: 'https://space.bilibili.com/900000000001', avatar_url: null },
  { uid: '900000000002', name: 'Synthetic Author Two', profile_url: 'https://space.bilibili.com/900000000002', avatar_url: null },
];

export const summariesFixture: ArticleSummary[] = [
  {
    article_id: '1000001',
    author_uid: '900000000001',
    title: 'Alpha Synthetic Column',
    url: 'https://www.bilibili.com/read/cv1000001',
    published_at: '2000-01-01T00:00:00+08:00',
    updated_at: null,
    cover_image_id: 'img_aaa',
    workflow_image_count: 1,
    image_count: 2,
    thumbnail: { path: 'media/thumb/img_aaa.webp', width: 32, height: 21 },
    preview: { path: 'media/preview/img_aaa.webp', width: 64, height: 43 },
  },
  {
    article_id: '1000002',
    author_uid: '900000000002',
    title: 'Beta Synthetic Column',
    url: 'https://www.bilibili.com/read/cv1000002',
    published_at: '2000-01-02T00:00:00+08:00',
    updated_at: '2000-01-03T00:00:00+08:00',
    cover_image_id: 'img_bbb',
    workflow_image_count: 1,
    image_count: 1,
    thumbnail: { path: 'media/thumb/img_bbb.webp', width: 32, height: 32 },
    preview: null,
  },
];

export const detailsFixture: ArticleDetail[] = [
  {
    schema_version: '1.0.0',
    article_id: '1000001',
    author_uid: '900000000001',
    title: 'Alpha Synthetic Column',
    url: 'https://www.bilibili.com/read/cv1000001',
    published_at: '2000-01-01T00:00:00+08:00',
    updated_at: null,
    cover_image_id: 'img_aaa',
    workflow_image_count: 1,
    image_count: 2,
    images: [
      {
        image_id: 'img_aaa',
        ordinal: 0,
        original_url: 'https://example.invalid/a1.png',
        width: 120,
        height: 80,
        has_workflow: true,
        parse_status: 'ok',
        derivatives: {
          thumbnail: { path: 'media/thumb/img_aaa.webp', width: 32, height: 21 },
          preview: { path: 'media/preview/img_aaa.webp', width: 64, height: 43 },
        },
        prompt_entries: [
          { role: 'positive', text: 'alpha positive prompt', source_node_id: '10' },
          { role: 'negative', text: 'alpha negative prompt', source_node_id: '11' },
        ],
        lora_usages: [
          { model_key: 'lora_sha256_aaa', enabled: true, stack_order: 0, strength_model: 0.8, strength_clip: 0.8, source_node_id: '20' },
        ],
        base_models: [{ kind: 'checkpoint', name: 'synthetic-checkpoint.safetensors' }],
      },
      {
        image_id: 'img_plain',
        ordinal: 1,
        original_url: 'https://example.invalid/a2.png',
        width: 100,
        height: 70,
        has_workflow: false,
        parse_status: 'no_workflow',
        derivatives: {
          thumbnail: { path: 'media/thumb/img_plain.webp', width: 32, height: 22 },
          preview: { path: 'media/preview/img_plain.webp', width: 64, height: 45 },
        },
        prompt_entries: [],
        lora_usages: [],
        base_models: [],
      },
    ],
  },
  {
    schema_version: '1.0.0',
    article_id: '1000002',
    author_uid: '900000000002',
    title: 'Beta Synthetic Column',
    url: 'https://www.bilibili.com/read/cv1000002',
    published_at: '2000-01-02T00:00:00+08:00',
    updated_at: null,
    cover_image_id: 'img_bbb',
    workflow_image_count: 1,
    image_count: 1,
    images: [
      {
        image_id: 'img_bbb',
        ordinal: 0,
        original_url: 'https://example.invalid/b1.png',
        width: 80,
        height: 80,
        has_workflow: true,
        parse_status: 'ok',
        derivatives: null,
        prompt_entries: [{ role: 'positive', text: 'beta prompt', source_node_id: '10' }],
        lora_usages: [
          { model_key: 'lora_name_beta-lora', enabled: true, stack_order: 0, strength_model: 0.6, strength_clip: 0.4, source_node_id: '21' },
          { model_key: 'lora_sha256_aaa', enabled: true, stack_order: 1, strength_model: 0.5, strength_clip: 0.5, source_node_id: '22' },
        ],
        base_models: [{ kind: 'checkpoint', name: 'synthetic-checkpoint.safetensors' }],
      },
    ],
  },
];

export const modelsFixture: ModelRecord[] = [
  {
    model_key: 'lora_sha256_aaa',
    kind: 'lora',
    marker: 'alpha-lora',
    local_filename: 'alpha-lora.safetensors',
    sha256: 'a'.repeat(64),
    local_status: 'present',
    civitai_status: 'exact',
    civitai: {
      model_name: 'Alpha Model',
      version_name: 'v1',
      model_url: 'https://civitai.invalid/models/10',
      version_url: 'https://civitai.invalid/models/10?modelVersionId=11',
      base_model: 'SDXL',
    },
    usages: [
      { author_uid: '900000000001', article_id: '1000001', image_id: 'img_aaa', stack_order: 0, strength_model: 0.8, strength_clip: 0.8, source_node_id: '20' },
      { author_uid: '900000000002', article_id: '1000002', image_id: 'img_bbb', stack_order: 1, strength_model: 0.5, strength_clip: 0.5, source_node_id: '22' },
    ],
  },
  {
    model_key: 'lora_name_beta-lora',
    kind: 'lora',
    marker: 'beta-lora',
    local_filename: null,
    sha256: null,
    local_status: 'not_checked',
    civitai_status: 'unmatched',
    civitai: null,
    usages: [
      { author_uid: '900000000002', article_id: '1000002', image_id: 'img_bbb', stack_order: 0, strength_model: 0.6, strength_clip: 0.4, source_node_id: '21' },
    ],
  },
  {
    model_key: 'lora_name_gamma-lora',
    kind: 'lora',
    marker: 'gamma-lora',
    local_filename: 'gamma-lora.safetensors',
    sha256: 'c'.repeat(64),
    local_status: 'missing',
    civitai_status: 'query_failed',
    civitai: null,
    usages: [],
  },
];