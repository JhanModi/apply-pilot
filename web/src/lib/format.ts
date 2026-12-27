export const seconds = (value: number) => {
  if (value < 1) return `${Math.round(value * 1000)} ms`;
  if (value < 60) return `${value.toFixed(value < 10 ? 1 : 0)} s`;
  return `${Math.floor(value / 60)} min ${Math.round(value % 60)} s`;
};

export const number = (value: number) => Math.round(value).toLocaleString("en-US");
export const percent = (value: number | null) =>
  value === null ? "–" : `${Math.round(value * 100)}%`;
export const plural = (count: number, one: string, many = `${one}s`) =>
  `${number(count)} ${count === 1 ? one : many}`;

export const day = (iso: string) =>
  new Date(iso).toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric" });

export function ago(iso: string, now = Date.now()): string {
  const minutes = Math.round((now - new Date(iso).getTime()) / 60_000);
  if (minutes < 1) return "just now";
  if (minutes < 60) return `${minutes} min ago`;
  if (minutes < 24 * 60) return `${plural(Math.round(minutes / 60), "hour")} ago`;
  if (minutes < 7 * 24 * 60) return `${plural(Math.round(minutes / 1440), "day")} ago`;
  return day(iso);
}

/** The point of a setup's description: its first sentences, without "Matching, experiment 3:". */
export function gist(about: string): string {
  const text = about.replace(/^[^.:]{0,40}: /, "");
  const sentences = text.match(/[^.]+(?:\.(?!\s|$)[^.]*)*\.?/g) ?? [text];
  let short = sentences[0].trim();
  if (short.length < 40 && sentences[1]) short += ` ${sentences[1].trim()}`;
  return short.charAt(0).toUpperCase() + short.slice(1);
}

export const fileSize = (bytes: number) =>
  bytes < 1_000_000 ? `${Math.max(1, Math.round(bytes / 1000))} KB` : `${(bytes / 1e6).toFixed(1)} MB`;

/** A link's site, or what kind of source it was. */
export function sourceLabel(source: string): string {
  if (!/^https?:\/\//i.test(source)) return source.includes("pasted") ? "Pasted text" : "Saved file";
  try {
    return new URL(source).hostname.replace(/^www\./, "");
  } catch {
    return source;
  }
}

/** Only real web links may become a link: a source is text somebody sent. */
export const webLink = (source: string) => (/^https?:\/\//i.test(source) ? source : null);

/** One field takes both: a single web address is a link, anything else is the text itself. */
export function readPosting(input: string): { url: string } | { text: string } | null {
  const text = input.trim();
  if (/^https?:\/\/\S+$/i.test(text)) return { url: text };
  if (/^(www\.)?[\w-]+(\.[\w-]+)+\/\S*$/i.test(text)) return { url: `https://${text}` };
  return text.length >= 40 ? { text } : null;
}

const NEEDS_LOGIN = ["linkedin.com", "indeed.com", "glassdoor.com", "joinhandshake.com"];

export function needsLogin(input: string): string | null {
  const posting = readPosting(input);
  if (!posting || !("url" in posting)) return null;
  const host = sourceLabel(posting.url);
  return NEEDS_LOGIN.find((site) => host === site || host.endsWith(`.${site}`)) ?? null;
}
