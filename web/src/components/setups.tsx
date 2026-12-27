"use client";

import {
  Select,
  SelectContent,
  SelectGroup,
  SelectItem,
  SelectLabel,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import type { Setup } from "@/lib/api";

export const ORCHESTRATORS: Record<string, string> = {
  pipeline: "Pipeline",
  single_agent: "Single agent",
  single_agent_coverage: "Single agent with a coverage check",
  multi_agent: "Multi-agent",
};
export const orchestrator = (name: string) => ORCHESTRATORS[name] ?? name;

export const setupName = (name: string) => (name === "default" ? "Default" : name);

/** Every setup, grouped by who decides what happens next: the code or the model. */
export function SetupSelect({
  id,
  setups,
  value,
  onChange,
  taken = [],
  disabled,
}: {
  id: string;
  setups: Setup[];
  value: string;
  onChange: (name: string) => void;
  taken?: string[];
  disabled?: boolean;
}) {
  const groups = [...new Set(setups.map((s) => s.components.orchestrator))];
  return (
    <Select value={value} onValueChange={onChange} disabled={disabled}>
      <SelectTrigger id={id} className="w-full bg-card shadow-none">
        <SelectValue />
      </SelectTrigger>
      <SelectContent>
        {groups.map((group) => (
          <SelectGroup key={group}>
            <SelectLabel>{orchestrator(group)}</SelectLabel>
            {setups
              .filter((s) => s.components.orchestrator === group)
              .map((s) => (
                <SelectItem
                  key={s.name}
                  value={s.name}
                  disabled={Boolean(s.problem) || (taken.includes(s.name) && s.name !== value)}
                >
                  {setupName(s.name)}
                </SelectItem>
              ))}
          </SelectGroup>
        ))}
      </SelectContent>
    </Select>
  );
}
