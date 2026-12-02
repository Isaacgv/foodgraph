// Presentation helpers: emoji "illustrations" (no photos, so no image licences), number formats and plain-language names.
const EMOJI: Record<string, string> = {
  ing_flour_wheat: "🌾", ing_flour_wholemeal: "🌾", ing_milk_semi: "🥛", ing_milk_oat: "🥛", ing_milk_almond: "🥛", ing_egg: "🥚", ing_butter: "🧈", ing_oil_rapeseed: "🫗", ing_oil_olive: "🫒",
  ing_sugar: "🍬", ing_sugar_brown: "🟤", ing_honey: "🍯", ing_salt: "🧂", ing_baking_powder: "✨", ing_banana: "🍌", ing_apple_sauce: "🍎", ing_oats: "🥣", ing_rice: "🍚", ing_pasta: "🍝",
  ing_tomato_canned: "🍅", ing_onion: "🧅", ing_garlic: "🧄", ing_emmental: "🧀", ing_yogurt: "🥛", ing_flaxseed: "🌱", ing_water: "💧",
  rec_yogurt_cake: "🍰", rec_banana_muffins: "🧁", rec_apple_oat_muffins: "🧁", rec_wholemeal_pancakes: "🥞", rec_banana_oat_pancakes: "🥞", rec_oat_cookies: "🍪",
  rec_tomato_soup: "🍲", rec_garlic_pasta: "🍝", rec_cheese_pasta_bake: "🧀", rec_tomato_rice: "🍛", rec_overnight_oats: "🥣", rec_onion_omelette: "🍳", rec_yogurt_flatbreads: "🫓",
  rec_pancakes: "🥞", rec_crepes: "🥞", rec_banana_bread: "🍞", rec_banana_porridge: "🥣", rec_spaghetti_tomato: "🍝", rec_rice_pudding: "🍚", rec_cheese_omelette: "🍳",
};
export const emoji = (id: string) => EMOJI[id] ?? (id.startsWith("rec_") ? "🍽️" : "🥄");
export const eur = (n: number | null | undefined) => (n == null ? "unknown" : n.toLocaleString("en-GB", { style: "currency", currency: "EUR" }));
export const num = (n: number | null | undefined, d = 0) => (n == null ? "—" : n.toLocaleString("en-GB", { maximumFractionDigits: d }));
export const unitLabel = (u: string, amount: number) => (u === "unit" ? (amount === 1 ? "piece" : "pieces") : u);
export const NODE_COLOR: Record<string, string> = {
  Recipe: "#c23b22", RecipeIngredient: "#e8a79a", Ingredient: "#1f5c3f", Product: "#1d5f8a", NutritionProfile: "#7a5ea8", PriceObservation: "#b8860b", Store: "#8a6d3b",
  Brand: "#5e5246", OriginClaim: "#2b7a78", Substitution: "#e07b00", CulinaryContext: "#a14a7f", Source: "#555555", Contribution: "#d4a000", Review: "#3d8b3d", ExternalIdentity: "#888888", Allergen: "#be185d",
};
export const NUTRIENT_LABEL: Record<string, string> = { kcal: "Energy (kcal)", protein_g: "Protein (g)", carbs_g: "Carbs (g)", fat_g: "Fat (g)", sugars_g: "Sugars (g)", fiber_g: "Fibre (g)", saturated_fat_g: "Saturated fat (g)", salt_g: "Salt (g)" };
export const FOOD_RULES = [
  { id: "milk", label: "Milk" }, { id: "lactose", label: "Lactose" }, { id: "gluten", label: "Gluten" }, { id: "nuts", label: "Nuts" }, { id: "peanuts", label: "Peanuts" },
  { id: "egg", label: "Egg" }, { id: "soybeans", label: "Soy" }, { id: "fish", label: "Fish" }, { id: "sesame-seeds", label: "Sesame" }, { id: "colourings", label: "Artificial colourings" },
];
export const ALLERGENS = ["gluten", "milk", "egg", "nuts", "soybeans", "peanuts", "fish", "sesame-seeds"];
