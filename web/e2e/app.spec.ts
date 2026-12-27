import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

const sample = (page: Page, name: string) => page.getByRole("button", { name }).click();

async function analyze(page: Page, name: string) {
  await page.goto("/new/");
  await sample(page, name);
  await page.getByRole("button", { name: "Analyze posting" }).click();
  await expect(page.getByRole("tab", { name: "Analysis" })).toBeVisible();
}

/** No accessibility problem that a program can find, in light and in dark mode. */
async function accessible(page: Page) {
  for (const colorScheme of ["dark", "light"] as const) {
    await page.emulateMedia({ colorScheme });
    await expect(page.locator("html")).toHaveClass(new RegExp(colorScheme));
    const { violations } = await new AxeBuilder({ page }).analyze();
    const found = violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target).join(" | ")}`);
    expect(found, colorScheme).toEqual([]);
  }
}

// These change what is on the server, so they run one after the other.
test.describe("using it", () => {
  test.describe.configure({ mode: "default" });

  test("a posting becomes a saved application only after approval", async ({ page }) => {
    await analyze(page, "Data Analyst");
    await expect(page.getByText(/Your resume shows \d+ of \d+ skills/)).toBeVisible();

    await page.goto("/tracker/");
    await expect(page.getByText("No applications yet")).toBeVisible();

    await page.goBack();
    await page.getByRole("tab", { name: "Draft" }).click();
    await page.getByLabel("Cover note").fill("I can start in January.");
    await page.getByLabel("Save as").fill("Data Analyst at Acme");
    // Edits survive leaving the page.
    await page.reload();
    await expect(page.getByLabel("Cover note")).toHaveValue("I can start in January.");
    await page.getByRole("button", { name: "Approve and save" }).click();
    await page.getByRole("link", { name: "Open in tracker" }).click();

    const details = page.getByRole("dialog");
    await expect(details).toContainText("Data Analyst at Acme");
    await expect(details).toContainText("I can start in January.");
    await accessible(page);
    await details.getByRole("button", { name: /Saved/ }).click();
    await page.getByRole("menuitem", { name: "Applied" }).or(page.getByRole("menuitemradio", { name: "Applied" })).click();
    await expect(details.getByRole("button", { name: /Applied/ })).toBeVisible();

    await page.goto("/");
    await expect(page.getByText("Applied: Data Analyst at Acme")).toBeVisible();
  });

  test("a skill leads to the line of the resume that shows it", async ({ page }) => {
    await analyze(page, "Machine Learning Engineer");
    await page.getByRole("button", { name: "PyTorch" }).first().click();
    await expect(page.getByText("example_resume.md").first()).toBeVisible();
    await accessible(page);
    await page.getByRole("tab", { name: "Draft" }).click();
    await accessible(page);
  });

  test("a comparison shows each run, and why one failed", async ({ page }) => {
    await page.goto("/playground/");
    await sample(page, "Data Analyst");
    await page.getByLabel("Setup 1").click();
    await page.getByRole("option", { name: "skeleton" }).click();
    await page.getByLabel("Setup 2").click();
    await page.getByRole("option", { name: "baseline" }).click();
    await page.getByRole("button", { name: "Run comparison" }).click();
    await expect(page.getByRole("cell", { name: "Finished" })).toBeVisible();
    await expect(page.getByRole("cell", { name: "Failed" })).toBeVisible({ timeout: 20_000 });
    await expect(page.getByText(/^baseline: /)).toBeVisible();
    await page.getByRole("button", { name: /Find the skills it asks for/ }).click();
    await accessible(page);
    await page.getByRole("button", { name: "Delete" }).click();
    await expect(page.getByRole("button", { name: "Run comparison" })).toBeVisible();
  });

  test("a resume can be added, read and removed", async ({ page }) => {
    await page.goto("/settings/");
    const picker = page.getByLabel("Choose files to add");
    await picker.setInputFiles({ name: "resume.exe", mimeType: "text/plain", buffer: Buffer.from("x") });
    await expect(page.getByText(/^resume\.exe: That file name can't be used/)).toBeVisible();
    await picker.setInputFiles({
      name: "notes.md",
      mimeType: "text/markdown",
      buffer: Buffer.from("# Compilers\nWrote a parser in Rust.\n"),
    });
    await expect(page.getByText("A made-up student. Not used")).toBeVisible();
    await page.getByRole("button", { name: "Show text" }).last().click();
    await expect(page.getByRole("dialog")).toContainText("Wrote a parser in Rust.");
    await page.keyboard.press("Escape");
    await page.getByRole("button", { name: "Remove notes.md" }).click();
    await page.getByRole("button", { name: "Remove file" }).click();
    await expect(page.getByText("A made-up student. Used until")).toBeVisible();
  });
});

const PAGES = ["/", "/new/", "/tracker/", "/playground/", "/playground/?tab=results", "/settings/"];

for (const path of PAGES)
  test(`${path} is accessible and fits a phone`, async ({ page }) => {
    const problems: string[] = [];
    page.on("console", (line) => line.type() === "error" && problems.push(line.text()));
    page.on("pageerror", (error) => problems.push(error.message));
    await page.goto(path);
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    await page.waitForLoadState("networkidle");
    await accessible(page);
    await page.setViewportSize({ width: 375, height: 800 });
    const extra = await page.evaluate(
      () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
    );
    expect(extra).toBe(0);
    expect(problems).toEqual([]);
  });
