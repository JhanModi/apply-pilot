"use client";

import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import {
  FlaskConical,
  LayoutDashboard,
  ListChecks,
  Menu,
  Monitor,
  Moon,
  Plus,
  Search,
  Settings,
  Sun,
  type LucideIcon,
} from "lucide-react";
import { useTheme } from "next-themes";
import { cn } from "cn";
import { Spinner } from "@/components/bits";
import { Button } from "@/components/ui/button";
import {
  CommandDialog,
  CommandEmpty,
  CommandGroup,
  CommandInput,
  CommandItem,
  CommandList,
} from "@/components/ui/command";
import { Sheet, SheetContent, SheetTitle, SheetTrigger } from "@/components/ui/sheet";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { isActive, useApplications, useRuns, useSettings, useStatus } from "@/hooks/use-data";
import type { RunSummary } from "@/lib/api";

const PAGES: { href: string; label: string; icon: LucideIcon }[] = [
  { href: "/", label: "Overview", icon: LayoutDashboard },
  { href: "/tracker/", label: "Tracker", icon: ListChecks },
  { href: "/playground/", label: "Playground", icon: FlaskConical },
  { href: "/settings/", label: "Settings", icon: Settings },
];

/** Drafts you haven't saved or thrown away, and runs that are still going. */
export const openRuns = (runs: RunSummary[] | undefined) =>
  (runs ?? []).filter(
    (run) =>
      run.kind === "application" &&
      (isActive(run) || (run.state === "done" && run.application_id === null)),
  );

export function Shell({ children }: { children: React.ReactNode }) {
  const [searching, setSearching] = useState(false);
  const [menuOpen, setMenuOpen] = useState(false);
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key.toLowerCase() === "k" && (event.metaKey || event.ctrlKey)) {
        event.preventDefault();
        setSearching((open) => !open);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  const sidebar = (
    // Only the list of drafts reads the address, so only it waits for it.
    <Sidebar onSearch={() => setSearching(true)} onLeave={() => setMenuOpen(false)} />
  );
  return (
    <div className="flex min-h-dvh">
      <a
        href="#content"
        className="sr-only z-50 rounded-md bg-primary px-3 py-2 text-primary-foreground focus:not-sr-only focus:fixed focus:top-3 focus:left-3"
      >
        Skip to content
      </a>
      <aside className="sticky top-0 hidden h-dvh w-60 shrink-0 border-r lg:block">{sidebar}</aside>
      <div className="flex min-w-0 flex-1 flex-col">
        <div className="sticky top-0 z-20 flex h-12 items-center gap-2 border-b bg-background px-3 lg:hidden">
          <Sheet open={menuOpen} onOpenChange={setMenuOpen}>
            <SheetTrigger asChild>
              <Button variant="ghost" size="icon-sm" aria-label="Open the menu">
                <Menu />
              </Button>
            </SheetTrigger>
            <SheetContent side="left" className="w-64 gap-0 p-0" aria-describedby={undefined}>
              <SheetTitle className="sr-only">Menu</SheetTitle>
              {sidebar}
            </SheetContent>
          </Sheet>
          <Wordmark />
        </div>
        <main id="content" className="mx-auto w-full max-w-6xl flex-1 px-4 py-6 sm:px-8 sm:py-8">
          {children}
        </main>
      </div>
      <SearchDialog open={searching} onOpenChange={setSearching} />
    </div>
  );
}

function Wordmark() {
  return (
    <Link href="/" className="flex items-center gap-2 rounded-md font-semibold tracking-tight">
      <svg viewBox="0 0 32 32" className="size-6" aria-hidden>
        <rect width="32" height="32" rx="7" className="fill-primary" />
        <rect x="7" y="8" width="18" height="3" rx="1.5" className="fill-missing" />
        <rect x="6" y="13" width="14" height="6" rx="1.5" className="fill-brand" />
        <rect x="8" y="14.5" width="10" height="3" rx="1.5" fill="#fff" />
        <rect x="7" y="21" width="12" height="3" rx="1.5" className="fill-missing" />
      </svg>
      ApplyPilot
    </Link>
  );
}

const row =
  "flex h-8 items-center gap-2.5 rounded-md px-2 text-muted-foreground hover:bg-accent hover:text-foreground";
const current = "bg-accent font-medium text-foreground";

function Sidebar({ onSearch, onLeave }: { onSearch: () => void; onLeave: () => void }) {
  const path = usePathname();
  return (
    <div className="flex h-full flex-col p-3">
      <div className="mb-4 flex h-8 items-center justify-between pr-8 pl-1.5 lg:pr-0">
        <Wordmark />
        <Tooltip>
          <TooltipTrigger asChild>
            <Button variant="ghost" size="icon-sm" onClick={onSearch} aria-label="Search">
              <Search className="text-muted-foreground" />
            </Button>
          </TooltipTrigger>
          <TooltipContent>Search (Ctrl K)</TooltipContent>
        </Tooltip>
      </div>
      <Button asChild size="sm" className="mb-4 w-full">
        <Link href="/new/" onClick={onLeave}>
          <Plus aria-hidden />
          New application
        </Link>
      </Button>
      <nav aria-label="Pages" className="flex flex-col gap-0.5">
        {PAGES.map(({ href, label, icon: Icon }) => {
          const here = href === "/" ? path === "/" : path.startsWith(href.slice(0, -1));
          return (
            <Link
              key={href}
              href={href}
              onClick={onLeave}
              aria-current={here ? "page" : undefined}
              className={cn(row, here && current)}
            >
              <Icon aria-hidden className="size-4" />
              {label}
            </Link>
          );
        })}
      </nav>
      <Suspense>
        <Drafts onLeave={onLeave} />
      </Suspense>
      <div className="mt-auto flex items-center justify-between gap-2 pt-3">
        <ModelState />
        <ThemeSwitch />
      </div>
    </div>
  );
}

