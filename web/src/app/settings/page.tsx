"use client";

import { useRef, useState } from "react";
import { FileText, Trash2, TriangleAlert, Upload } from "lucide-react";
import { toast } from "sonner";
import { cn } from "cn";
import { Heading, PageHeader, Panel, Problem, Spinner, message } from "@/components/bits";
import { SetupSelect, orchestrator } from "@/components/setups";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
  AlertDialogTrigger,
} from "@/components/ui/alert-dialog";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { useProfile, useRefresh, useSettings, useSetups, useStatus } from "@/hooks/use-data";
import { api, type Choices, type Profile } from "@/lib/api";
import { fileSize, gist, number, plural } from "@/lib/format";

export default function SettingsPage() {
  const { data: settings, error } = useSettings();
  return (
    <div className="max-w-3xl">
      <PageHeader
        title="Settings"
        about={
          settings &&
          (settings.on_this_computer
            ? "Your resume, postings and drafts stay on this computer."
            : `Postings and parts of your resume are sent to the model at ${settings.server}.`)
        }
      />
      {error && <Problem className="mb-6">{message(error)}</Problem>}
      <div className="space-y-10">
        <Resume />
        <Model />
        <DefaultSetup />
      </div>
    </div>
  );
}

const ACCEPTED = ".pdf,.docx,.md,.txt";

function Resume() {
  const { data: profile, error, mutate } = useProfile();
  const [busy, setBusy] = useState(false);
  const [over, setOver] = useState(false);
  const [problems, setProblems] = useState<string[]>([]);
  const picker = useRef<HTMLInputElement>(null);

  async function add(files: File[]) {
    setBusy(true);
    const failed: string[] = [];
    for (const file of files) {
      try {
        await mutate(await api.addFile(file), { revalidate: false });
        toast.success(`Added ${file.name}.`);
      } catch (e) {
        failed.push(`${file.name}: ${message(e)}`);
      }
    }
    setProblems(failed);
    setBusy(false);
  }
  async function remove(name: string) {
    try {
      await mutate(await api.removeFile(name), { revalidate: false });
      toast.success(`Removed ${name}.`);
    } catch (e) {
      toast.error(message(e));
    }
  }

  return (
    <section id="resume" className="scroll-mt-8">
      <Heading about="Your resume, and any notes about your projects or courses. Every claim in a draft has to come from these files.">
        Resume and notes
      </Heading>
      {error && <Problem>{message(error)}</Problem>}
      {!profile && !error && <Skeleton className="h-32" />}
      {profile && (
        <>
          <div
            onDragOver={(event) => {
              event.preventDefault();
              setOver(true);
            }}
            onDragLeave={() => setOver(false)}
            onDrop={(event) => {
              event.preventDefault();
              setOver(false);
              void add([...event.dataTransfer.files]);
            }}
            className={cn(
              "flex flex-wrap items-center justify-between gap-3 rounded-lg border border-dashed border-missing/60 px-4 py-4",
              over && "border-brand bg-brand-wash",
            )}
          >
            <p className="min-w-0 [overflow-wrap:anywhere] text-muted-foreground">
              Drop a PDF, Word, Markdown or text file here. It stays in {profile.folder}.
            </p>
            <input
              ref={picker}
              type="file"
              accept={ACCEPTED}
              multiple
              className="sr-only"
              tabIndex={-1}
              aria-label="Choose files to add"
              onChange={(event) => {
                void add([...(event.target.files ?? [])]);
                event.target.value = "";
              }}
            />
            <Button
              variant="outline"
              size="sm"
              className="shadow-none"
              disabled={busy}
              onClick={() => picker.current?.click()}
            >
              {busy ? <Spinner /> : <Upload aria-hidden />}
              Add a file
            </Button>
          </div>
          {problems.map((problem) => (
            <Problem key={problem} className="mt-3">
              {problem}
            </Problem>
          ))}
          {profile.files.length > 0 && (
            <Panel className="mt-3 divide-y">
              {profile.files.map((file) => (
                <FileRow key={file.name} file={file} onRemove={() => remove(file.name)} />
              ))}
            </Panel>
          )}
        </>
      )}
    </section>
  );
}

function FileRow({ file, onRemove }: { file: Profile["files"][number]; onRemove: () => void }) {
  const words = file.text.split(/\s+/).filter(Boolean).length;
  return (
    <div className="flex items-center gap-3 px-4 py-3">
      {file.problem ? (
        <TriangleAlert aria-hidden className="size-4 shrink-0 text-unproven-ink" />
      ) : (
        <FileText aria-hidden className="size-4 shrink-0 text-muted-foreground" />
      )}
      <div className="min-w-0 flex-1">
        <p className={cn("truncate font-medium", !file.used && "text-muted-foreground")}>
          {file.name}
        </p>
        <p className={file.problem ? "text-unproven-ink" : "text-muted-foreground"}>
          {file.problem ??
            (file.example
              ? file.used
                ? "A made-up student. Used until you add your own file."
                : "A made-up student. Not used, because you have your own file."
              : `${fileSize(file.size)}, ${plural(words, "word")}`)}
        </p>
      </div>
      {file.text && (
        <Dialog>
          <DialogTrigger asChild>
            <Button variant="ghost" size="sm">
              Show text
            </Button>
          </DialogTrigger>
          <DialogContent className="flex max-h-[85dvh] flex-col sm:max-w-2xl">
            <DialogHeader>
              <DialogTitle>{file.name}</DialogTitle>
              <DialogDescription>
                What ApplyPilot reads in this file. If something is missing or garbled here, it
                can&apos;t be used in a draft.
              </DialogDescription>
            </DialogHeader>
            <div
              tabIndex={0}
              role="region"
              aria-label="Text of the file"
              className="min-h-0 overflow-y-auto rounded-md border bg-background px-4 py-3 leading-6 break-words whitespace-pre-wrap"
            >
              {file.text}
            </div>
          </DialogContent>
        </Dialog>
      )}
      {!file.example && (
        <AlertDialog>
          <AlertDialogTrigger asChild>
            <Button variant="ghost" size="icon-sm" aria-label={`Remove ${file.name}`}>
              <Trash2 className="text-muted-foreground" />
            </Button>
          </AlertDialogTrigger>
          <AlertDialogContent>
            <AlertDialogHeader>
              <AlertDialogTitle>Remove {file.name}?</AlertDialogTitle>
              <AlertDialogDescription>
                The file is deleted from ApplyPilot&apos;s folder. Keep a copy somewhere else if
                this is your only one.
              </AlertDialogDescription>
            </AlertDialogHeader>
            <AlertDialogFooter>
              <AlertDialogCancel>Keep it</AlertDialogCancel>
              <AlertDialogAction variant="destructive" onClick={onRemove}>
                Remove file
              </AlertDialogAction>
            </AlertDialogFooter>
          </AlertDialogContent>
        </AlertDialog>
      )}
    </div>
  );
}

