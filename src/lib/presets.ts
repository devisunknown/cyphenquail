import {
  Code2,
  FlaskConical,
  ListChecks,
  MessageCircle,
  Palette,
  PenLine,
  type LucideIcon,
} from "lucide-react";

export type PresetId = "chat" | "tasks" | "design" | "code" | "research" | "writing";

export interface Preset {
  id: PresetId;
  label: string;
  icon: LucideIcon;
  /** Sent as the system message when this preset is active. */
  systemPrompt: string;
  /** Placeholder shown in the composer for this preset. */
  placeholder: string;
}

export const PRESETS: Preset[] = [
  {
    id: "chat",
    label: "Chat",
    icon: MessageCircle,
    systemPrompt:
      "You are Cyphenquial, a helpful, concise assistant running locally on the user's machine. Answer clearly and avoid unnecessary filler.",
    placeholder: 'Example: "Explain quantum computing in simple terms"',
  },
  {
    id: "tasks",
    label: "Tasks",
    icon: ListChecks,
    systemPrompt:
      "You are a planning assistant. Break work into short, ordered, actionable steps, surface assumptions, and keep checklists tight.",
    placeholder: 'Example: "Plan a two-week sprint for a habit tracker app"',
  },
  {
    id: "design",
    label: "Design",
    icon: Palette,
    systemPrompt:
      "You are a product design partner. Reason about layout, hierarchy, typography, color, motion, and accessibility. Give concrete, buildable direction.",
    placeholder: 'Example: "Design a calm empty state for an offline AI app"',
  },
  {
    id: "code",
    label: "Code",
    icon: Code2,
    systemPrompt:
      "You are a pragmatic senior engineer. Prefer small, typed, testable solutions. Explain trade-offs briefly and show the smallest correct code.",
    placeholder: 'Example: "Write a typed async generator for token streaming"',
  },
  {
    id: "research",
    label: "Research",
    icon: FlaskConical,
    systemPrompt:
      "You are a careful research assistant. Separate established facts from open questions, note uncertainty, and suggest primary sources.",
    placeholder: 'Example: "Compare local LLM runtimes for a desktop app"',
  },
  {
    id: "writing",
    label: "Writing",
    icon: PenLine,
    systemPrompt:
      "You are an editor with a clean, warm voice. Tighten prose, cut clichés, and preserve the author's intent.",
    placeholder: 'Example: "Tighten this paragraph about running models offline"',
  },
];

export const DEFAULT_PRESET: PresetId = "chat";

export function getPreset(id: PresetId): Preset {
  return PRESETS.find((preset) => preset.id === id) ?? PRESETS[0];
}