function Drafts({ onLeave }: { onLeave: () => void }) {
  const { data: runs } = useRuns();
  const path = usePathname();
  const open = useSearchParams().get("id");
  const drafts = openRuns(runs).slice(0, 8);
  if (!drafts.length) return null;
  return (
    <nav aria-label="Drafts" className="mt-6 min-h-0 overflow-y-auto">
      <h2 className="px-2 pb-1 text-xs font-medium text-muted-foreground">Drafts</h2>
      <div className="flex flex-col gap-0.5">
        {drafts.map((run) => {
          const here = path.startsWith("/run") && open === String(run.id);
          return (
            <Link
              key={run.id}
              href={`/run/?id=${run.id}`}
              onClick={onLeave}
              aria-current={here ? "page" : undefined}
              className={cn(row, here && current)}
            >
              <span className="min-w-0 flex-1 truncate">{run.title}</span>
              {isActive(run) && <Spinner className="size-3.5" />}
            </Link>
          );
        })}
      </div>
    </nav>
  );
}

function ModelState() {
  const { data: status, error } = useStatus();
  const { data: settings } = useSettings();
  if (!status && !error) return <span />;
  const ready = Boolean(status?.ready) && !error;
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <Link
          href="/settings/"
          className="flex min-w-0 items-center gap-2 rounded-md px-2 py-1 text-xs text-muted-foreground hover:text-foreground"
        >
          <span
            aria-hidden
            className={cn(
              "size-2 shrink-0 rounded-full",
              ready ? "bg-shown" : "border-2 border-unproven",
            )}
          />
          <span className="truncate">
            {error ? "Not connected" : ready ? (settings?.model ?? "Model ready") : "Model not ready"}
          </span>
        </Link>
      </TooltipTrigger>
      <TooltipContent className="max-w-64">
        {error ? "ApplyPilot isn't answering." : ready ? "The model is ready." : status?.message}
      </TooltipContent>
    </Tooltip>
  );
}

const THEMES = [
  { name: "light", label: "Light", icon: Sun },
  { name: "dark", label: "Dark", icon: Moon },
  { name: "system", label: "Same as the computer", icon: Monitor },
];

function ThemeSwitch() {
  const { theme, setTheme } = useTheme();
  const [mounted, setMounted] = useState(false);
  // The theme is only known in the browser. Until then, keep the server's HTML.
  // eslint-disable-next-line react-hooks/set-state-in-effect
  useEffect(() => setMounted(true), []);
  const at = mounted ? Math.max(0, THEMES.findIndex((t) => t.name === theme)) : 2;
  const next = THEMES[(at + 1) % THEMES.length];
  const Icon = THEMES[at].icon;
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <Button
          variant="ghost"
          size="icon-sm"
          onClick={() => setTheme(next.name)}
          aria-label={`Theme: ${THEMES[at].label}. Switch to ${next.label}`}
        >
          <Icon className="text-muted-foreground" />
        </Button>
      </TooltipTrigger>
      <TooltipContent>Theme: {THEMES[at].label}</TooltipContent>
    </Tooltip>
  );
}

function SearchDialog({
  open,
  onOpenChange,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
}) {
  const router = useRouter();
  const { data: applications } = useApplications();
  const { data: runs } = useRuns();
  const go = (href: string) => {
    onOpenChange(false);
    router.push(href);
  };
  return (
    <CommandDialog
      open={open}
      onOpenChange={onOpenChange}
      title="Search"
      description="Find a page, a draft or an application"
    >
      <CommandInput placeholder="Find a page, a draft or an application" />
      <CommandList>
        <CommandEmpty>Nothing found.</CommandEmpty>
        <CommandGroup heading="Go to">
          <CommandItem onSelect={() => go("/new/")}>
            <Plus /> New application
          </CommandItem>
          {PAGES.map(({ href, label, icon: Icon }) => (
            <CommandItem key={href} onSelect={() => go(href)}>
              <Icon /> {label}
            </CommandItem>
          ))}
        </CommandGroup>
        {openRuns(runs).length > 0 && (
          <CommandGroup heading="Drafts">
            {openRuns(runs).map((run) => (
              <CommandItem
                key={run.id}
                value={`draft ${run.id} ${run.title}`}
                onSelect={() => go(`/run/?id=${run.id}`)}
              >
                <span className="truncate">{run.title}</span>
              </CommandItem>
            ))}
          </CommandGroup>
        )}
        {applications && applications.length > 0 && (
          <CommandGroup heading="Applications">
            {applications.map((a) => (
              <CommandItem
                key={a.id}
                value={`application ${a.id} ${a.title}`}
                onSelect={() => go(`/tracker/?id=${a.id}`)}
              >
                <span className="truncate">{a.title || a.posting_source}</span>
              </CommandItem>
            ))}
          </CommandGroup>
        )}
      </CommandList>
    </CommandDialog>
  );
}
