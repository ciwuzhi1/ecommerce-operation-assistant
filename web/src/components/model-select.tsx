"use client";

import { useState } from "react";

/** 设置页模型字段的类型：文本、图片、视频共用同一套下拉 + 手工输入逻辑。 */
type ModelKind = "text" | "image" | "video";

type ModelOption = {
  value: string;
  description: string;
};

type ProviderOption = {
  value: string;
  label: string;
  description: string;
};

/** 下拉里代表「自定义 / 手工输入」的哨兵值，不会作为模型 ID 提交。 */
const CUSTOM_OPTION = "__custom__";

const PROVIDER_OPTIONS: ProviderOption[] = [
  { value: "dashscope", label: "DashScope / 通义万相", description: "阿里云百炼 · 通义万相" },
  { value: "jimeng", label: "Jimeng / 即梦", description: "火山引擎 · 即梦图像与视频" },
  { value: "minimax", label: "MiniMax / 海螺 H3", description: "MiniMax · 海螺图像与视频" },
  { value: "custom", label: "Custom", description: "自定义适配器，手工填写模型 ID" },
];

/** 图片模型清单按 Provider 分派；custom 不预置，只能用自定义输入。 */
const IMAGE_MODELS: Record<string, ModelOption[]> = {
  dashscope: [
    { value: "wan2.6-t2i", description: "通义万相文生图，历史值，保留兼容" },
  ],
  jimeng: [
    { value: "jimeng_t2i_v30", description: "即梦文生图 v3.0" },
  ],
  minimax: [
    { value: "image-01", description: "1024×1024 主图，¥0.025/张（已归入历史模型）" },
    { value: "H3-Image", description: "最高 4K，最多 16 张参考图" },
  ],
  custom: [],
};

/** 视频模型清单按 Provider 分派；实际可选值以后端适配器支持为准。 */
const VIDEO_MODELS: Record<string, ModelOption[]> = {
  dashscope: [
    { value: "wan2.6-t2v", description: "通义万相文生视频" },
  ],
  jimeng: [
    { value: "jimeng_t2v_v30", description: "即梦文生视频 v3.0" },
  ],
  minimax: [
    { value: "MiniMax-H3", description: "768P/2K，带原生音频，4–15 秒" },
    { value: "MiniMax-H3-Highspeed", description: "480P/768P，更便宜更快，不支持 2K" },
    { value: "MiniMax-H3-Lite", description: "480P/768P，成本最低，不支持 2K" },
    { value: "MiniMax-H3-Max", description: "480P/768P，速度快，不支持 2K" },
    { value: "MiniMax-Hailuo-2.3", description: "1080P，无原生音频" },
    { value: "MiniMax-Hailuo-2.3-Fast", description: "1080P，速度更快，无原生音频" },
    { value: "MiniMax-Hailuo-02", description: "768P/1080P，无音频，¥2/条" },
  ],
  custom: [],
};

/** 文本模型没有 provider 字段，只给一组常见值外加自定义输入。 */
const TEXT_MODELS: ModelOption[] = [
  { value: "deepseek-flash", description: "快速、低成本，适合高频诊断" },
  { value: "deepseek-v4-pro", description: "推理更强，适合复杂方案与复盘" },
];

// 复用设置页原有输入控件的 Tailwind 类名，保证视觉与其它字段一致。
const LABEL_CLASS = "text-sm font-medium text-slate-700";
const FIELD_CLASS =
  "mt-2 h-11 w-full rounded-md border border-slate-200 bg-white px-3 text-sm text-slate-950 outline-none transition focus:border-emerald-500 focus:ring-4 focus:ring-emerald-100";

