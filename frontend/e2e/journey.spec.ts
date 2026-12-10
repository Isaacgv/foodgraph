import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

const open = async (page: Page, hash = "") => { await page.goto("/" + hash); await expect(page.getByRole("button", { name: "FoodGraph home" })).toBeVisible(); };

test("home explains the product and starts from a pantry", async ({ page }) => {
  await open(page);
  await expect(page.getByRole("heading", { name: /What can you cook/ })).toBeVisible();
  await page.getByRole("button", { name: "Try: flour, milk and bananas" }).click();
  await expect(page.getByRole("heading", { name: "Banana bread" })).toBeVisible();
  await expect(page.getByText("You can replace Egg with Banana").first()).toBeVisible();   // documented swap offered only where it is documented (cakes, muffins, quick breads)
  await expect(page.getByRole("heading", { name: "Fluffy pancakes" })).toBeVisible();
});

test("home: a real chain from the graph you can click, and recipe cards with cost and allergens", async ({ page }) => {
  await open(page);
  await expect(page.getByRole("heading", { name: "What is in your kitchen?" })).toHaveCount(1);
  await expect(page.locator('label[for="pantry-input"]')).toHaveClass(/sr-only/);                        // one visible title; the field keeps its label for screen readers
  await expect(page.getByLabel("What is in your kitchen?")).toBeVisible();
  const chain = page.getByRole("group", { name: /A real chain from the graph/ });
  await expect(chain).toBeVisible();
  await expect(chain.getByRole("button")).toHaveCount(8);
  const card = page.locator(".grid.cols > button", { hasText: "Fluffy pancakes" });
  await expect(card).toContainText("€0.29 per serving");
  await expect(card).toContainText("contains milk");
  const a11y = await new AxeBuilder({ page }).include(".hero").include(".grid.cols").withTags(["wcag2a", "wcag2aa"]).analyze();
  expect(a11y.violations.map((v) => v.id)).toEqual([]);
  await chain.getByRole("button", { name: /Farine de blé Type 55/ }).press("Enter");               // keyboard works too
  await expect(page.getByRole("heading", { name: /Farine de blé Type 55/ })).toBeVisible();
});

test("main journey: scale, swap an egg, see recalculated nutrition and cost, evidence and graph", async ({ page }) => {
  await open(page, "#/recipe/rec_pancakes");
  await expect(page.getByRole("heading", { name: "Fluffy pancakes" })).toBeVisible();
  const kcal = page.locator(".metric").first();
  await expect(kcal).toContainText("kcal");
  const before = await kcal.innerText();
  await page.getByRole("button", { name: "Fewer servings" }).click();
  await page.getByRole("button", { name: "Fewer servings" }).click();
  await expect(page.locator(".stepper")).toContainText("2");
  await expect(page.locator(".line", { hasText: "Wheat flour" })).toContainText("100 g");   // 200 g for 4 -> 100 g for 2
  expect(await kcal.innerText()).toContain(before.split("\n")[1].split(" ")[0]);          // per-serving energy does not change with servings
  await expect(page.getByText("Not proven for this dish").first()).toBeVisible();     // banana is not documented for pancakes
  await expect(page.getByRole("radio", { name: /Banana/ })).toBeDisabled();
  await page.getByRole("radio", { name: /Flaxseed/ }).check();
  await expect(page.getByText("Recalculated with 1 documented swap")).toBeVisible();
  await expect(page.locator(".line.swapped")).toHaveCount(2);                              // flax + water
  await expect(page.getByText("vs original").first()).toBeVisible();
  await page.getByRole("tab", { name: "Nutrition" }).click();
  await expect(page.getByText("Source: CIQUAL 2025")).toBeVisible();
  await page.getByRole("tab", { name: "How it connects" }).click();
  await expect(page.getByText(/\d+ nodes · \d+ relationships/)).toBeVisible();
  await page.getByText("How Relate answered this").click();
  await expect(page.locator("pre.cypher").first()).toContainText("MATCH");
});

test("contribution flow: propose, reviewer approves, the swap becomes available", async ({ page }) => {
  await open(page, "#/recipe/rec_pancakes");
  await expect(page.getByRole("radio", { name: /Banana/ })).toBeDisabled();
  await page.getByRole("navigation", { name: "Main" }).getByRole("button", { name: "Suggest a swap" }).click();
  const pending = page.locator("article", { hasText: "Egg → Banana" });
  await expect(pending).toContainText("pending");
  await expect(pending).toContainText("I am the reviewer");                      // contributors cannot decide
  await page.getByRole("button", { name: "I am the reviewer" }).click();
  await pending.getByLabel("Your rationale").fill("Extension pages name cakes and muffins; accepted with the stated limitation.");
  await pending.getByRole("button", { name: "Approve" }).click();
  await expect(pending).toContainText("approved");
  await expect(pending).toContainText("Reviewed (approve)");
  await open(page, "#/recipe/rec_pancakes");
  await expect(page.getByRole("radio", { name: /Banana/ })).toHaveCount(2);               // quick-bread entry (still disabled) + the approved pancake entry
  await expect(page.locator("label", { hasText: "Banana" }).locator("input:enabled")).toHaveCount(1);   // approved knowledge now feeds the recipe
});

