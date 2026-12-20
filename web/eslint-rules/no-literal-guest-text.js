// Guest pages (src/guest/**) take every word from the Catalogue through t(), so nothing can reach a
// Guest untranslated. This rule refuses literal text in JSX: text children, string expressions,
// template literals, and the human-readable attributes (alt, title, placeholder, aria-label, label,
// aria-description). Whitespace and punctuation alone are fine (e.g. " · ").

const READABLE = new Set(["alt", "title", "placeholder", "aria-label", "aria-description", "aria-placeholder", "label"]);
const WORDS = /[\p{L}\p{N}]/u;

function literal(node) {
  if (!node) return null;
  if (node.type === "Literal" && typeof node.value === "string") return node.value;
  if (node.type === "TemplateLiteral") return node.quasis.map((q) => q.value.cooked ?? "").join(" ");
  return null;
}

/** @type {import("eslint").Rule.RuleModule} */
export default {
  meta: {
    type: "problem",
    docs: { description: "Guest pages show text only through t() and the Catalogue" },
    messages: {
      text: "Literal text on a Guest page: add it to the Catalogue (api/src/wedding_api/catalogue/en.json) and use t().",
      attribute: "Literal {{name}} on a Guest page: use t() with a Catalogue key.",
    },
    schema: [],
  },
  create(context) {
    return {
      JSXText(node) {
        if (WORDS.test(node.value)) context.report({ node, messageId: "text" });
      },
      JSXExpressionContainer(node) {
        if (node.parent?.type === "JSXAttribute") return;
        const value = literal(node.expression);
        if (value !== null && WORDS.test(value)) context.report({ node, messageId: "text" });
      },
      JSXAttribute(node) {
        const name = node.name.type === "JSXIdentifier" ? node.name.name : null;
        if (!name || !READABLE.has(name)) return;
        const value = node.value?.type === "JSXExpressionContainer" ? literal(node.value.expression) : literal(node.value);
        if (value !== null && WORDS.test(value)) context.report({ node, messageId: "attribute", data: { name } });
      },
    };
  },
};
