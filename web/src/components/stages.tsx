"use client";

import {
  Bookmark,
  ChevronDown,
  CircleSlash,
  MessagesSquare,
  Send,
  Trophy,
  Undo2,
  type LucideIcon,
} from "lucide-react";
import { toast } from "sonner";
import { cn } from "cn";
import { message } from "@/components/bits";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { useRefresh } from "@/hooks/use-data";
import { api, type Application, type Stage } from "@/lib/api";

export const STAGES: Record<Stage, { label: string; icon: LucideIcon; tone: string }> = {
  saved: { label: "Saved", icon: Bookmark, tone: "text-muted-foreground" },
  applied: { label: "Applied", icon: Send, tone: "text-brand-ink" },
  interviewing: { label: "Interviewing", icon: MessagesSquare, tone: "text-brand-ink" },
  offer: { label: "Offer", icon: Trophy, tone: "text-shown-ink" },
  not_selected: { label: "Not selected", icon: CircleSlash, tone: "text-muted-foreground" },
  withdrawn: { label: "Withdrawn", icon: Undo2, tone: "text-muted-foreground" },
};
export const STAGE_ORDER = Object.keys(STAGES) as Stage[];

export function StageIcon({ stage, className }: { stage: Stage; className?: string }) {
  const { icon: Icon, tone } = STAGES[stage];
  return <Icon aria-hidden className={cn("size-4 shrink-0", tone, className)} />;
}

/** Shows how far an application has come, and changes it. */
export function StageMenu({ application }: { application: Application }) {
  const refresh = useRefresh();
  async function change(stage: Stage) {
    try {
      await api.setStage(application.id, stage);
      await refresh("applications");
      toast.success(`Moved to ${STAGES[stage].label}.`);
    } catch (error) {
      toast.error(message(error));
    }
  }
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button
          variant="outline"
          size="sm"
          className="w-36 justify-between font-normal shadow-none"
          aria-label={`Stage: ${STAGES[application.stage].label}. Change it`}
        >
          <span className="flex items-center gap-2">
            <StageIcon stage={application.stage} />
            {STAGES[application.stage].label}
          </span>
          <ChevronDown aria-hidden className="size-3.5 text-muted-foreground" />
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" className="w-44">
        <DropdownMenuRadioGroup
          value={application.stage}
          onValueChange={(stage) => change(stage as Stage)}
        >
          {STAGE_ORDER.map((stage) => (
            <DropdownMenuRadioItem key={stage} value={stage}>
              <StageIcon stage={stage} />
              {STAGES[stage].label}
            </DropdownMenuRadioItem>
          ))}
        </DropdownMenuRadioGroup>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