test("two visitors get isolated workspaces", async ({ browser }) => {
  const a = await (await browser.newContext()).newPage(); const b = await (await browser.newContext()).newPage();
  await open(a, "#/community"); await open(b, "#/community");
  await a.getByLabel("With").selectOption("ing_apple_sauce");
  await a.getByLabel("Source link (https)").fill("https://extension.illinois.edu/food/recipe-substitutions");
  await a.getByRole("button", { name: "Send for review" }).click();
  await expect(a.locator("article", { hasText: "Apple sauce" })).toBeVisible();
  await b.reload();
  await expect(b.locator("article", { hasText: "Apple sauce" })).toHaveCount(0);
});

test("product page shows price, unknown origin and the allergen warning", async ({ page }) => {
  await open(page, "#/products/3450970120302");
  await expect(page.getByRole("heading", { name: /Farine de blé/ })).toBeVisible();
  await expect(page.getByText("Unknown is not safe")).toBeVisible();
  await expect(page.getByText(/median of the/)).toBeVisible();
  await expect(page.getByRole("img", { name: /Price history from .* observations/ })).toBeVisible();    // chart with a text alternative
});

test("discovery: an invented ingredient has no match and offers a manual draft with unknowns", async ({ page }) => {
  await open(page, "#/discover");
  await page.getByLabel("Ingredient or barcode").fill("glorbleberry");
  await page.getByRole("main").getByRole("button", { name: "Look it up" }).click();
  await expect(page.getByText(/no match|failed/i).first()).toBeVisible({ timeout: 20_000 });
  await page.getByRole("button", { name: "Save draft" }).click();
  await expect(page.getByText("Nothing was invented")).toBeVisible();
});

test("mobile layout does not overflow horizontally", async ({ browser }) => {
  const page = await (await browser.newContext({ viewport: { width: 390, height: 844 } })).newPage();
  for (const h of ["", "#/recipes", "#/recipe/rec_banana_bread", "#/community", "#/graph", "#/how"]) {
    await open(page, h); await page.waitForTimeout(400);
    expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(2);
  }
});

for (const [name, hash] of [["home", ""], ["recipe", "#/recipe/rec_pancakes"], ["community", "#/community"], ["how it works", "#/how"], ["products", "#/products/3450970120302"]] as const) {
  test(`accessibility (WCAG AA incl. contrast): ${name}`, async ({ page }) => {
    await open(page, hash); await page.waitForTimeout(600);
    const r = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa"]).analyze();
    expect(r.violations.map((v) => v.id + ": " + v.nodes.map((n) => n.target).join(" "))).toEqual([]);
  });
}

test("food rules: lactose flags the recipe and never offers an unlabelled product", async ({ page }) => {
  await open(page, "#/recipe/rec_pancakes");
  await page.getByRole("group", { name: "Food rules" }).getByRole("button", { name: "Lactose" }).click();
  await expect(page.getByText("does not fit your food rules")).toBeVisible();
  await page.getByRole("tab", { name: "Cost & products" }).click();
  const milk = page.locator("table.t tbody tr", { hasText: "Semi-skimmed milk" });
  await expect(milk).toContainText("price unknown");                                       // no product with lactose-free label data: not offered
  await expect(page.getByText("Some ingredients have no known price")).toBeVisible();
});

test("product page shows lactose-free label and additive classes", async ({ page }) => {
  await open(page, "#/products/5411188115366");
  await expect(page.getByText("label: lactose-free")).toBeVisible();
  await expect(page.getByRole("heading", { name: "Additives", exact: true })).toBeVisible();
});

test("how it works: interactive block diagram highlights what a block feeds", async ({ page }) => {
  await open(page, "#/how");
  await page.getByRole("button", { name: "Open Prices" }).click();
  await expect(page.getByText("Each product keeps its own price history")).toBeVisible();
  await expect(page.getByRole("button", { name: "Products + prices" })).toHaveClass(/linked/);          // the block it feeds is highlighted
  await page.getByRole("button", { name: "Safe products" }).click();
  await expect(page.getByText("unknown is not safe")).toBeVisible();
  await page.getByRole("button", { name: "Reviewed swaps" }).click();
  await page.getByRole("button", { name: "Open the review queue" }).click();
  await expect(page.getByRole("heading", { name: "Suggest a swap" })).toBeVisible();
});