/** 渲染 Provider + Model 联动下拉；两项字段名仍由父级表单决定，提交时各只产生一个值。 */
export function ModelSelect({
  kind,
  providerName,
  modelName,
  defaultProvider = "",
  defaultModel,
}: {
  kind: ModelKind;
  providerName?: string;
  modelName: string;
  defaultProvider?: string;
  defaultModel: string;
}) {
  const initialProvider = kind === "text" ? "" : normalizeProvider(defaultProvider);
  const [provider, setProvider] = useState(initialProvider);
  const [model, setModel] = useState(defaultModel);
  // 已有值不在当前清单里时进入自定义模式并回填原值，避免保存时把用户配置清空。
  const [custom, setCustom] = useState(
    () => !hasOption(modelOptions(kind, initialProvider), defaultModel),
  );

  const options = modelOptions(kind, provider);
  const providerChoices =
    provider && !PROVIDER_OPTIONS.some((option) => option.value === provider)
      ? [
          ...PROVIDER_OPTIONS,
          {
            value: provider,
            label: `当前值：${provider}`,
            description: "未识别的 Provider，保留原值",
          },
        ]
      : PROVIDER_OPTIONS;

  /** 切换 Provider 后同步模型清单：能命中就保留，否则落到新清单首项或自定义模式。 */
  function handleProviderChange(nextProvider: string) {
    setProvider(nextProvider);
    if (custom) {
      // 手工输入模式下保留用户已填的模型 ID，切换 Provider 不应清空输入。
      return;
    }
    const nextOptions = modelOptions(kind, nextProvider);
    if (nextOptions.some((option) => option.value === model)) {
      return;
    }
    if (nextOptions.length === 0) {
      setCustom(true);
      return;
    }
    setModel(nextOptions[0].value);
  }

  function handleModelChange(nextModel: string) {
    if (nextModel === CUSTOM_OPTION) {
      setCustom(true);
      return;
    }
    setCustom(false);
    setModel(nextModel);
  }

  return (
    <>
      {kind !== "text" && providerName ? (
        <label className="block">
          <span className={LABEL_CLASS}>Provider</span>
          <select
            name={providerName}
            value={provider}
            onChange={(event) => handleProviderChange(event.target.value)}
            className={FIELD_CLASS}
            title="后端按 Provider 精确分派，切换后模型清单会随之变化"
          >
            {providerChoices.map((option) => (
              <option key={option.value} value={option.value} title={option.description}>
                {option.label}
              </option>
            ))}
          </select>
        </label>
      ) : null}

      <label className="block">
        <span className={LABEL_CLASS}>Model</span>
        {/* 自定义模式下 select 不参与提交（无 name），由下方 input 用同一个 name 提交单值。 */}
        <select
          name={custom ? undefined : modelName}
          value={custom ? CUSTOM_OPTION : model}
          onChange={(event) => handleModelChange(event.target.value)}
          className={FIELD_CLASS}
          title="从已知模型中选择；接入新模型时选「自定义 / 手工输入」"
        >
          {options.map((option) => (
            <option key={option.value} value={option.value} title={option.description}>
              {option.value} —— {option.description}
            </option>
          ))}
          <option value={CUSTOM_OPTION} title="手工填写模型 ID，适用于尚未预置的新模型">
            自定义 / 手工输入
          </option>
        </select>
        {custom ? (
          <input
            name={modelName}
            value={model}
            onChange={(event) => setModel(event.target.value)}
            placeholder="输入模型 ID，例如 image-01"
            autoComplete="off"
            spellCheck={false}
            className={`${FIELD_CLASS} font-mono`}
          />
        ) : null}
      </label>
    </>
  );
}

/** 按模型类型和 Provider 取清单；文本模型忽略 Provider，未知 Provider 视为空清单。 */
function modelOptions(kind: ModelKind, provider: string): ModelOption[] {
  if (kind === "text") {
    return TEXT_MODELS;
  }
  const byProvider = kind === "image" ? IMAGE_MODELS : VIDEO_MODELS;
  return byProvider[provider] ?? [];
}

/** 空值回落到 dashscope，保持与旧 ProviderSelect 的默认行为一致。 */
function normalizeProvider(provider: string): string {
  return provider.trim() || "dashscope";
}

function hasOption(options: ModelOption[], value: string): boolean {
  return options.some((option) => option.value === value);
}