function useSaveChoices() {
  const { data: settings, mutate } = useSettings();
  const refresh = useRefresh();
  const [saving, setSaving] = useState(false);
  async function save(changes: Partial<Choices>) {
    if (!settings) return;
    setSaving(true);
    try {
      await mutate(await api.saveSettings({ ...settings.choices, ...changes }), {
        revalidate: false,
      });
      await refresh("status", "setups");
      toast.success("Saved.");
    } catch (error) {
      toast.error(message(error));
    } finally {
      setSaving(false);
    }
  }
  return { settings, saving, save };
}

function Model() {
  const { settings, saving, save } = useSaveChoices();
  const { data: status, isValidating, mutate } = useStatus();
  if (!settings) return <Skeleton className="h-40" />;
  const models = [...new Set([settings.model, ...(status?.installed ?? [])])];
  return (
    <section>
      <Heading about="Used for runs you start here. The command line keeps using what your .env file says.">
        Model
      </Heading>
      <Panel className="divide-y">
        <Setting label="Model" htmlFor="model" about={`From ${settings.server}`}>
          <Select value={settings.model} onValueChange={(model) => save({ model })} disabled={saving}>
            <SelectTrigger id="model" className="w-full shadow-none">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {models.map((name) => (
                <SelectItem key={name} value={name}>
                  {name}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </Setting>
        <Setting label="State">
          <div className="flex items-center justify-between gap-3">
            <span className="flex min-w-0 items-start gap-2">
              <span
                aria-hidden
                className={cn(
                  "mt-1.5 size-2 shrink-0 rounded-full",
                  !status ? "bg-missing" : status.ready ? "bg-shown" : "border-2 border-unproven",
                )}
              />
              <span className="min-w-0 break-words">{status?.message ?? "Checking"}</span>
            </span>
            <Button
              variant="ghost"
              size="sm"
              disabled={isValidating}
              onClick={() => void mutate()}
            >
              Check again
            </Button>
          </div>
        </Setting>
        <Setting label="Searches your resume with">{settings.embedding_model}</Setting>
        <Setting label="Most tokens per posting" about="A run stops when it reaches this.">
          {number(settings.max_tokens)}
        </Setting>
        {settings.has_api_key && (
          <Setting label="API key">Set in your .env file. It is never shown here.</Setting>
        )}
      </Panel>
    </section>
  );
}

const STAGE_NAMES: [string, string][] = [
  ["orchestrator", "Who decides the next step"],
  ["guard", "Looks for hidden instructions"],
  ["extractor", "Finds the skills"],
  ["retriever", "Searches your resume"],
  ["matcher", "Decides whether you have a skill"],
  ["writer", "Writes the draft"],
];

function DefaultSetup() {
  const { settings, saving, save } = useSaveChoices();
  const { data: setups } = useSetups();
  if (!settings || !setups) return <Skeleton className="h-40" />;
  const setup = setups.find((s) => s.name === settings.choices.setup) ?? setups[0];
  const parts = setup.components as unknown as Record<string, string>;
  return (
    <section>
      <Heading about="Which version of each stage new applications use. Default is the best one measured so far; the others are there to compare.">
        Setup
      </Heading>
      <Panel className="divide-y">
        <Setting label="Setup" htmlFor="setup" about={gist(setup.about)}>
          <SetupSelect
            id="setup"
            setups={setups}
            value={setup.name}
            disabled={saving}
            onChange={(name) => save({ setup: name })}
          />
        </Setting>
        {STAGE_NAMES.map(([key, label]) => (
          <Setting key={key} label={label}>
            {key === "orchestrator" ? orchestrator(parts[key]) : parts[key]}
          </Setting>
        ))}
      </Panel>
    </section>
  );
}

function Setting({
  label,
  htmlFor,
  about,
  children,
}: {
  label: string;
  htmlFor?: string;
  about?: string;
  children: React.ReactNode;
}) {
  const Label = htmlFor ? "label" : "p";
  return (
    <div className="grid grid-cols-1 gap-x-6 gap-y-1.5 px-4 py-3 sm:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
      <div>
        <Label htmlFor={htmlFor} className="block">
          {label}
        </Label>
        {about && <p className="mt-0.5 text-[0.8125rem] text-muted-foreground">{about}</p>}
      </div>
      <div className="min-w-0 self-center">{children}</div>
    </div>
  );
}