test("cypher console: your own read-only queries, as a table and as a graph", async ({ page }) => {
  await open(page, "#/graph");
  await expect(page.getByRole("heading", { name: "Ask the graph in Cypher" })).toBeVisible();
  await page.getByLabel("Start from an example").selectOption({ label: "Which approved swaps for an egg are valid for pancakes? (context decides)" });
  await expect(page.getByRole("cell", { name: "sub_egg_flax" }).first()).toBeVisible();
  await expect(page.getByRole("cell", { name: "sub_egg_banana" })).toHaveCount(0);                     // the context rule, straight from the graph
  await page.getByLabel(/^Cypher/).fill("MATCH (r:Recipe {id: 'rec_pancakes'})-[x:IN_CONTEXT]->(c) RETURN r, x, c");
  await page.getByRole("button", { name: "Run query" }).click();
  await expect(page.getByRole("img", { name: /Graph of the result: 3 nodes and 2 relationships/ })).toBeVisible();
  await page.getByLabel(/^Cypher/).fill("MATCH (r:Recipe) DETACH DELETE r");
  await page.getByRole("button", { name: "Run query" }).click();
  await expect(page.getByRole("alert")).toContainText("read-only");
  await page.getByLabel(/^Cypher/).fill("MATCH (r:Recipe) RETURN count(r) AS recipes");
  await page.getByLabel(/^Cypher/).press("Control+Enter");
  await expect(page.getByRole("cell", { name: "20", exact: true })).toBeVisible();                       // nothing was deleted
  const a11y = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa"]).analyze();
  expect(a11y.violations.map((v) => v.id)).toEqual([]);
});

test("what if a source were wrong: swaps that would lose their only source", async ({ page }) => {
  await open(page, "#/graph");
  await expect(page.getByRole("heading", { name: "What if a source were wrong?" })).toBeVisible();
  const panel = page.locator("section.impact");
  await expect(panel.getByText(/3 of 5 swaps/)).toBeVisible();                                           // the NDSU sheet hosted by Purdue
  await expect(panel.locator(".impact-list li")).toHaveCount(5);
  await expect(panel.locator(".tag.bad")).toHaveCount(3);
  await expect(panel.locator(".impact-list li").filter({ hasText: "White sugar → Honey" })).toContainText("Rice pudding");
  await panel.getByRole("combobox", { name: "Source" }).selectOption("src_ncsu_egg");
  await expect(panel.getByText("No swap depends on this source alone.")).toBeVisible();
  const a11y = await new AxeBuilder({ page }).include("section.impact").withTags(["wcag2a", "wcag2aa"]).analyze();
  expect(a11y.violations.map((v) => v.id)).toEqual([]);
});

test("what connects them: shortest chains of reviewed facts between two things", async ({ page }) => {
  await open(page, "#/graph");
  await expect(page.getByRole("heading", { name: "What connects them?" })).toBeVisible();
  const chains = page.locator(".paths li");
  await expect(chains).toHaveCount(2);                                                                    // pancakes → milk: butter and milk
  await expect(chains.nth(1)).toContainText("uses 300 ml of");
  await expect(chains.nth(1)).toContainText("contains the allergen");
  await page.getByRole("button", { name: "Banana and pancakes" }).click();
  await expect(page.getByText(/shortest chains of 4 steps between Banana and Fluffy pancakes/)).toBeVisible();   // not through the pending suggestion
  await page.getByRole("combobox", { name: "To", exact: true }).selectOption("allergen_egg");
  await page.getByRole("combobox", { name: "From", exact: true }).selectOption({ label: "Garlic and olive oil pasta" });
  await page.getByRole("button", { name: "Find the connection" }).click();
  await expect(page.getByText(/No connection between Garlic and olive oil pasta and Egg within 5 steps/)).toBeVisible();
  await expect(page.getByRole("img", { name: /Graph of the shortest paths/ })).toHaveCount(0);
  const a11y = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa"]).analyze();
  expect(a11y.violations.map((v) => v.id)).toEqual([]);
});

test("footer says how fresh the data is", async ({ page }) => {
  await open(page, "#/home");
  const f = page.locator("footer .fresh");
  await expect(f).toContainText(/Data fetched \d{1,2} \w{3} \d{4}/);
  await expect(f).toContainText(/Newest price observed .*; \d+ of \d+ prices are from the year before the fetch/);
});

test("a typo in the pantry is suggested, never added by itself", async ({ page }) => {
  await open(page, "#/home");
  const box = page.getByLabel("What is in your kitchen?");
  await box.fill("bananna");
  const list = page.getByRole("list", { name: "Matching ingredients" });
  await expect(list.getByRole("button", { name: /Banana close spelling: did you mean this\?/ })).toBeVisible();
  await box.press("Enter");                                                                                // Enter keeps what you typed, unresolved
  await expect(page.getByRole("button", { name: "Remove bananna" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Remove Banana", exact: true })).toHaveCount(0);
  await page.getByRole("button", { name: "Remove bananna" }).click();
  await box.fill("bananna");
  await list.getByRole("button", { name: /Banana close spelling/ }).click();                             // only your click makes it Banana
  await expect(page.getByRole("button", { name: "Remove Banana", exact: true })).toBeVisible();
});
